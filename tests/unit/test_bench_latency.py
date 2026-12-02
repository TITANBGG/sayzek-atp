"""Unit tests for the stage-level latency benchmark script."""

import json
from pathlib import Path

import pytest
from scripts.bench_latency import benchmark_stages, main, percentile


def test_percentile_calculations_and_validation() -> None:
    """percentile computes linear-interpolated P50/P95/P99 and rejects empty inputs."""
    values = [float(x) for x in range(1, 101)]
    assert percentile(values, 50.0) == pytest.approx(50.5)
    assert percentile(values, 95.0) == pytest.approx(95.05)
    assert percentile(values, 99.0) == pytest.approx(99.01)

    with pytest.raises(ValueError):
        percentile([], 50.0)
    with pytest.raises(ValueError):
        percentile([1.0], 101.0)


def test_benchmark_stages_warmup_and_separate_cpu_gpu_reporting() -> None:
    """Warmup iterations are excluded and CPU/GPU embedding metrics stay strictly separate."""
    ticks = iter([float(i) * 0.001 for i in range(1000)])
    report = benchmark_stages(
        warmup=2,
        repeats=4,
        embed_device="none",
        clock=lambda: next(ticks),
    )

    assert report["stages"]["normalize"]["n"] == 4
    assert report["stages"]["normalize"]["p50_ms"] == pytest.approx(1.0)
    assert report["stages"]["embed_cpu"] == "TODO(ölçülecek)"
    assert report["stages"]["embed_cuda"] == "TODO(ölçülecek)"

    ticks_cpu = iter([float(i) * 0.002 for i in range(1000)])
    cpu_calls: list[str] = []
    report_cpu = benchmark_stages(
        warmup=1,
        repeats=3,
        embed_device="cpu",
        embed_fn=lambda text: cpu_calls.append(text),
        clock=lambda: next(ticks_cpu),
    )
    assert len(cpu_calls) == 8  # 4 embed + 4 normalize-then-embed pipeline calls
    assert report_cpu["stages"]["embed_cpu"]["n"] == 3
    assert report_cpu["stages"]["embed_cpu"]["p95_ms"] == pytest.approx(2.0)
    assert report_cpu["stages"]["embed_cuda"] == "TODO(ölçülecek)"


def test_bench_latency_cli_writes_json_and_markdown(tmp_path: Path) -> None:
    """CLI outputs latency_summary.json and latency_summary.md without real GPU."""
    rc = main(
        [
            "--embed-device",
            "none",
            "--warmup",
            "1",
            "--repeats",
            "5",
            "--out-dir",
            str(tmp_path),
        ]
    )
    assert rc == 0
    json_file = tmp_path / "latency_summary.json"
    md_file = tmp_path / "latency_summary.md"
    assert json_file.exists()
    assert md_file.exists()

    parsed = json.loads(json_file.read_text(encoding="utf-8"))
    assert parsed["stages"]["normalize"]["n"] == 5
    assert parsed["stages"]["embed_cpu"] == "TODO(ölçülecek)"
    assert parsed["stages"]["embed_cuda"] == "TODO(ölçülecek)"
    assert "TODO(ölçülecek)" in md_file.read_text(encoding="utf-8")
