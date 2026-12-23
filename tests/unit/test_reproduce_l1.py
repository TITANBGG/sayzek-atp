"""Unit tests for L1 reproducibility script (`scripts/reproduce.py`, AUD-RES-05)."""

from __future__ import annotations

from pathlib import Path

from sayzek.telemetry import CostRecord, JsonlTelemetryWriter, StageTimings, TelemetryRecord


def test_reproduce_fails_when_the_run_has_no_telemetry(tmp_path: Path) -> None:
    """An empty run is an error; the command used to report success with nothing reproduced."""
    import scripts.reproduce as reproduce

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
