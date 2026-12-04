"""Phase 1 Task 1.0 Stage 6 (gateway load/performance audit) offline tests (Y1-Y6).

All tests are event-driven and use `httpx.MockTransport`; none asserts wall-clock thresholds.
"""

import asyncio
import json
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.telemetry import JsonlTelemetryWriter, read_records
from sayzek.telemetry.schema import CostRecord, StageTimings, TelemetryRecord

VALID_KEY = "sk-y-performance"
AUTH = {"Authorization": f"Bearer {VALID_KEY}"}


def _make_config(
    telemetry_path: Path,
    *,
    rpm_limit: int = 1000,
    daily_budget_usd: float = 10.0,
) -> GatewayRuntimeConfig:
    return GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=True,
        api_keys=[
            ApiKeyPolicy(
                key=VALID_KEY,
                tenant="perf-tenant",
                rpm_limit=rpm_limit,
                daily_budget_usd=daily_budget_usd,
            )
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-y",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            )
        ],
    )


class _ChunkStream(httpx.AsyncByteStream):
    """Async byte stream yielding pre-split raw chunks exactly as given."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk

    async def aclose(self) -> None:
        return None


def _split_usage_sse_chunks() -> list[bytes]:
    """Build a valid SSE stream whose final `usage` event is split across two TCP chunks."""
    content_event = {
        "id": "c-y3",
        "object": "chat.completion.chunk",
        "choices": [{"index": 0, "delta": {"content": "Merhaba"}, "finish_reason": None}],
    }
    usage_event = {
        "id": "c-y3",
        "object": "chat.completion.chunk",
        "choices": [],
        "usage": {"prompt_tokens": 40, "completion_tokens": 20, "total_tokens": 60},
    }
    usage_line = f"data: {json.dumps(usage_event)}\n\n".encode()
    cut = usage_line.index(b'"usage"') + 4
    return [
        f"data: {json.dumps(content_event)}\n\n".encode(),
        usage_line[:cut],
        usage_line[cut:],
        b"data: [DONE]\n\n",
    ]


async def test_y3_split_sse_usage_event_is_counted_for_cost_and_budget(tmp_path: Path) -> None:
    """Y3: A `usage` event split across upstream chunks must still be billed and logged."""

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_ChunkStream(_split_usage_sse_chunks()),
        )

    telemetry_path = tmp_path / "y3-telemetry.jsonl"
    # 60 tokens * 1000 USD / 1M = 0.06 USD > 0.055 budget: the next request must be refused.
    config = _make_config(telemetry_path, daily_budget_usd=0.055)
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=httpx.MockTransport(handler)
    )
    app = create_app(config=config, upstream_client=upstream)
    body = {
        "model": "mock-small",
        "stream": True,
        # max_tokens=10 -> S4 reservation 40 est. input + 10 output tokens = $0.05 < $0.055
        # (Faz 1.6 estimate: ceil(chars/2) + 16); the mock still reports 20 output tokens.
        "max_tokens": 10,
        "messages": [{"role": "user", "content": "bolunmus usage"}],
    }

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway") as client:
        first = await client.post("/v1/chat/completions", json=body, headers=AUTH)
        assert first.status_code == 200
        assert "data: [DONE]" in first.text
        second = await client.post("/v1/chat/completions", json=body, headers=AUTH)

    records = read_records(telemetry_path)
    assert records[0].tokens_in == 40
    assert records[0].tokens_out == 20
    assert records[0].cost.usd > 0.0
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "daily_budget_exceeded"
    await upstream.aclose()


def _nonstream_ok() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "c-y2",
            "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        },
    )


async def test_y2_concurrent_requests_reach_upstream_in_parallel(tmp_path: Path) -> None:
    """Y2: N concurrent requests (stream + non-stream) are all in flight upstream at once."""
    n_requests = 16
    in_flight = 0
    peak = 0
    all_arrived = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        if in_flight == n_requests:
            all_arrived.set()
        try:
            # Released only when every request is concurrently in flight; a serialized
            # gateway would never reach n_requests and the hang guard below fails the test.
            await all_arrived.wait()
        finally:
            in_flight -= 1
        if json.loads(request.content).get("stream"):
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkStream(
                    [
                        b'data: {"choices": [], "usage": '
                        b'{"prompt_tokens": 1, "completion_tokens": 1}}\n\n',
                        b"data: [DONE]\n\n",
                    ]
                ),
            )
        return _nonstream_ok()

    telemetry_path = tmp_path / "y2-telemetry.jsonl"
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=httpx.MockTransport(handler)
    )
    app = create_app(config=_make_config(telemetry_path), upstream_client=upstream)
    bodies = [
        {
            "model": "mock-small",
            "stream": i % 2 == 0,
            "messages": [{"role": "user", "content": f"istek {i}"}],
        }
        for i in range(n_requests)
    ]

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway") as client:
        responses = await asyncio.wait_for(
            asyncio.gather(
                *(client.post("/v1/chat/completions", json=b, headers=AUTH) for b in bodies)
            ),
            timeout=10.0,
        )

    assert peak == n_requests
    assert all(r.status_code == 200 for r in responses)
    records = read_records(telemetry_path)
    assert len(records) == n_requests
    assert len({r.request_id for r in records}) == n_requests
    assert all(r.error is None for r in records)
    await upstream.aclose()


async def test_y4_sync_and_async_telemetry_writes_are_mutually_exclusive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Y4: `write_sync` (stream/disconnect path) must not append while `write()` appends."""
    telemetry_path = tmp_path / "y4-telemetry.jsonl"
    writer = JsonlTelemetryWriter(telemetry_path)
    state_lock = threading.Lock()
    inside = 0
    peak = 0
    thread_entered = threading.Event()
    second_entered = threading.Event()
    real_open = Path.open

    def tracking_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        nonlocal inside, peak
        if self != telemetry_path:
            return real_open(self, *args, **kwargs)
        with state_lock:
            inside += 1
            peak = max(peak, inside)
            if inside > 1:
                second_entered.set()
        handle = real_open(self, *args, **kwargs)
        if threading.current_thread() is not threading.main_thread():
            thread_entered.set()
            # Hold the append open until the loop-side writer enters or a short grace passes.
            second_entered.wait(timeout=1.0)
        original_close = handle.close

        def tracking_close() -> None:
            nonlocal inside
            with state_lock:
                inside -= 1
            original_close()

        handle.close = tracking_close
        return handle

    monkeypatch.setattr(Path, "open", tracking_open)

    def record(request_id: str) -> TelemetryRecord:
        return TelemetryRecord(
            request_id=request_id,
            tenant="perf-tenant",
            user_hash="u" * 64,
            route_decision="passthrough",
            stage_ms=StageTimings(total=1.0),
            cost=CostRecord(usd=0.0),
            prompt_sha256="p" * 64,
        )

    async_write = asyncio.create_task(writer.write(record("req-async")))
    while not thread_entered.is_set():
        await asyncio.sleep(0)
    writer.write_sync(record("req-sync"))
    await async_write

    monkeypatch.undo()
    assert peak == 1
    assert {r.request_id for r in read_records(telemetry_path)} == {"req-async", "req-sync"}
