"""Closed-loop load test of a running local gateway (Faz 3.3 latency, Faz 3.4 load).

Protocol of docs/metrics.md: the warm-up is dropped, every cell is repeated (5 times by default),
the number of simultaneous requests is fixed, and P50/P95/P99 are reported apart for requests that
the cascade escalated and those that it did not. A baseline model ("always large") can run next to
the policy; the two alternate their order from repeat to repeat, so that drift hits both.

Client time covers the whole streamed answer. The gateway's telemetry file says, per question,
whether the request escalated or came from the cache, and gives the time to the first token.
The key comes from `SAYZEK_LOAD_TEST_KEY`; its `rpm_limit` must allow the load.
"""

import argparse
import asyncio
import json
import logging
import os
import random
import time
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from scripts.bench_gateway import environment_info
from scripts.bench_latency import percentile, summarize_samples
from scripts.faz1_val_analysis import _membership_sha256, read_jsonl

from sayzek.config import validate_loopback_host
from sayzek.telemetry import TelemetryRecord, hash_text, read_records

logger = logging.getLogger(__name__)
KEY_ENV = "SAYZEK_LOAD_TEST_KEY"
GROUPS = ("not_escalated", "escalated", "cache")


@dataclass(frozen=True)
class Plan:
    """What one load test sends."""

    model: str
    baseline_model: str | None
    prompts: tuple[str, ...]
    concurrency: tuple[int, ...] = (5, 10)
    repeats: int = 5
    warmup: int = 5
    max_tokens: int | None = None
    telemetry_path: Path = Path("runs/gateway-telemetry.jsonl")
    max_requests: int = 500
    telemetry_wait_s: float = 5.0

    def policies(self) -> list[tuple[str, str]]:
        """Return `(policy name, model id)` pairs."""
        pairs = [("policy", self.model)]
        return [*pairs, ("baseline", self.baseline_model)] if self.baseline_model else pairs

    def request_count(self) -> int:
        """Count every request, warm-up included."""
        measured = len(self.concurrency) * self.repeats * len(self.prompts)
        return len(self.policies()) * (self.warmup + measured)


@dataclass(frozen=True)
class Sample:
    """One measured request; `error` is set when no complete answer arrived."""

    policy: str
    concurrency: int
    repeat: int
    client_ms: float
    ttft_ms: float | None
    escalated: bool
    cached: bool
    error: str | None


def check_base_url(url: str) -> None:
    """Accept only a gateway on this machine; load on somebody else's server is never wanted."""
    parts = urlsplit(url)
    if parts.scheme != "http":
        msg = f"The local gateway speaks plain http; got {url!r}"
        raise ValueError(msg)
    validate_loopback_host(parts.hostname or "")


def load_prompts(items: Path, manifest: Path, count: int, *, seed: int = 42) -> tuple[str, ...]:
    """Draw distinct prompts from a file that is exactly the pinned train or val split."""
    rows = read_jsonl(items)
    pinned = json.loads(manifest.read_text(encoding="utf-8"))["membership_sha256"]
    membership = _membership_sha256({str(row["item_id"]) for row in rows})
    if membership not in (pinned["train"], pinned["val"]):
        msg = f"{items} is not the train or val split of {manifest}"
        raise ValueError(msg)
    distinct = list(dict.fromkeys(str(row["prompt"]) for row in rows))
    if count > len(distinct):
        msg = f"Only {len(distinct)} distinct prompts, {count} asked"
        raise ValueError(msg)
    return tuple(random.Random(seed).sample(distinct, count))


def _prompt_sha(prompt: str) -> str:
    return hash_text(f"user:{prompt}")  # as the gateway writes it for one user message


async def _ask(client: httpx.AsyncClient, plan: Plan, model: str, prompt: str) -> tuple[float, str]:
    """Send one streamed request; return its time and an error label (empty when complete)."""
    body: dict[str, Any] = {
        "model": model,
        "stream": True,
        "messages": [{"role": "user", "content": prompt}],
    }
    if plan.max_tokens:
        body["max_tokens"] = plan.max_tokens
    start = time.perf_counter()
    error = "incomplete_stream"
    try:
        async with client.stream("POST", "/v1/chat/completions", json=body) as response:
            if response.status_code != 200:
                await response.aread()
                error = f"http_{response.status_code}"
            else:
                async for line in response.aiter_lines():
                    if line.strip() == "data: [DONE]":
                        error = ""
    except httpx.HTTPError as exc:
        error = type(exc).__name__
    return (time.perf_counter() - start) * 1000.0, error


async def _batch(
    client: httpx.AsyncClient, plan: Plan, model: str, prompts: Sequence[str], concurrency: int
) -> list[tuple[str, float, str]]:
    """Ask every prompt once with `concurrency` clients that never wait for each other."""
    queue: Iterator[str] = iter(prompts)
    results: list[tuple[str, float, str]] = []

    async def worker() -> None:
        for prompt in queue:
            results.append((prompt, *await _ask(client, plan, model, prompt)))

    await asyncio.gather(*(worker() for _ in range(concurrency)))
    return results


async def _new_records(
    plan: Plan, seen: int, results: Sequence[tuple[str, float, str]]
) -> dict[str, TelemetryRecord]:
    """Wait for the telemetry rows of one batch; stop when they are not exactly ours."""
    expected = Counter(_prompt_sha(prompt) for prompt, _, error in results if not error)
    deadline = time.perf_counter() + plan.telemetry_wait_s
    while True:
        rows = [r for r in read_records(plan.telemetry_path)[seen:] if r.error is None]
        found = Counter(str(r.prompt_sha256) for r in rows)
        if found == expected:
            return {str(r.prompt_sha256): r for r in rows}
        if time.perf_counter() > deadline:
            msg = (
                f"{plan.telemetry_path} has {len(rows)} new clean telemetry rows for "
                f"{expected.total()} answers: wrong file, or the gateway has other traffic"
            )
            raise RuntimeError(msg)
        await asyncio.sleep(0.05)


async def run_plan(client: httpx.AsyncClient, plan: Plan) -> list[Sample]:
    """Run warm-up and all cells; return the measured requests only."""
    if plan.request_count() > plan.max_requests:
        msg = f"The plan sends {plan.request_count()} requests; max_requests={plan.max_requests}"
        raise ValueError(msg)
    if len(set(plan.prompts)) != len(plan.prompts) or not plan.prompts:
        msg = "Prompts must be distinct and not empty: telemetry rows are matched by prompt"
        raise ValueError(msg)
    for _, model in plan.policies():
        warmup = [plan.prompts[i % len(plan.prompts)] for i in range(plan.warmup)]
        seen = len(read_records(plan.telemetry_path))
        results = await _batch(client, plan, model, warmup, max(plan.concurrency))
        await _new_records(plan, seen, results)  # a late row must not enter the first cell
    samples: list[Sample] = []
    for concurrency in plan.concurrency:
        for repeat in range(plan.repeats):
            policies = plan.policies()
            for policy, model in policies if repeat % 2 == 0 else reversed(policies):
                seen = len(read_records(plan.telemetry_path))
                results = await _batch(client, plan, model, plan.prompts, concurrency)
                records = await _new_records(plan, seen, results)
                for prompt, client_ms, error in results:
                    record = None if error else records[_prompt_sha(prompt)]
                    scores = (record.scores if record else None) or {}
                    samples.append(
                        Sample(
                            policy=policy,
                            concurrency=concurrency,
                            repeat=repeat,
                            client_ms=client_ms,
                            ttft_ms=record.stage_ms.ttft if record else None,
                            escalated=scores.get("escalations", 0.0) > 0,
                            cached=bool(record and record.cache_decision in ("hit", "shared")),
                            error=error or None,
                        )
                    )
    return samples


def _group(sample: Sample) -> str:
    if sample.cached:
        return "cache"
    return "escalated" if sample.escalated else "not_escalated"


def summarize(samples: Sequence[Sample]) -> dict[str, Any]:
    """Summarize each policy at each load, and compare the P95 of requests not escalated."""
    cells: list[dict[str, Any]] = []
    for concurrency, policy in dict.fromkeys((s.concurrency, s.policy) for s in samples):
        chosen = [s for s in samples if (s.concurrency, s.policy) == (concurrency, policy)]
        groups: dict[str, Any] = {}
        for name in GROUPS:
            rows = [s for s in chosen if s.error is None and _group(s) == name]
            if not rows:
                continue
            repeats = sorted({s.repeat for s in rows})
            ttft = [s.ttft_ms for s in rows if s.ttft_ms is not None]
            groups[name] = {
                "requests": len(rows),
                "client_ms": summarize_samples([s.client_ms for s in rows]),
                "per_repeat_p95_ms": [
                    percentile(sorted(s.client_ms for s in rows if s.repeat == r), 95.0)
                    for r in repeats
                ],
                "ttft_ms": summarize_samples(ttft) if ttft else None,
            }
        cells.append(
            {
                "policy": policy,
                "concurrency": concurrency,
                "requests": len(chosen),
                "errors": dict(Counter(s.error for s in chosen if s.error)),
                "groups": groups,
            }
        )
    p95 = {
        (c["policy"], c["concurrency"]): c["groups"]["not_escalated"]["client_ms"]["p95_ms"]
        for c in cells
        if "not_escalated" in c["groups"]
    }
    check = [
        {
            "concurrency": load,
            "policy_p95_ms": value,
            "baseline_p95_ms": p95["baseline", load],
            "holds": value <= p95["baseline", load],
        }
        for (policy, load), value in p95.items()
        if policy == "policy" and ("baseline", load) in p95
    ]
    return {"cells": cells, "p95_check": check}


def write_report(report: dict[str, Any], out_dir: Path) -> None:
    """Write JSON and a Markdown table to a new folder; earlier results are never replaced."""
    out_dir.mkdir(parents=True, exist_ok=False)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    (out_dir / "load_test.json").write_text(text + "\n", encoding="utf-8")
    names = {
        "not_escalated": "yükseltilmeyen",
        "escalated": "yükseltilen",
        "cache": "önbellekten",
    }
    lines = [
        "| Politika | Eşzamanlı | Grup | İstek | P50 (ms) | P95 (ms) | P99 (ms) "
        "| Tekrar başına P95 | TTFT P95 (ms) | Hata |",
        "| :--- | ---: | :--- | ---: | ---: | ---: | ---: | :--- | ---: | ---: |",
    ]
    for cell in report["cells"]:
        start = f"| {cell['policy']} | {cell['concurrency']} |"
        errors = sum(cell["errors"].values())
        if not cell["groups"]:
            lines.append(f"{start} – | 0 | – | – | – | – | – | {errors} |")
        for name, group in cell["groups"].items():
            ms = group["client_ms"]
            repeats = " / ".join(f"{v:.0f}" for v in group["per_repeat_p95_ms"])
            ttft = f"{group['ttft_ms']['p95_ms']:.0f}" if group["ttft_ms"] else "–"
            lines.append(
                f"{start} {names[name]} | {group['requests']} | {ms['p50_ms']:.0f} | "
                f"{ms['p95_ms']:.0f} | {ms['p99_ms']:.0f} | {repeats} | {ttft} | {errors} |"
            )
    lines.append("")
    lines += [
        f"- {row['concurrency']} eşzamanlı istekte yükseltilmeyen P95 `≤` hep-büyük P95: "
        f"**{'evet' if row['holds'] else 'hayır'}** "
        f"({row['policy_p95_ms']:.0f} ms, {row['baseline_p95_ms']:.0f} ms)"
        for row in report["p95_check"]
    ]
    (out_dir / "load_test.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


async def _run(args: argparse.Namespace, plan: Plan) -> None:
    headers = {"Authorization": f"Bearer {os.environ[KEY_ENV]}"}
    limits = httpx.Limits(max_connections=max(plan.concurrency))
    async with httpx.AsyncClient(
        base_url=args.base_url, headers=headers, timeout=args.timeout_s, limits=limits
    ) as client:
        samples = await run_plan(client, plan)
    settings = {k: v for k, v in asdict(plan).items() if k != "prompts"}
    settings |= {"telemetry_path": str(plan.telemetry_path), "prompts": len(plan.prompts)}
    report = {"settings": settings, "environment": environment_info(), **summarize(samples)}
    write_report(report, args.out_dir)


def main(argv: Sequence[str] | None = None) -> int:
    """Print the size of the plan, or run it with `--live`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description="Load test a running local gateway.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--model", required=True)
    parser.add_argument("--baseline-model", help="'always large' model for the P95 comparison")
    parser.add_argument("--items", type=Path, required=True, help="train or val items (JSONL)")
    parser.add_argument("--split-manifest", type=Path, required=True)
    parser.add_argument("--prompts", type=int, default=20)
    parser.add_argument("--concurrency", type=int, nargs="+", default=[5, 10])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--max-tokens", type=int)
    parser.add_argument("--max-requests", type=int, default=500)
    parser.add_argument("--timeout-s", type=float, default=600.0)
    parser.add_argument("--telemetry", type=Path, default=Path("runs/gateway-telemetry.jsonl"))
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--live", action="store_true", help="send the requests (uses quota)")
    args = parser.parse_args(argv)
    check_base_url(args.base_url)
    if args.out_dir.exists():
        parser.error(f"{args.out_dir} exists; every run needs a new folder")
    plan = Plan(
        model=args.model,
        baseline_model=args.baseline_model,
        prompts=load_prompts(args.items, args.split_manifest, args.prompts),
        concurrency=tuple(args.concurrency),
        repeats=args.repeats,
        warmup=args.warmup,
        max_tokens=args.max_tokens,
        telemetry_path=args.telemetry,
        max_requests=args.max_requests,
    )
    logger.info("Plan: %d requests (cap %d)", plan.request_count(), plan.max_requests)
    if not args.live:
        logger.info("Nothing was sent; add --live to run")
        return 0
    if not os.environ.get(KEY_ENV):
        parser.error(f"{KEY_ENV} is not set")
    asyncio.run(_run(args, plan))
    logger.info("Wrote %s", args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
