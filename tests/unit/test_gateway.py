"""Unit tests for the OpenAI-compatible pass-through gateway."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
from tests.fixtures.mock_provider import MockProviderState, build_mock_transport

from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.telemetry import read_records

TEST_KEY = "sk-test-valid-key"


def _make_gateway(
    tmp_path: Path,
    state: MockProviderState,
    *,
    rpm_limit: int = 60,
    daily_budget_usd: float = 10.0,
) -> tuple[httpx.AsyncClient, Path]:
    telemetry_path = tmp_path / "telemetry.jsonl"
    config = GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=True,
        api_keys=[
            ApiKeyPolicy(
                key=TEST_KEY,
                tenant="tenant-alpha",
                rpm_limit=rpm_limit,
                daily_budget_usd=daily_budget_usd,
            )
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-1",
                price_per_1m_in_usd=0.5,
                price_per_1m_out_usd=1.0,
            )
        ],
    )
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        timeout_s=5.0,
        transport=build_mock_transport(state),
    )
    app = create_app(config=config, upstream_client=upstream)
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    )
    return client, telemetry_path


async def test_healthz_and_models_endpoints(tmp_path: Path) -> None:
    """/healthz and /v1/models return expected metadata."""
    state = MockProviderState()
    client, _ = _make_gateway(tmp_path, state)
    async with client:
        health = await client.get("/healthz")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["redact_payloads"] is True

        models = await client.get("/v1/models", headers={"Authorization": f"Bearer {TEST_KEY}"})
        assert models.status_code == 200
        body = models.json()
        assert body["object"] == "list"
        assert body["data"][0]["id"] == "mock-small"


async def test_chat_completion_non_streaming_and_telemetry(tmp_path: Path) -> None:
    """Non-streaming chat completion passes through and emits one JSONL record."""
    state = MockProviderState()
    client, telemetry_path = _make_gateway(tmp_path, state)
    async with client:
        resp = await client.post(
            "/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {TEST_KEY}",
                "X-Agent-Step": "planner",
            },
            json={
                "model": "mock-small",
                "messages": [{"role": "user", "content": "Türkiye'nin başkenti neresidir?"}],
            },
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["choices"][0]["message"]["content"] == "Ankara Türkiye'nin başkentidir."

    records = read_records(telemetry_path)
    assert len(records) == 1
    rec = records[0]
    assert rec.tenant == "tenant-alpha"
    assert rec.tier == "small"
    assert rec.model_revision == "rev-1"
    assert rec.tokens_in == 15
    assert rec.tokens_out == 8
    assert rec.stage_ms.upstream is not None
    assert rec.redacted is True
    assert rec.prompt_text is None
    assert rec.prompt_sha256 is not None


async def test_chat_completion_streaming_sse(tmp_path: Path) -> None:
    """Streaming SSE passes chunks + [DONE] and logs one telemetry record."""
    state = MockProviderState()
    client, telemetry_path = _make_gateway(tmp_path, state)
    chunks: list[str] = []
    async with (
        client,
        client.stream(
            "POST",
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {TEST_KEY}"},
            json={
                "model": "mock-small",
                "stream": True,
                "messages": [{"role": "user", "content": "Selam"}],
            },
        ) as resp,
    ):
        assert resp.status_code == 200
        async for line in resp.aiter_lines():
            if line:
                chunks.append(line)

    assert any("Merhaba " in c for c in chunks)
    assert chunks[-1] == "data: [DONE]"
    records = read_records(telemetry_path)
    assert len(records) == 1
    assert records[0].tokens_in == 12
    assert records[0].tokens_out == 4


async def test_invalid_request_returns_400_openai_error(tmp_path: Path) -> None:
    """Missing messages or malformed JSON returns OpenAI 400 error body."""
    state = MockProviderState()
    client, _ = _make_gateway(tmp_path, state)
    async with client:
        resp = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {TEST_KEY}"},
            json={"model": "mock-small"},
        )
    assert resp.status_code == 400
    err = resp.json()["error"]
    assert err["type"] == "invalid_request_error"


async def test_upstream_errors_map_to_502_and_504(tmp_path: Path) -> None:
    """Upstream 500/malformed JSON maps to 502 and timeout maps to 504."""
    state = MockProviderState(mode="error_500")
    client, telemetry_path = _make_gateway(tmp_path, state)
    async with client:
        resp_500 = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {TEST_KEY}"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": "test"}]},
        )
        assert resp_500.status_code == 502
        assert resp_500.json()["error"]["type"] == "bad_gateway_error"

        state.mode = "malformed_json"
        resp_bad_json = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {TEST_KEY}"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": "test"}]},
        )
        assert resp_bad_json.status_code == 502

        state.mode = "timeout"
        resp_timeout = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {TEST_KEY}"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": "test"}]},
        )
        assert resp_timeout.status_code == 504
        assert resp_timeout.json()["error"]["type"] == "timeout_error"

    records = read_records(telemetry_path)
    assert len(records) == 3
    assert all(r.error is not None for r in records)


async def test_client_disconnect_cancels_upstream_stream(tmp_path: Path) -> None:
    """ASGI client http.disconnect cancels the upstream stream and logs error."""
    state = MockProviderState(mode="slow_stream")
    telemetry_path = tmp_path / "telemetry.jsonl"
    config = GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=True,
        api_keys=[ApiKeyPolicy(key=TEST_KEY, tenant="tenant-alpha")],
        models=[ModelInfo(id="mock-small", tier="small", revision="rev-1")],
    )
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        timeout_s=5.0,
        transport=build_mock_transport(state),
    )
    app = create_app(config=config, upstream_client=upstream)

    body_bytes = json.dumps(
        {
            "model": "mock-small",
            "stream": True,
            "messages": [{"role": "user", "content": "Uzun yanıt ver"}],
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
            (b"authorization", f"Bearer {TEST_KEY}".encode("ascii")),
            (b"content-type", b"application/json"),
        ],
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    }

    request_sent = False
    disconnect_event = asyncio.Event()
    received_chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        await disconnect_event.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.body":
            chunk = message.get("body", b"")
            if chunk:
                received_chunks.append(chunk)
                if not disconnect_event.is_set():
                    disconnect_event.set()

    try:
        await asyncio.wait_for(app(scope, receive, send), timeout=3.0)
        await asyncio.wait_for(state.stream_cancelled.wait(), timeout=2.0)
    finally:
        await upstream.aclose()

    assert any(b"Ba" in c for c in received_chunks)
    assert state.stream_cancelled.is_set()
    records = read_records(telemetry_path)
    assert len(records) == 1
    assert records[0].error == "client_disconnected"


async def test_concurrent_identical_requests(tmp_path: Path) -> None:
    """Concurrent identical requests both succeed and write separate JSONL lines."""
    state = MockProviderState()
    client, telemetry_path = _make_gateway(tmp_path, state)
    payload = {
        "model": "mock-small",
        "messages": [{"role": "user", "content": "Aynı anda iki istek"}],
    }
    headers = {"Authorization": f"Bearer {TEST_KEY}"}

    async with client:
        r1, r2 = await asyncio.gather(
            client.post("/v1/chat/completions", headers=headers, json=payload),
            client.post("/v1/chat/completions", headers=headers, json=payload),
        )
    assert r1.status_code == 200
    assert r2.status_code == 200
    records = read_records(telemetry_path)
    assert len(records) == 2
    assert records[0].request_id != records[1].request_id
