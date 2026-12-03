"""Phase 1 Task 1.0 Stage 5 (Gateway Resilience Audit) offline ASGI tests (G1-G5)."""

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

VALID_KEY = "sk-g-resilience"


def _make_config(telemetry_path: Path, *, daily_budget_usd: float = 10.0) -> GatewayRuntimeConfig:
    return GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=True,
        api_keys=[
            ApiKeyPolicy(
                key=VALID_KEY,
                tenant="resilience-tenant",
                rpm_limit=60,
                daily_budget_usd=daily_budget_usd,
            )
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-g",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            )
        ],
    )


async def test_g4_non_streaming_client_disconnect_cancels_upstream_and_logs_telemetry(
    tmp_path: Path,
) -> None:
    """G4: Client http.disconnect during non-streaming call cancels upstream & avoids spend."""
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
        return httpx.Response(
            200,
            json={
                "id": "c-g4",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "gec"}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            },
        )

    telemetry_path = tmp_path / "g4-telemetry.jsonl"
    config = _make_config(telemetry_path, daily_budget_usd=0.02)
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=httpx.MockTransport(slow_handler),
    )
    app = create_app(config=config, upstream_client=upstream)

    body_bytes = json.dumps(
        {
            "model": "mock-small",
            "messages": [{"role": "user", "content": "uzun non-stream istek"}],
        }
    ).encode("utf-8")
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
    sent_messages: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        nonlocal sent_request
        if not sent_request:
            sent_request = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        await upstream_started.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent_messages.append(message)

    try:
        try:
            await asyncio.wait_for(app(scope, receive, send), timeout=0.5)
        finally:
            release_upstream.set()
    finally:
        await upstream.aclose()

    assert upstream_cancelled.is_set()
    records = read_records(telemetry_path)
    assert len(records) == 1
    assert records[0].error == "client_disconnected"
    assert records[0].cost.usd == pytest.approx(0.0)


async def test_g5_upstream_mid_stream_drop_and_silent_truncation_emit_error(
    tmp_path: Path,
) -> None:
    """G5: Both mid-stream transport drops and silent truncation without [DONE] emit errors."""
    mode = {"value": "drop"}

    class MidDropStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b'data: {"choices":[{"delta":{"content":"Merhaba "}}]}\n\n'
            if mode["value"] == "drop":
                raise httpx.RemoteProtocolError("upstream dropped mid-stream")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=MidDropStream(),
        )

    telemetry_path = tmp_path / "g5-telemetry.jsonl"
    config = _make_config(telemetry_path, daily_budget_usd=0.02)
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(config=config, upstream_client=upstream)
    headers = {"Authorization": f"Bearer {VALID_KEY}"}
    payload = {
        "model": "mock-small",
        "stream": True,
        "messages": [{"role": "user", "content": "kesilen akis"}],
    }

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        drop_resp = await client.post("/v1/chat/completions", headers=headers, json=payload)
        assert drop_resp.status_code == 200
        assert '"upstream_connection_error"' in drop_resp.text

        mode["value"] = "silent_truncate"
        trunc_resp = await client.post("/v1/chat/completions", headers=headers, json=payload)
        assert trunc_resp.status_code == 200
        assert '"upstream_stream_truncated"' in trunc_resp.text

    records = read_records(telemetry_path)
    assert len(records) == 2
    assert records[0].error == "upstream_connection_error"
    assert records[1].error == "upstream_stream_truncated"
    assert all(r.cost.usd == pytest.approx(0.0) for r in records)
