"""Y5: streamed pass-through timing separates upstream wait from client consumption."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
from tests.fixtures.mock_provider import MockProviderState, build_mock_transport

from sayzek.gateway import ApiKeyPolicy, GatewayRuntimeConfig, ModelInfo, UpstreamClient, create_app
from sayzek.telemetry import TELEMETRY_SCHEMA_VERSION, StageTimings, TelemetryRecord, read_records

TEST_KEY = "sk-test-valid-key"


def _app(tmp_path: Path, state: MockProviderState) -> tuple[Any, Path]:
    telemetry_path = tmp_path / "telemetry.jsonl"
    config = GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=True,
        api_keys=[ApiKeyPolicy(key=TEST_KEY, tenant="t", rpm_limit=60, daily_budget_usd=10.0)],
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
        base_url="http://mock-upstream/v1", timeout_s=5.0, transport=build_mock_transport(state)
    )
    return create_app(config=config, upstream_client=upstream), telemetry_path


async def _drive(app: Any, payload: dict[str, Any], *, body_delay_s: float = 0.0) -> bytes:
    """Run one request straight through ASGI; `send` sleeps per body chunk like a slow client.

    `httpx.ASGITransport` buffers the whole body, so it cannot model a slow reader.
    """
    raw = json.dumps(payload).encode()
    delivered = False
    never = asyncio.Event()
    received: list[bytes] = []

    async def receive() -> dict[str, Any]:
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": raw, "more_body": False}
        await never.wait()  # the client never disconnects
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            assert message["status"] == 200
        elif message["type"] == "http.response.body" and message.get("body"):
            received.append(message["body"])
            if body_delay_s:
                await asyncio.sleep(body_delay_s)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/chat/completions",
        "raw_path": b"/v1/chat/completions",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"testserver"),
            (b"authorization", f"Bearer {TEST_KEY}".encode()),
            (b"content-type", b"application/json"),
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }
    await app(scope, receive, send)
    return b"".join(received)


def _stream_payload() -> dict[str, Any]:
    return {
        "model": "mock-small",
        "stream": True,
        "messages": [{"role": "user", "content": "Selam"}],
    }


def _only_record(path: Path) -> TelemetryRecord:
    records = read_records(path)
    assert len(records) == 1
    return records[0]


async def test_slow_client_not_counted_in_upstream_wait(tmp_path: Path) -> None:
    app, telemetry = _app(tmp_path, MockProviderState())
    body = await _drive(app, _stream_payload(), body_delay_s=0.05)
    assert b"data: [DONE]" in body

    stage = _only_record(telemetry).stage_ms
    assert stage.upstream is not None and stage.upstream >= 100.0  # old field: client-inclusive
    assert stage.upstream_wait is not None and stage.upstream_wait < 40.0
    assert stage.ttft is not None and stage.ttft < 40.0


async def test_slow_upstream_counted_in_upstream_wait(tmp_path: Path) -> None:
    app, telemetry = _app(tmp_path, MockProviderState(stream_chunk_delay_s=0.03))
    await _drive(app, _stream_payload())

    stage = _only_record(telemetry).stage_ms
    # Three upstream chunks at 30 ms each.
    assert stage.upstream_wait is not None and stage.upstream_wait >= 80.0
    assert stage.ttft is not None and stage.ttft >= 25.0


async def test_ttft_skips_role_only_chunk(tmp_path: Path) -> None:
    state = MockProviderState(mode="role_first_stream", stream_chunk_delay_s=0.05)
    app, telemetry = _app(tmp_path, state)
    await _drive(app, _stream_payload())

    stage = _only_record(telemetry).stage_ms
    # Role-only chunk at ~50 ms, first content at ~100 ms.
    assert stage.ttft is not None and stage.ttft >= 90.0
    assert stage.ttft <= stage.total


async def test_non_streaming_leaves_new_fields_empty(tmp_path: Path) -> None:
    app, telemetry = _app(tmp_path, MockProviderState())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        resp = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {TEST_KEY}"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": "Selam"}]},
        )
    assert resp.status_code == 200
    rec = _only_record(telemetry)
    assert rec.stage_ms.upstream is not None
    assert rec.stage_ms.ttft is None and rec.stage_ms.upstream_wait is None
    assert rec.schema_version == TELEMETRY_SCHEMA_VERSION == "1.1"


def test_stage_timings_old_record_parses() -> None:
    old = StageTimings.model_validate({"upstream": 12.5, "total": 20.0})
    assert old.ttft is None and old.upstream_wait is None
