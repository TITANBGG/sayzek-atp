"""Stage-level latency benchmark for Turkish normalization and CPU/GPU embedding (Faz 0.8)."""

import argparse
import importlib
import json
import logging
import math
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal

from sayzek.normalize import normalize_turkish

logger = logging.getLogger(__name__)

SAMPLE_PROMPTS: tuple[str, ...] = (
    "İSTANBUL merkezli sözleşmede teslim tarihi 18.12.2026 ve bütçe 1.250,50 TL midir?",
    "https://Example.COM/Path?Q=1 adresindeki `SELECT * FROM Users` sorgusu ne döner?",
    '{"ModelName": "Qwen2.5", "Count": 3} çıktısında kalan stok oranı %40 mı?',
    "Ankara'daki depo sevkiyatı geldi mi, yoksa yarın mı gelecek?",
)


def percentile(sorted_values: list[float], p: float) -> float:
    """Compute linear-interpolated percentile `p` in `[0, 100]` on sorted values."""
    if not sorted_values:
        msg = "sorted_values must not be empty"
        raise ValueError(msg)
    if not (0.0 <= p <= 100.0):
        msg = f"Percentile must be between 0 and 100, got {p}"
        raise ValueError(msg)
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = (p / 100.0) * (len(sorted_values) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    frac = pos - lo
    return sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac


def summarize_samples(samples_ms: list[float]) -> dict[str, Any]:
    """Summarize millisecond latency samples with count, mean, P50, P95, and P99."""
    ordered = sorted(samples_ms)
    return {
        "n": len(ordered),
        "mean_ms": sum(ordered) / len(ordered),
        "p50_ms": percentile(ordered, 50.0),
        "p95_ms": percentile(ordered, 95.0),
        "p99_ms": percentile(ordered, 99.0),
    }


def _load_embedder(model_name: str, device: Literal["cpu", "cuda"]) -> Callable[[str], object]:
    """Dynamically load SentenceTransformer embedder for optional hardware measurement."""
    try:
        st_mod = importlib.import_module("sentence_transformers")
    except ModuleNotFoundError as exc:
        msg = (
            "Optional embedding backend `sentence-transformers` is not installed. "
            "Install pilot dependencies before running `--embed-device cpu|cuda`."
        )
        raise RuntimeError(msg) from exc

    model = st_mod.SentenceTransformer(model_name, device=device)

    def _encode(text: str) -> object:
        return model.encode(text, normalize_embeddings=True)

    return _encode


def _measure_loop(
    fn: Callable[[str], object],
    *,
    warmup: int,
    repeats: int,
    clock: Callable[[], float],
) -> list[float]:
    """Run warmup iterations (discarded) followed by timed repeat iterations in ms."""
    n_prompts = len(SAMPLE_PROMPTS)
    for idx in range(warmup):
        fn(SAMPLE_PROMPTS[idx % n_prompts])

    samples_ms: list[float] = []
    for idx in range(repeats):
        prompt = SAMPLE_PROMPTS[idx % n_prompts]
        start = clock()
        fn(prompt)
        elapsed_ms = max(0.0, (clock() - start) * 1000.0)
        samples_ms.append(elapsed_ms)
    return samples_ms


def benchmark_stages(
    *,
    warmup: int = 5,
    repeats: int = 50,
    embed_device: Literal["none", "cpu", "cuda"] = "none",
    embed_model: str = "intfloat/multilingual-e5-small",
    embed_fn: Callable[[str], object] | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> dict[str, Any]:
    """Benchmark normalization and optionally CPU or CUDA embedding separately."""
    if warmup < 0 or repeats < 1:
        msg = "warmup must be >= 0 and repeats must be >= 1"
        raise ValueError(msg)

    norm_samples = _measure_loop(normalize_turkish, warmup=warmup, repeats=repeats, clock=clock)
    stages: dict[str, Any] = {
        "normalize": summarize_samples(norm_samples),
        "embed_cpu": "TODO(ölçülecek)",
        "embed_cuda": "TODO(ölçülecek)",
    }

    if embed_device != "none":
        fn = embed_fn or _load_embedder(embed_model, embed_device)
        embed_samples = _measure_loop(fn, warmup=warmup, repeats=repeats, clock=clock)
        key = "embed_cpu" if embed_device == "cpu" else "embed_cuda"
        stages[key] = summarize_samples(embed_samples)

    return {
        "warmup": warmup,
        "repeats": repeats,
        "embed_model": embed_model,
        "stages": stages,
    }


def write_latency_report(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    """Persist stage latency benchmark results as JSON and Markdown tables."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "latency_summary.json"
    md_path = out_dir / "latency_summary.md"

    json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    lines = [
        "| Stage | N | Mean (ms) | P50 (ms) | P95 (ms) | P99 (ms) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for stage_name, metrics in report["stages"].items():
        if isinstance(metrics, str):
            lines.append(f"| {stage_name} | - | {metrics} | {metrics} | {metrics} | {metrics} |")
        else:
            lines.append(
                f"| {stage_name} | {metrics['n']} | {metrics['mean_ms']:.4f} | "
                f"{metrics['p50_ms']:.4f} | {metrics['p95_ms']:.4f} | {metrics['p99_ms']:.4f} |"
            )

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for stage-level latency measurement."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Measure stage-level latencies for SAYZEK-ATP.")
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--repeats", type=int, default=50)
    parser.add_argument(
        "--embed-device",
        choices=["none", "cpu", "cuda"],
        default="none",
        help="Optional embedding device to measure separately (`cpu` or `cuda`).",
    )
    parser.add_argument(
        "--embed-model",
        type=str,
        default="intfloat/multilingual-e5-small",
    )
    parser.add_argument("--out-dir", type=Path, default=Path("runs/latency-bench"))
    args = parser.parse_args(argv)

    try:
        report = benchmark_stages(
            warmup=args.warmup,
            repeats=args.repeats,
            embed_device=args.embed_device,
            embed_model=args.embed_model,
        )
    except RuntimeError as exc:
        logger.error("Latency benchmark failed: %s", exc)
        return 1

    json_path, md_path = write_latency_report(report, args.out_dir)
    logger.info("Latency benchmark written to %s and %s", json_path, md_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
