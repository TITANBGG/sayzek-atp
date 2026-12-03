"""Faz 0.8 option A: EVREN remote embedding target (no network; httpx MockTransport)."""

import json
from collections.abc import Callable

import httpx
import pytest
from scripts.bench_latency import (
    REMOTE_BACKEND,
    RemoteEmbedder,
    benchmark_stages,
    stage_key,
)


def _transport(seen: list[httpx.Request], status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "busy"}})
        return httpx.Response(
            200,
            json={
                "data": [{"embedding": [0.1, 0.2], "index": 0}],
                "usage": {"prompt_tokens": 7, "evren": {"credits_charged_cr": "0.00002"}},
            },
        )

    return httpx.MockTransport(handler)


def test_remote_embedder_posts_openai_embeddings_and_tracks_usage() -> None:
    seen: list[httpx.Request] = []
    client = httpx.Client(base_url="https://up/v1", transport=_transport(seen))
    embedder = RemoteEmbedder(client=client, model="qwen3-embedding-8b", api_key="k")
    embedder("Kargom nerede?")
    embedder("İade nasıl yapılır?")
    assert [r.url.path for r in seen] == ["/v1/embeddings", "/v1/embeddings"]
    assert seen[0].headers["authorization"] == "Bearer k"
    assert json.loads(seen[0].content) == {"model": "qwen3-embedding-8b", "input": "Kargom nerede?"}
    assert embedder.calls == 2
    assert embedder.prompt_tokens == 14
    assert embedder.credits == pytest.approx(0.00004)


def test_remote_embedder_raises_on_http_error() -> None:
    client = httpx.Client(base_url="https://up/v1", transport=_transport([], status=503))
    embedder = RemoteEmbedder(client=client, model="m", api_key="k")
    with pytest.raises(httpx.HTTPStatusError):
        embedder("x")


def test_remote_target_skips_e5_prefix_and_has_stable_key() -> None:
    texts: list[str] = []

    def factory(device: str, backend: str) -> Callable[[str], object]:
        return texts.append

    ticks = iter(float(i) * 0.001 for i in range(1000))
    report = benchmark_stages(
        warmup=0,
        repeats=2,
        targets=[("remote", REMOTE_BACKEND)],
        embed_factory=factory,
        prompts=["Kargom nerede?"],
        clock=lambda: next(ticks),
    )
    assert stage_key("remote", REMOTE_BACKEND) == "embed_remote_evren_api"
    assert report["stages"]["pipeline_embed_remote_evren_api"]["n"] == 2
    assert texts and not any(t.startswith("query: ") for t in texts)


def test_remote_embedder_retries_one_transport_error_and_counts_it() -> None:
    state = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        state["n"] += 1
        if state["n"] == 1:
            raise httpx.RemoteProtocolError("Server disconnected", request=request)
        return httpx.Response(200, json={"data": [{"embedding": [0.0]}], "usage": {}})

    client = httpx.Client(base_url="https://up/v1", transport=httpx.MockTransport(handler))
    embedder = RemoteEmbedder(client=client, model="m", api_key="k")
    embedder("x")
    assert embedder.transport_retries == 1
    assert embedder.calls == 1


def test_remote_embedder_gives_up_after_second_transport_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    client = httpx.Client(base_url="https://up/v1", transport=httpx.MockTransport(handler))
    with pytest.raises(httpx.ConnectError):
        RemoteEmbedder(client=client, model="m", api_key="k")("x")


def test_recorded_evren_measurement_matches_adr_budget() -> None:
    """The committed 0.8 summary reproduces the ADR-003 budget (P95 x 1.5, rounded up to 5)."""
    import math
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    summary = json.loads(
        (
            root / "docs/reports/olcumler/2026-12-03-0.8-evren-embedding/latency_summary.json"
        ).read_text("utf-8")
    )
    p95 = summary["stages"]["pipeline_embed_remote_evren_api"]["p95_ms"]
    assert summary["stages"]["pipeline_embed_remote_evren_api"]["n"] == 500
    assert summary["errors"] == []
    assert math.ceil(p95 * 1.5 / 5) * 5 == 730
