"""Tests for Faz 0.8 multi-target embedding latency (CPU fp32 / CPU ONNX int8 / CUDA)."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from scripts.bench_latency import (
    E5_QUERY_PREFIX,
    benchmark_stages,
    load_prompts,
    main,
    pick_quantization_config,
    stage_key,
)


def test_stage_key_names_are_stable() -> None:
    assert stage_key("cpu", "st-fp32") == "embed_cpu"
    assert stage_key("cuda", "st-fp32") == "embed_cuda"
    assert stage_key("cpu", "onnx-int8") == "embed_cpu_onnx_int8"


def test_load_prompts_reads_jsonl_prompt_field(tmp_path: Path) -> None:
    path = tmp_path / "p.jsonl"
    path.write_text(
        json.dumps({"prompt": "Merhaba"}) + "\n\n" + json.dumps({"prompt": "İkinci"}) + "\n",
        encoding="utf-8",
    )
    assert load_prompts(path) == ["Merhaba", "İkinci"]
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps({"text": "x"}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="prompt"):
        load_prompts(bad)


@pytest.mark.parametrize(
    ("flags", "expected"),
    [("fpu sse avx2 avx512f avx512_vnni", "avx512_vnni"), ("fpu sse avx2", "avx2"), ("", "avx2")],
)
def test_pick_quantization_config(flags: str, expected: str) -> None:
    assert pick_quantization_config(flags) == expected


def test_targets_measure_embed_and_pipeline_separately_with_e5_prefix() -> None:
    calls: list[tuple[str, str, str]] = []

    def factory(device: str, backend: str) -> Callable[[str], object]:
        return lambda text: calls.append((device, backend, text))

    ticks = iter(float(i) * 0.001 for i in range(10_000))
    report = benchmark_stages(
        warmup=1,
        repeats=3,
        targets=[("cpu", "st-fp32"), ("cpu", "onnx-int8"), ("cuda", "st-fp32")],
        embed_factory=factory,
        prompts=["İSTANBUL'da Kargo"],
        clock=lambda: next(ticks),
    )
    stages = report["stages"]
    for key in ("embed_cpu", "embed_cpu_onnx_int8", "embed_cuda"):
        assert stages[key]["n"] == 3
        assert stages[f"pipeline_{key}"]["n"] == 3
    # every embedder call carries the e5 query prefix; pipeline calls embed normalized text
    assert all(text.startswith(E5_QUERY_PREFIX) for _, _, text in calls)
    raw = [t for _, _, t in calls if "İSTANBUL" in t]
    normalized = [t for _, _, t in calls if "İSTANBUL" not in t]
    assert raw and normalized
    assert report["targets"] == [["cpu", "st-fp32"], ["cpu", "onnx-int8"], ["cuda", "st-fp32"]]
    assert report["prompt_chars"]["n"] == 1


def test_failed_target_is_recorded_and_others_continue() -> None:
    def factory(device: str, backend: str) -> Callable[[str], object]:
        if backend == "onnx-int8":
            msg = "export failed"
            raise RuntimeError(msg)
        return lambda text: None

    report = benchmark_stages(
        warmup=0,
        repeats=2,
        targets=[("cpu", "onnx-int8"), ("cpu", "st-fp32")],
        embed_factory=factory,
    )
    assert report["stages"]["embed_cpu_onnx_int8"].startswith("HATA: RuntimeError: export failed")
    assert report["stages"]["embed_cpu"]["n"] == 2
    assert report["errors"] == ["embed_cpu_onnx_int8"]


def test_cuda_int8_target_is_rejected() -> None:
    with pytest.raises(ValueError, match="CPU-only"):
        benchmark_stages(targets=[("cuda", "onnx-int8")], embed_factory=lambda d, b: lambda t: None)


def test_cli_returns_error_code_when_backend_missing(tmp_path: Path) -> None:
    # sentence-transformers is not installed in the GPU-free test environment
    rc = main(["--targets", "cpu:st-fp32", "--repeats", "2", "--out-dir", str(tmp_path)])
    assert rc == 1
    report = json.loads((tmp_path / "latency_summary.json").read_text(encoding="utf-8"))
    assert report["stages"]["embed_cpu"].startswith("HATA:")
    assert "environment" in report and "python" in report["environment"]
