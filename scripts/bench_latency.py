"""Stage-level latency benchmark for Turkish normalization and embedding (Faz 0.8).

Targets are local SentenceTransformer models (CPU fp32, CPU ONNX int8, CUDA fp32) or the remote
EVREN ``/v1/embeddings`` endpoint (``remote:evren-api``, option A, 2026-12-03). The remote target
reuses one keep-alive HTTP client, as the gateway would, so the timing includes the network.
"""

import argparse
import importlib
import json
import logging
import math
import os
import platform
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal

import httpx

from sayzek.config import load_env_file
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


EmbedDevice = Literal["cpu", "cuda"]
EmbedBackend = Literal["st-fp32", "onnx-int8"]
EmbedFactory = Callable[[str, str], Callable[[str], object]]
E5_QUERY_PREFIX = "query: "
REMOTE_BACKEND = "evren-api"
REMOTE_DEFAULT_MODEL = "qwen3-embedding-8b"


class RemoteEmbedder:
    """Call an OpenAI-compatible ``/embeddings`` endpoint; count calls, tokens and credits."""

    def __init__(self, *, client: httpx.Client, model: str, api_key: str) -> None:
        self._client = client
        self._model = model
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self.calls = 0
        self.prompt_tokens = 0
        self.credits = 0.0
        self.transport_retries = 0

    def _post(self, text: str) -> httpx.Response:
        return self._client.post(
            "embeddings", json={"model": self._model, "input": text}, headers=self._headers
        )

    def __call__(self, text: str) -> object:
        # A dropped keep-alive connection is retried once; the retry stays inside the timing.
        try:
            response = self._post(text)
        except httpx.TransportError as exc:
            self.transport_retries += 1
            logger.warning("Transport error, retrying once: %s", exc)
            response = self._post(text)
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        usage = body.get("usage") or {}
        self.calls += 1
        self.prompt_tokens += int(usage.get("prompt_tokens", 0) or 0)
        evren = usage.get("evren") or {}
        self.credits += float(evren.get("credits_charged_cr", 0.0) or 0.0)
        return body["data"][0]["embedding"]


TODO_MARKER = "TODO(ölçülecek)"


def stage_key(device: str, backend: str) -> str:
    """Return the report key for an embedding target (legacy keys kept for fp32)."""
    suffix = "" if backend == "st-fp32" else "_" + backend.replace("-", "_")
    return f"embed_{device}{suffix}"


def pick_quantization_config(cpu_flags: str) -> str:
    """Choose the ONNX dynamic int8 quantization config supported by the CPU flags."""
    return "avx512_vnni" if "avx512_vnni" in cpu_flags.split() else "avx2"


def _cpu_flags() -> str:
    cpuinfo = Path("/proc/cpuinfo")
    if not cpuinfo.exists():
        return ""
    for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("flags"):
            return line.split(":", 1)[1]
    return ""


def load_prompts(path: Path) -> list[str]:
    """Load the ``prompt`` field of every non-empty JSONL line."""
    prompts: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if "prompt" not in record:
            msg = f"JSONL record without 'prompt' field in {path}"
            raise ValueError(msg)
        prompts.append(str(record["prompt"]))
    return prompts


def _load_embedder(
    model_name: str, device: str, backend: str, work_dir: Path
) -> Callable[[str], object]:
    """Load a SentenceTransformer embedder (fp32 PyTorch or dynamic int8 ONNX on CPU)."""
    try:
        st_mod: Any = importlib.import_module("sentence_transformers")
    except ModuleNotFoundError as exc:
        msg = (
            "Optional embedding backend `sentence-transformers` is not installed. "
            "Install `sentence-transformers[onnx]` before measuring embedding targets."
        )
        raise RuntimeError(msg) from exc

    if backend == "st-fp32":
        model = st_mod.SentenceTransformer(model_name, device=device)
    else:
        config = pick_quantization_config(_cpu_flags())
        save_dir = work_dir / "onnx-model"
        base = st_mod.SentenceTransformer(model_name, backend="onnx", device="cpu")
        base.save(str(save_dir))
        st_mod.export_dynamic_quantized_onnx_model(
            base, quantization_config=config, model_name_or_path=str(save_dir)
        )
        model = st_mod.SentenceTransformer(
            str(save_dir),
            backend="onnx",
            device="cpu",
            model_kwargs={"file_name": f"onnx/model_qint8_{config}.onnx"},
        )
        logger.info("ONNX int8 quantization config: %s", config)

    def _encode(text: str) -> object:
        return model.encode(text, normalize_embeddings=True)

    return _encode


def _measure_loop(
    fn: Callable[[str], object],
    *,
    warmup: int,
    repeats: int,
    clock: Callable[[], float],
    prompts: Sequence[str] = SAMPLE_PROMPTS,
) -> list[float]:
    """Run warmup iterations (discarded) followed by timed repeat iterations in ms."""
    n_prompts = len(prompts)
    for idx in range(warmup):
        fn(prompts[idx % n_prompts])

    samples_ms: list[float] = []
    for idx in range(repeats):
        prompt = prompts[idx % n_prompts]
        start = clock()
        fn(prompt)
        elapsed_ms = max(0.0, (clock() - start) * 1000.0)
        samples_ms.append(elapsed_ms)
    return samples_ms


def collect_environment() -> dict[str, Any]:
    """Record hardware and library versions so latency numbers stay interpretable."""
    env: dict[str, Any] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "cpu_quantization_config": pick_quantization_config(_cpu_flags()),
    }
    for name in ("torch", "onnxruntime", "sentence_transformers", "transformers", "optimum"):
        try:
            module: Any = importlib.import_module(name)
            env[f"{name}_version"] = str(getattr(module, "__version__", "?"))
        except ModuleNotFoundError:
            env[f"{name}_version"] = None
    try:
        torch_mod: Any = importlib.import_module("torch")
        env["torch_threads"] = int(torch_mod.get_num_threads())
        if torch_mod.cuda.is_available():
            env["cuda_device"] = str(torch_mod.cuda.get_device_name(0))
            env["cuda_device_count"] = int(torch_mod.cuda.device_count())
    except ModuleNotFoundError:
        pass
    return env


def benchmark_stages(
    *,
    warmup: int = 5,
    repeats: int = 50,
    embed_device: Literal["none", "cpu", "cuda"] = "none",
    embed_model: str = "intfloat/multilingual-e5-small",
    embed_fn: Callable[[str], object] | None = None,
    targets: Sequence[tuple[str, str]] | None = None,
    embed_factory: EmbedFactory | None = None,
    prompts: Sequence[str] = SAMPLE_PROMPTS,
    work_dir: Path = Path("runs/latency-bench/work"),
    clock: Callable[[], float] = time.perf_counter,
) -> dict[str, Any]:
    """Benchmark normalization and each embedding target (device × backend) separately.

    For every target two stages are timed: ``embed_*`` (embedding of the raw prompt) and
    ``pipeline_embed_*`` (normalization followed by embedding), the per-request cache overhead.
    A target that fails to load is recorded as ``HATA: ...`` and the others still run.
    """
    if warmup < 0 or repeats < 1:
        msg = "warmup must be >= 0 and repeats must be >= 1"
        raise ValueError(msg)
    if not prompts:
        msg = "prompts must not be empty"
        raise ValueError(msg)
    if targets is None:
        targets = [] if embed_device == "none" else [(embed_device, "st-fp32")]
    for device, backend in targets:
        if backend == "onnx-int8" and device != "cpu":
            msg = "onnx-int8 dynamic quantization is CPU-only"
            raise ValueError(msg)
    if embed_factory is None:
        if embed_fn is not None:
            legacy_fn = embed_fn

            def embed_factory(device: str, backend: str) -> Callable[[str], object]:
                return legacy_fn

        else:

            def embed_factory(device: str, backend: str) -> Callable[[str], object]:
                return _load_embedder(embed_model, device, backend, work_dir / device / backend)

    norm_samples = _measure_loop(
        normalize_turkish, warmup=warmup, repeats=repeats, clock=clock, prompts=prompts
    )
    stages: dict[str, Any] = {
        "normalize": summarize_samples(norm_samples),
        "embed_cpu": TODO_MARKER,
        "embed_cuda": TODO_MARKER,
    }
    errors: list[str] = []
    for device, backend in targets:
        key = stage_key(device, backend)
        try:
            raw_fn = embed_factory(device, backend)

            prefix = "" if backend == REMOTE_BACKEND else E5_QUERY_PREFIX

            def embed(text: str, fn: Callable[[str], object] = raw_fn, pre: str = prefix) -> object:
                return fn(pre + text)

            def pipeline(
                text: str, fn: Callable[[str], object] = raw_fn, pre: str = prefix
            ) -> object:
                return fn(pre + normalize_turkish(text))

            stages[key] = summarize_samples(
                _measure_loop(embed, warmup=warmup, repeats=repeats, clock=clock, prompts=prompts)
            )
            stages[f"pipeline_{key}"] = summarize_samples(
                _measure_loop(
                    pipeline, warmup=warmup, repeats=repeats, clock=clock, prompts=prompts
                )
            )
        except Exception as exc:  # noqa: BLE001 - one failing target must not hide the others
            stages[key] = f"HATA: {type(exc).__name__}: {exc}"
            errors.append(key)
            logger.error("Embedding target %s failed: %s", key, exc)

    lengths = [float(len(p)) for p in prompts]
    return {
        "warmup": warmup,
        "repeats": repeats,
        "embed_model": embed_model,
        "e5_query_prefix": E5_QUERY_PREFIX,
        "targets": [[d, b] for d, b in targets],
        "prompt_chars": {
            "n": len(lengths),
            "mean": sum(lengths) / len(lengths),
            "max": max(lengths),
        },
        "stages": stages,
        "errors": errors,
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

    env = report.get("environment", {})
    if env:
        lines.append("")
        lines.extend(f"- `{name}`: `{value}`" for name, value in sorted(env.items()))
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
        help="Legacy single target: fp32 embedding on `cpu` or `cuda`.",
    )
    parser.add_argument(
        "--targets",
        type=str,
        default="",
        help="Comma-separated device:backend targets, e.g. cpu:st-fp32,cpu:onnx-int8,cuda:st-fp32.",
    )
    parser.add_argument(
        "--embed-model",
        type=str,
        default="intfloat/multilingual-e5-small",
    )
    parser.add_argument(
        "--prompts-file",
        type=Path,
        default=None,
        help="JSONL file whose `prompt` fields are used as inputs (default: built-in samples).",
    )
    parser.add_argument(
        "--remote-model",
        type=str,
        default=REMOTE_DEFAULT_MODEL,
        help=f"Model id for the remote:{REMOTE_BACKEND} target.",
    )
    parser.add_argument("--out-dir", type=Path, default=Path("runs/latency-bench"))
    args = parser.parse_args(argv)

    targets: list[tuple[str, str]] | None = None
    if args.targets:
        targets = []
        for spec in args.targets.split(","):
            device, _, backend = spec.strip().partition(":")
            targets.append((device, backend or "st-fp32"))
    prompts = load_prompts(args.prompts_file) if args.prompts_file else list(SAMPLE_PROMPTS)

    remote: RemoteEmbedder | None = None
    client: httpx.Client | None = None
    factory: EmbedFactory | None = None
    if targets and any(b == REMOTE_BACKEND for _, b in targets):
        env = {**load_env_file(Path(".env")), **os.environ}
        api_key = env.get("SAYZEK_UPSTREAM_API_KEY", "")
        base_url = env.get("SAYZEK_UPSTREAM_BASE_URL", "")
        if not api_key or not base_url:
            logger.error("SAYZEK_UPSTREAM_API_KEY / SAYZEK_UPSTREAM_BASE_URL not set")
            return 1
        client = httpx.Client(base_url=base_url.rstrip("/") + "/", timeout=30.0)
        remote = RemoteEmbedder(client=client, model=args.remote_model, api_key=api_key)
        local_model = args.embed_model
        work_dir = args.out_dir / "work"

        def factory(device: str, backend: str) -> Callable[[str], object]:
            if backend == REMOTE_BACKEND:
                assert remote is not None
                return remote
            return _load_embedder(local_model, device, backend, work_dir / device / backend)

    try:
        report = benchmark_stages(
            warmup=args.warmup,
            repeats=args.repeats,
            embed_device=args.embed_device,
            embed_model=args.embed_model,
            targets=targets,
            embed_factory=factory,
            prompts=prompts,
            work_dir=args.out_dir / "work",
        )
    except (RuntimeError, ValueError) as exc:
        logger.error("Latency benchmark failed: %s", exc)
        return 1
    finally:
        if client is not None:
            client.close()
    report["environment"] = collect_environment()
    if remote is not None:
        report["remote"] = {
            "model": args.remote_model,
            "host": httpx.URL(str(client.base_url) if client else "").host,
            "calls": remote.calls,
            "prompt_tokens": remote.prompt_tokens,
            "credits_cr": round(remote.credits, 6),
            "transport_retries": remote.transport_retries,
            "query_prefix": "",
        }
        logger.info(
            "evren_embed_usage model=%s calls=%d prompt_tokens=%d credits_cr=%.6f",
            args.remote_model,
            remote.calls,
            remote.prompt_tokens,
            remote.credits,
        )

    json_path, md_path = write_latency_report(report, args.out_dir)
    logger.info("Latency benchmark written to %s and %s", json_path, md_path)
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
