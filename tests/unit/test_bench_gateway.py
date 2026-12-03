"""Unit tests for the gateway overhead benchmark script (Stage 6, Y1/Y5)."""

import json
from pathlib import Path

from scripts.bench_gateway import Scenario, build_sse_chunks, main, run_scenario


def test_build_sse_chunks_has_content_usage_and_done() -> None:
    """Chunks are N content events, one usage event, and the [DONE] terminator."""
    chunks = build_sse_chunks(3)
    assert len(chunks) == 5
    assert b'"usage"' in chunks[3]
    assert chunks[-1] == b"data: [DONE]\n\n"


async def test_run_scenario_reports_overhead_without_errors(tmp_path: Path) -> None:
    """A small concurrent streaming run yields one clean telemetry row per measured request."""
    result = await run_scenario(
        Scenario("stream_tiny", stream=True, n_chunks=5, concurrency=4),
        warmup=2,
        repeats=8,
        work_dir=tmp_path,
    )
    assert result["client_ms"]["n"] == 8
    assert result["gateway_overhead_ms"]["n"] == 8
    assert result["gateway_overhead_ms"]["p50_ms"] >= 0.0
    assert result["throughput_rps"] > 0.0


def test_main_writes_json_and_markdown(tmp_path: Path) -> None:
    """The CLI writes both report files for every default scenario."""
    assert main(["--warmup", "1", "--repeats", "4", "--out-dir", str(tmp_path)]) == 0
    report = json.loads((tmp_path / "gateway_overhead.json").read_text(encoding="utf-8"))
    assert len(report["scenarios"]) == 6
    assert "Ek yük P95" in (tmp_path / "gateway_overhead.md").read_text(encoding="utf-8")
