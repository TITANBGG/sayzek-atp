"""Synthetic blind sheets only. The runner never contacts a provider here."""

import asyncio
import csv
import hashlib
import json
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from scripts import run_comparison_judge
from scripts.export_comparison_labeling_sheet import format_rubric_items
from scripts.faz1_val_analysis import read_jsonl
from scripts.run_comparison_judge import (
    BudgetExceeded,
    dry_run,
    main,
    parse_rubric,
    read_sheet,
    run_judge,
)

from sayzek.scoring.judge import JudgeRawResponse
from sayzek.scoring.judge_backends import ModelRevisionDriftError, OpenAICompatibleJudgeBackend
from sayzek.scoring.judge_config import JudgeConfig

OK = '{"criteria":[{"index":1,"score":1,"reason":"ok"},{"index":2,"score":0}]}'


class Fake:
    def __init__(self, *answers: str) -> None:
        self.answers = iter(answers)
        self.calls: list[tuple[str, str]] = []

    async def complete(
        self, system_prompt: str, user_prompt: str, *, model_id: str
    ) -> JudgeRawResponse:
        self.calls.append((system_prompt, user_prompt))
        await asyncio.sleep(0)
        text = next(self.answers)
        if text == "stop":
            raise RuntimeError("interrupted")
        return JudgeRawResponse(
            text=text,
            returned_model="changed" if text == "drift" else "pinned",
            tokens_in=20,
            tokens_out=10,
        )


def config(**changes: object) -> JudgeConfig:
    fields = yaml.safe_load(Path("configs/judge.yaml").read_bytes())
    fields.update(
        provider="anthropic",
        base_url="https://example.invalid",
        model_id="alias",
        pinned_model_revision="pinned",
        judge_version="test",
        budget_usd_cap=1,
        price_in_per_1m=1,
        price_out_per_1m=2,
        price_source_url="https://example.invalid/pricing",
        price_checked_date="2026-12-01",
        max_parse_retries=1,
    )
    return JudgeConfig.model_validate({**fields, **changes})


def sheet(root: Path, *answers: str, extra: str = "not") -> Path:
    path = root / "blind.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            ["row_id", "item_id", "soru", "kaynaklar", "rubrik_maddeleri", "yanit", "R1", extra]
        )
        for idx, answer in enumerate(answers):
            w.writerow(
                [
                    str(idx),
                    "foo",
                    "question",
                    "sources",
                    format_rubric_items(["a", "b"]),
                    answer,
                    "1",
                    "hidden",
                ]
            )
    return path


def records(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_criteria_come_back_as_they_were_exported() -> None:
    """U+2028 and U+0085 are text; only line feeds separate the criteria."""
    rubric = ["A daha\u2028ucuz", "B\x85hızlı"]
    assert parse_rubric(format_rubric_items(rubric)) == rubric
    assert parse_rubric("1) a\r\n2) b") == ["a", "b"]


def test_read_sheet_accepts_excel_bom_and_export_columns(tmp_path: Path) -> None:
    path = tmp_path / "blind.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "row_id",
                "item_id",
                "soru",
                "kaynaklar",
                "rubrik_maddeleri",
                "yanit",
                *[f"R{i}" for i in range(1, 7)],
                "genel_puan",
                "not",
            ]
        )
        rubric = format_rubric_items(["a", "b"])
        writer.writerow(
            ["CAL-0001", "cmp-01", "question", "sources", rubric, "answer", *([""] * 8)]
        )

    rows = read_sheet(path)
    assert list(rows) == ["CAL-0001"]
    assert rows["CAL-0001"].item_id == "cmp-01"


def test_blind_only_and_no_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("SAYZEK_JUDGE_API_KEY", raising=False)
    path = sheet(tmp_path, "one", "two")
    caplog.set_level(logging.INFO)
    assert main(["dry-run", "--sheet", str(path)]) == 0
    assert "TODO(ölçülecek)" in caplog.text
    estimate = dry_run(read_sheet(path), config())
    assert estimate["rows"] == 2 and estimate["tokens_in_upper"] > 0
    assert 0 <= estimate["cost_usd_min"] < estimate["cost_usd_max"]
    for cmd in ("dry-run", "run"):
        with pytest.raises(SystemExit):
            main([cmd, "--sheet", str(path), "--key-csv", "secret.csv"])
    with pytest.raises(ValueError, match="blind"):
        read_sheet(sheet(tmp_path, "one", extra="tier"))
    with pytest.raises(ValueError, match="rubric"):
        path = sheet(tmp_path, "one")
        path.write_text(path.read_text().replace("2) b", "3) b"))
        read_sheet(path)


def test_every_sheet_gets_its_own_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """All sheets go to the calibrated judge, so `judge_version` cannot tell them apart."""

    class Backend(Fake):
        def __init__(self, **_settings: object) -> None:
            super().__init__(OK)

        async def __aenter__(self) -> "Backend":
            return self

        async def __aexit__(self, *_exc: object) -> None:
            return None

    monkeypatch.setattr(run_comparison_judge, "AnthropicMessagesJudgeBackend", Backend)
    settings = tmp_path / "judge.yaml"
    settings.write_text(yaml.safe_dump(config().model_dump(mode="json")), "utf-8")
    for name in ("calibration", "test"):
        (tmp_path / name).mkdir()
        blind = sheet(tmp_path / name, f"answer of {name}")
        out = ["--config", str(settings), "--out-root", str(tmp_path / name)]
        assert main(["run", "--sheet", str(blind), *out]) == 0
        assert len(records(tmp_path / name / "test" / "scores.jsonl")) == 1


async def test_resume_replay_and_invalid(tmp_path: Path) -> None:
    path = sheet(tmp_path, "one", "two", "one")
    out = tmp_path / "test"
    backend = Fake("broken", OK, "bad", "stop")
    with pytest.raises(RuntimeError, match="interrupted"):
        await run_judge(path, config(), backend, tmp_path)
    assert len(records(out / "calls.jsonl")) == 3
    original = (out / "calls.jsonl").read_bytes()
    backend = Fake("bad")
    await run_judge(path, config(), backend, tmp_path)
    assert len(backend.calls) == 1
    system, user = backend.calls[0]
    assert "hidden" not in user and "1) a\n2) b" in user
    key = hashlib.sha256(("judge-v1.0aliaspinned" + system + user).encode()).hexdigest()
    calls = records(out / "calls.jsonl")
    assert len(calls) == 4 and (out / "calls.jsonl").read_bytes().startswith(original)
    (invalid,) = records(out / "invalid.jsonl")
    assert invalid["status"] == "invalid" and invalid["overall_score"] is None
    assert invalid["call_key"] == key and invalid["tokens_in"] == 40
    assert invalid["cost_usd"] == pytest.approx(0.00008)
    scores = records(out / "scores.jsonl")
    assert {r["row_id"] for r in scores} == {"0", "2"}
    assert scores[0]["overall_score"] == 50 and scores[0]["criteria"][0]["reason"] == "ok"
    assert scores[0]["call_key"] == scores[1]["call_key"]
    await run_judge(path, config(), Fake(), tmp_path)
    assert records(out / "calls.jsonl") == calls and records(out / "scores.jsonl") == scores
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["tokens_in"] == 80 and manifest["tokens_out"] == 40
    assert manifest["cost_usd"] == pytest.approx(0.00016)
    assert manifest["disclosure_required"] and manifest["invalid_count"] == 1
    assert manifest["input_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert manifest["git_commit"] and manifest["config_sha256"] and manifest["finished_at"]
    with pytest.raises(ValueError, match="judge_version"):
        await run_judge(path, config(pinned_model_revision="new"), Fake(), tmp_path)


async def test_line_separators_in_the_judge_text_do_not_break_a_resume(tmp_path: Path) -> None:
    """JSON keeps U+2028 and U+0085 as they are, and `str.splitlines` breaks lines there."""
    reason = OK.replace("ok", "fiyat\u2028süre\u0085")
    path = sheet(tmp_path, "a", "b")
    with pytest.raises(RuntimeError, match="interrupted"):
        await run_judge(path, config(), Fake(reason, "stop"), tmp_path)
    resumed = Fake(OK)
    await run_judge(path, config(), resumed, tmp_path)
    assert len(resumed.calls) == 1
    assert [row["overall_score"] for row in read_jsonl(tmp_path / "test" / "scores.jsonl")] == [
        50.0,
        50.0,
    ]


@pytest.mark.parametrize("concurrency", [1, 2])
async def test_budget_counts_retries_and_restarts(tmp_path: Path, concurrency: int) -> None:
    one = sheet(tmp_path, "a")
    estimate = dry_run(read_sheet(one), config(max_parse_retries=0))
    cfg = config(budget_usd_cap=estimate["cost_usd_max"], concurrency=concurrency)
    path = sheet(tmp_path, "a", "b")
    backend = Fake("bad")
    for _ in range(2):
        with pytest.raises(BudgetExceeded):
            await run_judge(path, cfg, backend, tmp_path)
        assert len(backend.calls) == 1
    assert len(records(tmp_path / "test/calls.jsonl")) == 1
    await run_judge(path, config(), Fake(OK, OK), tmp_path)
    assert len(records(tmp_path / "test/scores.jsonl")) == 2


async def test_drift_stops_run(tmp_path: Path) -> None:
    backend = Fake("drift", OK)
    with pytest.raises(ModelRevisionDriftError):
        await run_judge(sheet(tmp_path, "one", "two"), config(), backend, tmp_path)
    assert len(backend.calls) == 1
    assert not records(tmp_path / "test/scores.jsonl")


async def test_http_drift_is_charged_and_blocks_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "test-credential"
    monkeypatch.setenv("SAYZEK_JUDGE_API_KEY", secret)
    path = sheet(tmp_path, "one", "two")
    requests = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(
            200,
            json={
                "model": "new-version",
                "usage": {"prompt_tokens": 7, "completion_tokens": 3},
                "choices": [{"message": {"content": OK}}],
            },
        )

    async with OpenAICompatibleJudgeBackend(
        base_url="https://example.invalid/v1",
        pinned_model_revision="pinned",
        max_tokens=10,
        transport=httpx.MockTransport(respond),
    ) as b:
        for _ in range(2):
            with pytest.raises(ModelRevisionDriftError):
                await run_judge(path, config(provider="openai"), b, tmp_path)
        assert requests == 1
        assert secret not in repr(vars(b))
    (attempt,) = records(tmp_path / "test/calls.jsonl")
    assert attempt["status"] == "drift" and attempt["returned_model"] == "new-version"
    manifest = json.loads((tmp_path / "test/manifest.json").read_bytes())
    assert manifest["tokens_in"] == 7 and manifest["tokens_out"] == 3
    assert manifest["status"] == "stopped"


async def test_journal_recovers_missing_projection(tmp_path: Path) -> None:
    path = sheet(tmp_path, "one", "two")
    await run_judge(path, config(concurrency=2), Fake(OK, OK), tmp_path)
    out = tmp_path / "test"
    # Simulate interruption between committing the second call and emitting its score.
    scores = out / "scores.jsonl"
    expected = records(scores)
    scores.write_bytes(scores.read_bytes().splitlines(keepends=True)[0])
    await run_judge(path, config(), Fake(), tmp_path)
    assert records(scores) == expected
    assert len(records(out / "calls.jsonl")) == 2


async def test_live_run_passes_the_configured_options_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAYZEK_JUDGE_API_KEY", "synthetic-judge-secret")
    seen: list[OpenAICompatibleJudgeBackend] = []

    async def capture(
        sheet: Path, cfg: JudgeConfig, judge: OpenAICompatibleJudgeBackend, root: Path
    ) -> None:
        seen.append(judge)

    monkeypatch.setattr(run_comparison_judge, "run_judge", capture)
    cfg = config(provider="openai-compatible", reasoning_effort="none", json_mode=True, seed=7)
    await run_comparison_judge._live(tmp_path / "blind.csv", cfg, tmp_path)
    assert (seen[0].reasoning_effort, seen[0].json_mode, seen[0].seed) == ("none", True, 7)
