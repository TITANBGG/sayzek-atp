"""Deterministic mock-upstream concurrency and fault-injection tests (fake upstream only)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from sayzek.cascade import CascadeConfig
from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.telemetry import read_records


def _make_runtime(tpath: Path, *, cascade: bool = False) -> GatewayRuntimeConfig:
    return GatewayRuntimeConfig(
        telemetry_path=tpath,
        redact_payloads=True,
        api_keys=[ApiKeyPolicy(key="sk-conc", tenant="t1", rpm_limit=500, daily_budget_usd=100.0)],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-s",
                price_per_1m_in_usd=0.378,
                price_per_1m_out_usd=1.285,
            ),
            ModelInfo(
                id="mock-medium",
                tier="medium",
                revision="rev-m",
                price_per_1m_in_usd=0.567,
                price_per_1m_out_usd=1.776,
            ),
        ],
        cascade=CascadeConfig(enabled=cascade, allow_missing_logprobs=True),
    )


@pytest.mark.parametrize("concurrency", [1, 10, 50, 100])
@pytest.mark.parametrize("cascade", [False, True])
async def test_aud_conc_levels_1_10_50_100_no_errors_or_task_leaks(
    tmp_path: Path, concurrency: int, cascade: bool
) -> None:
    """Mock upstream concurrency 1..100 yields 0% errors, 0 partial records, and 0 task leaks."""

    async def ok_handler(request: httpx.Request) -> httpx.Response:
        _ = request.content
        return httpx.Response(
            200,
            json={
                "id": "cmpl-conc",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "yanıt"},
                        "logprobs": {"content": [{"token": "a", "logprob": -0.05}]},
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 4},
            },
        )

    tpath = tmp_path / f"telemetry-{concurrency}-{cascade}.jsonl"
    app = create_app(
        config=_make_runtime(tpath, cascade=cascade),
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(ok_handler)
        ),
    )

    baseline_tasks = {t for t in asyncio.all_tasks() if not t.done()}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resps = await asyncio.gather(
            *(
                client.post(
                    "/v1/chat/completions",
                    headers={"Authorization": "Bearer sk-conc"},
                    json={"model": "mock-small", "messages": [{"role": "user", "content": "test"}]},
                )
                for _ in range(concurrency)
            )
        )
    await asyncio.sleep(0)
    remaining_tasks = {t for t in asyncio.all_tasks() if not t.done()} - baseline_tasks

    assert all(r.status_code == 200 for r in resps)
    assert len(remaining_tasks) == 0
    records = read_records(tpath)
    assert len(records) == concurrency
    assert all(r.error is None for r in records)


async def test_aud_conc_fault_unresponsive_timeout_504(tmp_path: Path) -> None:
    """Upstream read timeout yields OpenAI 504 `upstream_timeout` and logs 1 telemetry row."""

    async def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("simulated upstream hang")

    tpath = tmp_path / "telemetry.jsonl"
    app = create_app(
        config=_make_runtime(tpath),
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(timeout_handler)
        ),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-conc"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": "q"}]},
        )
    assert resp.status_code == 504
    assert resp.json()["error"]["code"] == "upstream_timeout"
    records = read_records(tpath)
    assert len(records) == 1
    assert records[0].error == "upstream_timeout"


@pytest.mark.parametrize("status_code", [429, 503])
@pytest.mark.parametrize("stream", [False, True])
async def test_aud_conc_fault_429_and_503_propagation(
    tmp_path: Path, status_code: int, stream: bool
) -> None:
    """Upstream 429/503 status and Retry-After propagate identically on stream & non-stream."""

    async def throttle_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            headers={"Retry-After": "12"},
            json={"error": {"message": "capacity"}},
        )

    tpath = tmp_path / f"telemetry-{status_code}-{stream}.jsonl"
    app = create_app(
        config=_make_runtime(tpath),
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(throttle_handler)
        ),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-conc"},
            json={
                "model": "mock-small",
                "messages": [{"role": "user", "content": "q"}],
                "stream": stream,
            },
        )
    assert resp.status_code == status_code
    assert resp.headers.get("retry-after") == "12"
    records = read_records(tpath)
    assert len(records) == 1


class _InfiniteSlowStream(httpx.AsyncByteStream):
    def __init__(self, first_chunk_sent: asyncio.Event, upstream_cancelled: asyncio.Event) -> None:
        self._first_chunk_sent = first_chunk_sent
        self._upstream_cancelled = upstream_cancelled

    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            chunk = (
                b'data: {"id":"c1","object":"chat.completion.chunk",'
                b'"choices":[{"index":0,"delta":{"content":"mer"},"finish_reason":null}]}\n\n'
            )
            yield chunk
            self._first_chunk_sent.set()
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self._upstream_cancelled.set()
            raise


async def test_aud_conc_fault_stream_disconnect_no_partial_spend(tmp_path: Path) -> None:
    """Client disconnect mid-SSE stream cancels upstream, logs error, and avoids spend."""
    first_chunk_sent = asyncio.Event()
    upstream_cancelled = asyncio.Event()

    async def stream_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_InfiniteSlowStream(first_chunk_sent, upstream_cancelled),
        )

    tpath = tmp_path / "telemetry.jsonl"
    app = create_app(
        config=_make_runtime(tpath),
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(stream_handler)
        ),
    )

    body = json.dumps(
        {
            "model": "mock-small",
            "messages": [{"role": "user", "content": "uzun"}],
            "stream": True,
        }
    ).encode("utf-8")
    sent_body = False

    async def receive() -> dict[str, Any]:
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body, "more_body": False}
        await first_chunk_sent.wait()
        return {"type": "http.disconnect"}

    async def send(_msg: dict[str, Any]) -> None:
        return None

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "path": "/v1/chat/completions",
        "headers": [
            (b"authorization", b"Bearer sk-conc"),
            (b"content-type", b"application/json"),
        ],
        "query_string": b"",
    }
    await app(scope, receive, send)
    assert upstream_cancelled.is_set()
    records = read_records(tpath)
    assert len(records) == 1
    assert records[0].error == "client_disconnected"
