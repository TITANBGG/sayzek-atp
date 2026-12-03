"""Gateway pass-through overhead benchmark against a zero-latency mock upstream (Stage 6, Y1/Y5).

The gateway runs in-process behind `httpx.ASGITransport`; the upstream is an `httpx.MockTransport`
that answers instantly, so `stage_ms.total - stage_ms.upstream` in telemetry is the gateway's own
work (auth, quota, JSON handling, SSE inspection, telemetry). Real sockets and uvicorn HTTP parsing
are not included; numbers are a lower bound for the live gateway on the same machine.
"""

import argparse
import asyncio
import json
import logging
import platform
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.bench_latency import summarize_samples  # noqa: E402

from sayzek.gateway import (  # noqa: E402
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.telemetry import read_records  # noqa: E402

logger = logging.getLogger(__name__)

BENCH_KEY = "sk-bench-gateway"
BENCH_MODEL = "bench-small"


@dataclass(frozen=True)
class Scenario:
    """One benchmark cell: request kind, SSE content chunks, and client concurrency."""

    name: str
    stream: bool
    n_chunks: int
    concurrency: int


DEFAULT_SCENARIOS: tuple[Scenario, ...] = (
    Scenario("nonstream_c1", stream=False, n_chunks=0, concurrency=1),
    Scenario("stream_1chunk_c1", stream=True, n_chunks=1, concurrency=1),
    Scenario("stream_50chunk_c1", stream=True, n_chunks=50, concurrency=1),
    Scenario("stream_500chunk_c1", stream=True, n_chunks=500, concurrency=1),
    Scenario("nonstream_c32", stream=False, n_chunks=0, concurrency=32),
    Scenario("stream_50chunk_c32", stream=True, n_chunks=50, concurrency=32),
)


def build_sse_chunks(n_chunks: int) -> list[bytes]:
    """Build `n_chunks` content events, one `usage` event, and the `[DONE]` terminator."""
    chunks: list[bytes] = []
    for i in range(n_chunks):
        event = {
            "id": "bench",
            "object": "chat.completion.chunk",
            "choices": [{"index": 0, "delta": {"content": f"parça {i} "}, "finish_reason": None}],
        }
        chunks.append(f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode())
    usage = {
        "id": "bench",
        "object": "chat.completion.chunk",
        "choices": [],
        "usage": {
            "prompt_tokens": 12,
            "completion_tokens": n_chunks,
            "total_tokens": 12 + n_chunks,
        },
    }
    chunks.append(f"data: {json.dumps(usage)}\n\n".encode())
    chunks.append(b"data: [DONE]\n\n")
    return chunks


class _ListStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def __aiter__(self) -> Any:
        for chunk in self._chunks:
            yield chunk

    async def aclose(self) -> None:
        return None


def _mock_upstream(n_chunks: int) -> httpx.MockTransport:
    nonstream_body = {
        "id": "bench",
        "object": "chat.completion",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "tamam"}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        if json.loads(request.content).get("stream"):
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ListStream(build_sse_chunks(n_chunks)),
            )
        return httpx.Response(200, json=nonstream_body)

    return httpx.MockTransport(handler)


async def run_scenario(
    scenario: Scenario, *, warmup: int, repeats: int, work_dir: Path
) -> dict[str, Any]:
    """Run one scenario and summarize client latency, gateway overhead, and throughput."""
    telemetry_path = work_dir / f"telemetry-{scenario.name}.jsonl"
    telemetry_path.unlink(missing_ok=True)
    config = GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=True,
        api_keys=[
            ApiKeyPolicy(key=BENCH_KEY, tenant="bench", rpm_limit=10**9, daily_budget_usd=0.0)
        ],
        models=[ModelInfo(id=BENCH_MODEL, tier="small", revision="bench-rev")],
    )
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=_mock_upstream(scenario.n_chunks)
    )
    app = create_app(config=config, upstream_client=upstream)
    body = {
        "model": BENCH_MODEL,
        "stream": scenario.stream,
        "messages": [{"role": "user", "content": "Ankara'daki depo sevkiyatı geldi mi?"}],
    }
    headers = {"Authorization": f"Bearer {BENCH_KEY}"}
    client_ms: list[float] = []

    async def one(client: httpx.AsyncClient, record: bool) -> None:
        start = time.perf_counter()
        response = await client.post("/v1/chat/completions", json=body, headers=headers)
        response.raise_for_status()
        if scenario.stream and "data: [DONE]" not in response.text:
            msg = f"{scenario.name}: stream did not complete"
            raise RuntimeError(msg)
        if record:
            client_ms.append((time.perf_counter() - start) * 1000.0)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway") as client:
        for _ in range(warmup):
            await one(client, record=False)
        wall_start = time.perf_counter()
        done = 0
        while done < repeats:
            batch = min(scenario.concurrency, repeats - done)
            await asyncio.gather(*(one(client, record=True) for _ in range(batch)))
            done += batch
        wall_s = time.perf_counter() - wall_start
    await upstream.aclose()

    records = read_records(telemetry_path)[warmup:]
    errors = [r.error for r in records if r.error is not None]
    if errors or len(records) != repeats:
        msg = f"{scenario.name}: {len(records)} records, errors={errors[:3]}"
        raise RuntimeError(msg)
    overhead_ms = [max(0.0, r.stage_ms.total - (r.stage_ms.upstream or 0.0)) for r in records]
    return {
        "scenario": scenario.name,
        "stream": scenario.stream,
        "n_chunks": scenario.n_chunks,
        "concurrency": scenario.concurrency,
        "client_ms": summarize_samples(client_ms),
        "telemetry_total_ms": summarize_samples([r.stage_ms.total for r in records]),
        "gateway_overhead_ms": summarize_samples(overhead_ms),
        "throughput_rps": repeats / wall_s if wall_s > 0 else 0.0,
    }


def write_report(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    """Write the benchmark report as JSON and a Markdown table."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "gateway_overhead.json"
    md_path = out_dir / "gateway_overhead.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = [
        "| Senaryo | Eşzamanlılık | İstemci P50 | İstemci P95 | Ek yük P50 | Ek yük P95 "
        "| Ek yük P99 | İstek/sn |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in report["scenarios"]:
        c, o = row["client_ms"], row["gateway_overhead_ms"]
        lines.append(
            f"| `{row['scenario']}` | {row['concurrency']} | {c['p50_ms']:.2f} | "
            f"{c['p95_ms']:.2f} | {o['p50_ms']:.2f} | {o['p95_ms']:.2f} | {o['p99_ms']:.2f} | "
            f"{row['throughput_rps']:.0f} |"
        )
    lines.append("")
    lines.extend(f"- `{k}`: `{v}`" for k, v in sorted(report["environment"].items()))
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def environment_info() -> dict[str, str]:
    """Describe the host so results are never compared across machines silently."""
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "httpx": httpx.__version__,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint: run all scenarios and write the report under `--out-dir`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Measure SAYZEK-ATP gateway overhead.")
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--repeats", type=int, default=500)
    parser.add_argument("--out-dir", type=Path, default=Path("runs/bench-gateway"))
    args = parser.parse_args(argv)

    work_dir = args.out_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    results = [
        asyncio.run(
            run_scenario(scenario, warmup=args.warmup, repeats=args.repeats, work_dir=work_dir)
        )
        for scenario in DEFAULT_SCENARIOS
    ]
    report = {
        "warmup": args.warmup,
        "repeats": args.repeats,
        "environment": environment_info(),
        "scenarios": results,
    }
    json_path, md_path = write_report(report, args.out_dir)
    logger.info("Wrote %s and %s", json_path, md_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
