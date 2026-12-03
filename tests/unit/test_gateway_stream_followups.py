"""Stage 6 follow-up findings from the live EVREN smoke test (Y7, Y8), offline.

Y7: an upstream error raised before the first SSE byte must reach the client as a real HTTP
status with `Retry-After`, not as `200` plus an in-band error event.
Y8: a streamed completion must be billable: the gateway asks for `usage`, and a completion
that still arrives without it is flagged in telemetry instead of being logged as free.
"""

import asyncio
import json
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
from sayzek.telemetry import read_records

VALID_KEY = "sk-y-followups"
AUTH = {"Authorization": f"Bearer {VALID_KEY}"}


def _make_config(telemetry_path: Path, *, daily_budget_usd: float = 10.0) -> GatewayRuntimeConfig:
    return GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=True,
        api_keys=[
            ApiKeyPolicy(
                key=VALID_KEY,
                tenant="followup-tenant",
                rpm_limit=1000,
                daily_budget_usd=daily_budget_usd,
            )
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-y7",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            )
        ],
    )


def _stream_body(**extra: Any) -> dict[str, Any]:
    return {
        "model": "mock-small",
        "stream": True,
        "messages": [{"role": "user", "content": "akis"}],
        **extra,
    }


async def _post(app: Any, body: dict[str, Any]) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway") as client:
        return await client.post("/v1/chat/completions", json=body, headers=AUTH)


@pytest.mark.parametrize(
    ("upstream_status", "expected_status", "expected_code"),
    [(503, 503, "upstream_overloaded"), (429, 429, "upstream_rate_limited")],
)
async def test_y7_pre_stream_upstream_error_returns_http_status_and_retry_after(
    tmp_path: Path, upstream_status: int, expected_status: int, expected_code: str
) -> None:
    """Y7: An upstream 503/429 before any SSE byte keeps its status and Retry-After hint."""

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            upstream_status, headers={"retry-after": "7"}, json={"error": {"message": "busy"}}
        )

    telemetry_path = tmp_path / "y7-telemetry.jsonl"
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=httpx.MockTransport(handler)
    )
    app = create_app(config=_make_config(telemetry_path), upstream_client=upstream)

    response = await _post(app, _stream_body())

    assert response.status_code == expected_status
    assert response.headers.get("retry-after") == "7"
    assert response.json()["error"]["code"] == expected_code
    records = read_records(telemetry_path)
    assert len(records) == 1
    assert records[0].error == expected_code
    assert records[0].cost.usd == pytest.approx(0.0)
    await upstream.aclose()


async def test_y7_client_disconnect_while_waiting_for_first_chunk_cancels_upstream(
    tmp_path: Path,
) -> None:
    """Y7: Waiting for the first SSE chunk must still cancel upstream when the client leaves."""
    upstream_started = asyncio.Event()
    upstream_cancelled = asyncio.Event()
    release_upstream = asyncio.Event()

    async def slow_handler(_request: httpx.Request) -> httpx.Response:
        upstream_started.set()
        try:
            await release_upstream.wait()
        except asyncio.CancelledError:
            upstream_cancelled.set()
            raise
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=b"")

    telemetry_path = tmp_path / "y7-disconnect-telemetry.jsonl"
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=httpx.MockTransport(slow_handler)
    )
    app = create_app(config=_make_config(telemetry_path), upstream_client=upstream)

    body_bytes = json.dumps(_stream_body()).encode("utf-8")
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/chat/completions",
        "raw_path": b"/v1/chat/completions",
        "query_string": b"",
        "headers": [
            (b"authorization", f"Bearer {VALID_KEY}".encode("ascii")),
            (b"content-type", b"application/json"),
        ],
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    }
    sent_request = False

    async def receive() -> dict[str, Any]:
        nonlocal sent_request
        if not sent_request:
            sent_request = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        await upstream_started.wait()
        return {"type": "http.disconnect"}

    sent_messages: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent_messages.append(message)

    await asyncio.wait_for(app(scope, receive, send), timeout=5.0)

    assert upstream_cancelled.is_set()
    assert sent_messages[0]["status"] == 499
    records = read_records(telemetry_path)
    assert len(records) == 1
    assert records[0].error == "client_disconnected"
    assert records[0].cost.usd == pytest.approx(0.0)
    await upstream.aclose()


class _ChunkStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk

    async def aclose(self) -> None:
        return None


@pytest.mark.parametrize(
    "client_extra",
    [{}, {"stream_options": {"include_usage": False}}],
    ids=["omitted", "explicit-false"],
)
async def test_y8_gateway_requests_usage_on_every_stream(
    tmp_path: Path, client_extra: dict[str, Any]
) -> None:
    """Y8: Streams are forwarded with `stream_options.include_usage=true` so cost is billable."""
    seen_payloads: list[dict[str, Any]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen_payloads.append(json.loads(request.content))
        usage = {"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 2}}
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_ChunkStream([f"data: {json.dumps(usage)}\n\n".encode(), b"data: [DONE]\n\n"]),
        )

    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=httpx.MockTransport(handler)
    )
    app = create_app(config=_make_config(tmp_path / "y8.jsonl"), upstream_client=upstream)

    response = await _post(app, _stream_body(**client_extra))

    assert response.status_code == 200
    assert seen_payloads[0]["stream_options"]["include_usage"] is True
    await upstream.aclose()


async def test_y8_completed_stream_without_usage_is_flagged_not_silent(tmp_path: Path) -> None:
    """Y8: A finished stream with no `usage` event is logged as `upstream_usage_missing`."""
    content = {"choices": [{"index": 0, "delta": {"content": "x" * 50}}]}

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_ChunkStream([f"data: {json.dumps(content)}\n\n".encode(), b"data: [DONE]\n\n"]),
        )

    telemetry_path = tmp_path / "y8-stream.jsonl"
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=httpx.MockTransport(handler)
    )
    app = create_app(config=_make_config(telemetry_path), upstream_client=upstream)

    response = await _post(app, _stream_body())

    assert response.status_code == 200
    assert "data: [DONE]" in response.text
    records = read_records(telemetry_path)
    assert records[0].error == "upstream_usage_missing"
    await upstream.aclose()


async def test_y8_non_streaming_response_without_usage_is_flagged(tmp_path: Path) -> None:
    """Y8: The non-streaming path flags a missing `usage` object the same way."""

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "c-y8",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
            },
        )

    telemetry_path = tmp_path / "y8-nonstream.jsonl"
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=httpx.MockTransport(handler)
    )
    app = create_app(config=_make_config(telemetry_path), upstream_client=upstream)

    body = {"model": "mock-small", "messages": [{"role": "user", "content": "x"}]}
    response = await _post(app, body)

    assert response.status_code == 200
    records = read_records(telemetry_path)
    assert records[0].error == "upstream_usage_missing"
    await upstream.aclose()


async def test_y7_task_cancelled_while_waiting_for_first_chunk_still_logs_one_record(
    tmp_path: Path,
) -> None:
    """Y7: Cancelling the request task (e.g. server shutdown) during priming logs one record."""
    upstream_started = asyncio.Event()
    upstream_cancelled = asyncio.Event()

    async def slow_handler(_request: httpx.Request) -> httpx.Response:
        upstream_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            upstream_cancelled.set()
            raise
        raise AssertionError("unreachable")

    telemetry_path = tmp_path / "y7-cancel.jsonl"
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=httpx.MockTransport(slow_handler)
    )
    app = create_app(config=_make_config(telemetry_path), upstream_client=upstream)

    task = asyncio.create_task(_post(app, _stream_body()))
    await upstream_started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert upstream_cancelled.is_set()
    records = read_records(telemetry_path)
    assert len(records) == 1
    assert records[0].error == "client_disconnected"
    await upstream.aclose()


async def test_y7_empty_upstream_stream_is_reported_as_truncated(tmp_path: Path) -> None:
    """Y7: An upstream 200 stream with no bytes at all is still flagged as truncated."""

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=b"")

    telemetry_path = tmp_path / "y7-empty.jsonl"
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=httpx.MockTransport(handler)
    )
    app = create_app(config=_make_config(telemetry_path), upstream_client=upstream)

    response = await _post(app, _stream_body())

    assert response.status_code == 200
    assert "upstream_stream_truncated" in response.text
    records = read_records(telemetry_path)
    assert len(records) == 1
    assert records[0].error == "upstream_stream_truncated"
    await upstream.aclose()
