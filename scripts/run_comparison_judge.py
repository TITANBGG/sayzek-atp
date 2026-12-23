"""Estimate or run an independent comparison judge using only a blind CSV."""

import argparse
import asyncio
import csv
import hashlib
import io
import json
import logging
import os
import re
import sys
from collections import defaultdict, deque
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sayzek.manifest import get_git_state
from sayzek.scoring.judge import (
    JudgeBackend,
    JudgeInput,
    JudgeParseError,
    JudgePrompt,
    JudgeRawResponse,
    RubricJudge,
    build_judge_prompt,
)
from sayzek.scoring.judge_backends import (
    AnthropicMessagesJudgeBackend,
    ModelRevisionDriftError,
    OpenAICompatibleJudgeBackend,
)
from sayzek.scoring.judge_config import JudgeConfig, load_judge_config
from sayzek.tokens import upper_token_estimate

logger = logging.getLogger(__name__)
type Record = dict[str, Any]
type Sheet = dict[str, JudgeInput]
_REQUIRED = {"row_id", "item_id", "soru", "kaynaklar", "rubrik_maddeleri", "yanit"}


class BudgetExceeded(RuntimeError):
    """No further call fits the remaining budget."""


def parse_rubric(text: str) -> list[str]:
    """Invert the exporter's numbered, newline-separated format."""
    rubric = []
    for i, line in enumerate(re.split(r"\r?\n", text), 1):
        prefix = f"{i}) "
        if not line.startswith(prefix) or not line[len(prefix) :].strip():
            raise ValueError("Invalid rubric numbering or empty criterion")
        rubric.append(line[len(prefix) :])
    if not rubric:
        raise ValueError("Missing rubric")
    return rubric


def _parse_sheet(data: bytes) -> Sheet:
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    fields = reader.fieldnames or []
    extras = set(fields) - _REQUIRED - {"not", "genel_puan"}
    if (
        not _REQUIRED.issubset(fields)
        or len(set(fields)) != len(fields)
        or any(not re.fullmatch(r"R[1-9]\d*", field) for field in extras)
    ):
        raise ValueError("Expected a blind CSV without model or tier metadata")
    rows: Sheet = {}
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("Malformed blind CSV row")
        rid = row["row_id"].strip()
        if not rid or rid in rows:
            raise ValueError("Missing or duplicate row_id")
        rows[rid] = JudgeInput(
            item_id=row["item_id"],
            question=row["soru"],
            sources=row["kaynaklar"],
            rubric=parse_rubric(row["rubrik_maddeleri"]),
            response_text=row["yanit"],
        )
    if not rows:
        raise ValueError("Empty blind CSV")
    return rows


def read_sheet(path: Path) -> Sheet:
    return _parse_sheet(path.read_bytes())


def _key(prompt: JudgePrompt, cfg: JudgeConfig) -> str:
    data = (
        prompt.prompt_version
        + cfg.model_id
        + cfg.pinned_model_revision
        + prompt.system_prompt
        + prompt.user_prompt
    )
    return hashlib.sha256(data.encode()).hexdigest()


def _input_tokens(prompt: JudgePrompt) -> int:
    return upper_token_estimate(prompt.system_prompt) + upper_token_estimate(prompt.user_prompt)


def dry_run(rows: Sheet, cfg: JudgeConfig) -> Record:
    """Bound a cold run from one prompt per distinct key to all parse attempts."""
    prompts = [build_judge_prompt(item) for item in rows.values()]
    tokens = {_key(p, cfg): _input_tokens(p) for p in prompts}
    attempts = 1 + cfg.max_parse_retries
    incoming = sum(tokens.values())
    outgoing = len(tokens) * cfg.max_tokens
    result: Record = {
        "rows": len(rows),
        "unique_prompts": len(tokens),
        "tokens_in_upper": incoming * attempts,
        "tokens_out_upper": outgoing * attempts,
        "cost_usd_min": "TODO(ölçülecek)",
        "cost_usd_max": "TODO(ölçülecek)",
        "disclosure_required": cfg.disclosure_required,
    }
    if not isinstance(cfg.price_in_per_1m, str) and not isinstance(cfg.price_out_per_1m, str):
        result.update(
            cost_usd_min=float(cfg.cost(incoming, 0)),
            cost_usd_max=float(cfg.cost(incoming, outgoing) * attempts),
        )
    return result


def _entries(path: Path) -> list[Record]:
    path.touch(exist_ok=True)
    # Not `splitlines`: it also breaks at U+2028 and U+0085, which judge texts may hold.
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


def _append(path: Path, record: Record) -> None:
    with path.open("ab") as handle:
        handle.write((json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n").encode())
        handle.flush()
        os.fsync(handle.fileno())


class _Ledger:
    """The call journal is authoritative. Recover missing projections without regrading."""

    def __init__(self, out: Path, cfg: JudgeConfig, rows: Sheet) -> None:
        self.out = out
        self.cfg = cfg
        self.rows = rows
        self.ids: dict[str, list[str]] = defaultdict(list)
        for rid, item in rows.items():
            self.ids[_key(build_judge_prompt(item), cfg)].append(rid)
        self.calls: dict[str, list[Record]] = defaultdict(list)
        self.incoming = self.outgoing = 0
        self.done: set[str] = set()
        self.invalid = 0
        for name in ("scores", "invalid"):
            for rec in _entries(out / f"{name}.jsonl"):
                rid = rec["row_id"]
                if rid in self.done or rid not in self.ids.get(rec["call_key"], []):
                    raise ValueError("Inconsistent judge output")
                self.done.add(rid)
                self.invalid += int(name == "invalid")
        for rec in _entries(out / "calls.jsonl"):
            key = rec["call_key"]
            if key not in self.ids or rec["attempt"] != len(self.calls[key]) + 1:
                raise ValueError("Inconsistent call journal")
            self._account(rec)
        for key in self.calls:
            self.project(key)

    def _account(self, rec: Record) -> None:
        self.calls[rec["call_key"]].append(rec)
        self.incoming += rec["tokens_in"]
        self.outgoing += rec["tokens_out"]

    @property
    def spent(self) -> Decimal:
        return self.cfg.cost(self.incoming, self.outgoing)

    def record(self, key: str, raw: JudgeRawResponse, judge: RubricJudge) -> None:
        item = self.rows[self.ids[key][0]]
        attempt = len(self.calls[key]) + 1
        rec: Record = dict(
            call_key=key,
            attempt=attempt,
            item_id=item.item_id,
            model_id=self.cfg.model_id,
            returned_model=raw.returned_model,
            prompt_version=self.cfg.prompt_version,
            judge_version=self.cfg.judge_version,
            tokens_in=raw.tokens_in,
            tokens_out=raw.tokens_out,
            cost_usd=float(self.cfg.cost(raw.tokens_in, raw.tokens_out)),
            overall_score=None,
            criteria=[],
            raw_text=raw.text,
        )
        if raw.returned_model != self.cfg.pinned_model_revision:
            rec["status"] = "drift"
        else:
            try:
                result = judge.score_response(item, raw)
            except JudgeParseError:
                rec["status"] = (
                    "parse_error" if attempt <= self.cfg.max_parse_retries else "invalid"
                )
            else:
                rec.update(
                    status="ok",
                    overall_score=result.overall_score,
                    criteria=[c.model_dump() for c in result.criteria],
                )
        _append(self.out / "calls.jsonl", rec)
        self._account(rec)
        self.project(key)

    def project(self, key: str) -> None:
        calls = self.calls[key]
        last = calls[-1]
        if last["status"] == "drift":
            raise ModelRevisionDriftError("Model revision changed; use a new judge_version")
        if last["status"] == "parse_error":
            return
        invalid = last["status"] == "invalid"
        path = self.out / ("invalid.jsonl" if invalid else "scores.jsonl")
        for rid in self.ids[key]:
            if rid in self.done:
                continue
            row = {k: v for k, v in last.items() if k not in ("raw_text", "attempt")}
            # Charge repeated prompts once. All rows still reference the same journal key.
            charged = calls if rid == self.ids[key][0] else []
            incoming = sum(c["tokens_in"] for c in charged)
            outgoing = sum(c["tokens_out"] for c in charged)
            row.update(
                row_id=rid,
                tokens_in=incoming,
                tokens_out=outgoing,
                cost_usd=float(self.cfg.cost(incoming, outgoing)),
            )
            _append(path, row)
            self.done.add(rid)
            self.invalid += int(invalid)


async def _attempt(ledger: _Ledger, judge: RubricJudge, key: str, prompt: JudgePrompt) -> None:
    """Commit each completed response before yielding control to the scheduler."""
    try:
        raw = await judge.backend.complete(
            prompt.system_prompt, prompt.user_prompt, model_id=judge.model_id
        )
    except ModelRevisionDriftError as exc:
        if exc.usage is not None:
            ledger.record(key, exc.usage, judge)
        raise
    ledger.record(key, raw, judge)


async def _process(ledger: _Ledger, judge: RubricJudge) -> None:
    cfg = ledger.cfg
    cap = cfg.budget_usd_cap
    assert isinstance(cap, Decimal)
    queue = deque(key for key, ids in ledger.ids.items() if ids[0] not in ledger.done)
    pending: dict[asyncio.Task[None], tuple[str, Decimal]] = {}
    try:
        while queue or pending:
            while queue and len(pending) < cfg.concurrency:
                key = queue[0]
                prompt = build_judge_prompt(ledger.rows[ledger.ids[key][0]])
                upper = cfg.cost(_input_tokens(prompt), cfg.max_tokens)
                reserved = sum(amount for _, amount in pending.values())
                if ledger.spent + reserved + upper > cap:
                    if pending:
                        break
                    raise BudgetExceeded("Next call would exceed budget_usd_cap")
                queue.popleft()
                task = asyncio.create_task(_attempt(ledger, judge, key, prompt))
                pending[task] = (key, upper)
            completed, _ = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in completed:
                key, _ = pending.pop(task)
                task.result()
                if ledger.ids[key][0] not in ledger.done:
                    queue.appendleft(key)
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


def _manifest(path: Path, data: Record) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


async def run_judge(
    sheet: Path, cfg: JudgeConfig, backend: JudgeBackend, root: Path = Path("runs/judge")
) -> None:
    """Resume only matching experiments. Budget and parallelism may change."""
    cfg.require_live()
    data = sheet.read_bytes()
    rows = _parse_sheet(data)
    judge = RubricJudge(backend, model_id=cfg.model_id, provider=cfg.provider)
    out = root / cfg.judge_version
    out.mkdir(parents=True, exist_ok=True)
    with (out / ".lock").open("a+b") as lock:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = out / "manifest.json"
        previous = json.loads(path.read_bytes()) if path.exists() else {}
        identity = {
            "input_sha256": hashlib.sha256(data).hexdigest(),
            "experiment_sha256": hashlib.sha256(
                cfg.model_dump_json(exclude={"budget_usd_cap", "concurrency"}).encode()
            ).hexdigest(),
        }
        if (previous or any(out.glob("*.jsonl"))) and any(
            previous.get(k) != v for k, v in identity.items()
        ):
            raise ValueError("Input or settings changed; use a new judge_version")
        ledger = _Ledger(out, cfg, rows)
        commit, dirty = get_git_state()
        manifest: Record = {
            **identity,
            "git_commit": commit,
            "git_dirty": dirty,
            "config_sha256": hashlib.sha256(cfg.model_dump_json().encode()).hexdigest(),
            "started_at": previous.get("started_at", datetime.now(UTC).isoformat()),
            "finished_at": None,
            "disclosure_required": cfg.disclosure_required,
            "judge_version": cfg.judge_version,
            "pinned_model_revision": cfg.pinned_model_revision,
            "status": "running",
        }
        _manifest(path, manifest)
        try:
            await _process(ledger, judge)
        finally:
            manifest.update(
                finished_at=datetime.now(UTC).isoformat(),
                tokens_in=ledger.incoming,
                tokens_out=ledger.outgoing,
                cost_usd=float(ledger.spent),
                invalid_count=ledger.invalid,
                status="complete" if len(ledger.done) == len(rows) else "stopped",
            )
            _manifest(path, manifest)


async def _live(sheet: Path, cfg: JudgeConfig, root: Path) -> None:
    cls = (
        AnthropicMessagesJudgeBackend
        if cfg.provider.lower() == "anthropic"
        else OpenAICompatibleJudgeBackend
    )
    async with cls(
        base_url=str(cfg.base_url),
        pinned_model_revision=cfg.pinned_model_revision,
        max_tokens=cfg.max_tokens,
        seed=cfg.seed,
        json_mode=cfg.json_mode,
        reasoning_effort=cfg.reasoning_effort,
    ) as backend:
        await run_judge(sheet, cfg, backend, root)


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=("dry-run", "run"))
    parser.add_argument("--sheet", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path("configs/judge.yaml"))
    parser.add_argument(
        "--out-root",
        type=Path,
        default=Path("runs/judge"),
        help="Parent of the `<judge_version>` folder; one per sheet, each with its own budget cap",
    )
    args = parser.parse_args(argv)
    offline = args.command == "dry-run"
    try:
        cfg = load_judge_config(args.config, dry_run=offline)
        if offline:
            logger.info("%s", json.dumps(dry_run(read_sheet(args.sheet), cfg), ensure_ascii=False))
        else:
            asyncio.run(_live(args.sheet, cfg, args.out_root))
    except (RuntimeError, ValueError, OSError) as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
