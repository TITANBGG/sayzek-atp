"""Unit tests for L1 reproducibility script (`scripts/reproduce.py`, AUD-RES-05)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from sayzek.telemetry import CostRecord, JsonlTelemetryWriter, StageTimings, TelemetryRecord


def test_reproduce_handles_missing_and_empty_runs_dir(tmp_path: Path) -> None:
    """reproduce.main returns 0 on missing/empty runs dir, and 1 for missing --run-dir."""
    import scripts.reproduce as reproduce

    assert reproduce.main(["--runs-dir", str(tmp_path / "does_not_exist")]) == 0

    empty_dir = tmp_path / "empty_runs"
    empty_dir.mkdir()
    assert reproduce.main(["--runs-dir", str(empty_dir)]) == 0

    assert reproduce.main(["--run-dir", str(tmp_path / "missing_run")]) == 1


def test_reproduce_handles_gateway_telemetry_without_scores(tmp_path: Path) -> None:
    """Gateway telemetry rows (`scores: {}` / `null`) must not trigger DuckDB BinderException."""
    import scripts.reproduce as reproduce

    run_dir = tmp_path / "gw_run"
    run_dir.mkdir()
    writer = JsonlTelemetryWriter(run_dir / "telemetry.jsonl")
    writer.write_sync(
        TelemetryRecord(
            request_id="req-gw-1",
            tenant="t1",
            route_decision="B0",
            tier="small",
            model_revision="gemma-4-31b@google/gemma-4-31b",
            tokens_in=120,
            tokens_out=30,
            stage_ms=StageTimings(upstream=50.0, total=55.0),
            cost=CostRecord(usd=0.0001),
            scores={},
            redacted=True,
        )
    )
    writer.write_sync(
        TelemetryRecord(
            request_id="req-gw-2",
            tenant="t1",
            route_decision="B0",
            tier="small",
            model_revision="gemma-4-31b@google/gemma-4-31b",
            tokens_in=80,
            tokens_out=20,
            stage_ms=StageTimings(upstream=40.0, total=45.0),
            cost=CostRecord(usd=0.0002),
            scores={"other": 1.0},
            redacted=True,
        )
    )

    out_dir = tmp_path / "tables"
    csv_path, md_path = reproduce.reproduce_run(run_dir, out_dir)
    csv_text = csv_path.read_text(encoding="utf-8")
    assert "B0,2,0.0000,200,50" in csv_text
    assert "| B0 | 2 | 0.00 | 200 | 50 |" in md_path.read_text(encoding="utf-8")


def test_latest_run_dir_prefers_newest_created_at_over_lexicographic_name(tmp_path: Path) -> None:
    """`_latest_run_dir` ranks by manifest created_at / mtime rather than name (`p` > `2`)."""
    import scripts.reproduce as reproduce

    runs_dir = tmp_path / "runs"
    older_lex_higher = runs_dir / "pilot-b0-b1"
    newer_dated = runs_dir / "20261206-010000-deadbeef"
    older_lex_higher.mkdir(parents=True)
    newer_dated.mkdir(parents=True)

    (older_lex_higher / "telemetry.jsonl").write_text('{"route_decision":"B0"}\n', encoding="utf-8")
    (older_lex_higher / "manifest.json").write_text(
        json.dumps({"created_at": datetime(2026, 12, 2, 10, 0, tzinfo=UTC).isoformat()}),
        encoding="utf-8",
    )

    (newer_dated / "telemetry.jsonl").write_text('{"route_decision":"B1"}\n', encoding="utf-8")
    (newer_dated / "manifest.json").write_text(
        json.dumps({"created_at": datetime(2026, 12, 6, 1, 0, tzinfo=UTC).isoformat()}),
        encoding="utf-8",
    )

    # Also ensure mtime fallback works when manifest is absent/malformed.
    no_manifest = runs_dir / "aaa-newest-mtime"
    no_manifest.mkdir(parents=True)
    tel_no_manifest = no_manifest / "telemetry.jsonl"
    tel_no_manifest.write_text('{"route_decision":"B0"}\n', encoding="utf-8")
    os.utime(tel_no_manifest, (1_700_000_000, 1_700_000_000))

    assert reproduce._latest_run_dir(runs_dir) == newer_dated
