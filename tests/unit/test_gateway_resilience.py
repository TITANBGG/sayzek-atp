"""Phase 1 Task 1.0 Stage 5 (Gateway Resilience Audit) offline ASGI tests (G1-G5)."""

import asyncio
import json
import socket
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from starlette.requests import Request

from sayzek.gateway import (
    ApiKeyPolicy,
    AuthAndQuotaGuard,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.gateway.app import _handle_streaming_completion
from sayzek.telemetry import JsonlTelemetryWriter, StageTimer, read_records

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
    # S4 reservation: 43 est. input + 10 output tokens = $0.053 <= $0.06 (AUD-SEC-02)
    # (Faz 1.6 estimate: ceil(chars/2) + 16).
    config = _make_config(telemetry_path, daily_budget_usd=0.06)
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=httpx.MockTransport(slow_handler),
    )
    app = create_app(config=config, upstream_client=upstream)

    body_bytes = json.dumps(
        {
            "model": "mock-small",
            "max_tokens": 10,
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
    # S4 reservation: 39 est. input + 10 output tokens = $0.049 <= $0.06 (Faz 1.6 estimate:
    # ceil(chars/2) + 16). Charging the first failed stream its reservation would make the
    # second request a 429 (AUD-SEC-02).
    config = _make_config(telemetry_path, daily_budget_usd=0.06)
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(config=config, upstream_client=upstream)
    headers = {"Authorization": f"Bearer {VALID_KEY}"}
    payload = {
        "model": "mock-small",
        "stream": True,
        "max_tokens": 10,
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


async def test_g1_g2_sse_disconnect_cancels_upstream_and_marks_telemetry_cancelled(
    tmp_path: Path,
) -> None:
    """G1/G2: Mid-SSE ASGI disconnect cancels upstream, marks cancelled, and avoids spend."""
    upstream_cancelled = asyncio.Event()
    release_chunk2 = asyncio.Event()

    class EventStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            try:
                yield b'data: {"choices":[{"delta":{"content":"Baslangic"}}]}\n\n'
                await release_chunk2.wait()
                yield (
                    b'data: {"choices":[],"usage":{"prompt_tokens":15,"completion_tokens":8}}\n\n'
                )
                yield b"data: [DONE]\n\n"
            except asyncio.CancelledError:
                upstream_cancelled.set()
                raise

        async def aclose(self) -> None:
            upstream_cancelled.set()

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if body.get("stream"):
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=EventStream(),
            )
        return httpx.Response(
            200,
            json={
                "id": "c-g1-ok",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            },
        )

    telemetry_path = tmp_path / "g1-g2-telemetry.jsonl"
    # S4 reservations: stream 40 + 10 tokens = $0.050, follow-up 35 + 10 tokens = $0.045
    # (Faz 1.6 estimate: ceil(chars/2) + 16). Each fits $0.06 alone, but not together:
    # charging the cancelled stream would 429.
    config = _make_config(telemetry_path, daily_budget_usd=0.06)
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(config=config, upstream_client=upstream)

    body_bytes = json.dumps(
        {
            "model": "mock-small",
            "stream": True,
            "max_tokens": 10,
            "messages": [{"role": "user", "content": "uzun sse yaniti"}],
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
    disconnect_event = asyncio.Event()
    received_chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        nonlocal sent_request
        if not sent_request:
            sent_request = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        await disconnect_event.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.body":
            chunk = message.get("body", b"")
            if chunk:
                received_chunks.append(chunk)
                disconnect_event.set()

    try:
        try:
            await asyncio.wait_for(app(scope, receive, send), timeout=2.0)
        finally:
            release_chunk2.set()
        assert any(b"Baslangic" in c for c in received_chunks)
        assert upstream_cancelled.is_set()

        # Verify budget was not consumed by the cancelled stream
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            follow_up = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {VALID_KEY}"},
                json={
                    "model": "mock-small",
                    "max_tokens": 10,
                    "messages": [{"role": "user", "content": "sonra"}],
                },
            )
        assert follow_up.status_code == 200
    finally:
        await upstream.aclose()

    records = read_records(telemetry_path)
    assert len(records) == 2
    assert records[0].error == "client_disconnected"
    assert records[0].cost.usd == pytest.approx(0.0)
    assert records[1].error is None


async def test_g3_sse_is_disconnected_cancelled_error_and_generator_exit_paths(
    tmp_path: Path,
) -> None:
    """G3: Exercises is_disconnected(), CancelledError, and GeneratorExit paths in event_stream."""
    telemetry_path = tmp_path / "g3-telemetry.jsonl"
    policy = ApiKeyPolicy(key=VALID_KEY, tenant="g3-tenant", rpm_limit=60, daily_budget_usd=10.0)
    guard = AuthAndQuotaGuard([policy])
    writer = JsonlTelemetryWriter(telemetry_path)
    model_info = ModelInfo(id="mock-small", tier="small", revision="rev-g3")

    # Path A: request.is_disconnected() returns True on chunk 2
    closed_a = asyncio.Event()

    class TwoChunkStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b'data: {"choices":[{"delta":{"content":"bir"}}]}\n\n'
            yield b'data: {"choices":[{"delta":{"content":"iki"}}]}\n\n'
            yield b"data: [DONE]\n\n"

        async def aclose(self) -> None:
            closed_a.set()

    upstream_a = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200, headers={"content-type": "text/event-stream"}, stream=TwoChunkStream()
            )
        ),
    )

    class DisconnectAfterFirstChunkRequest:
        def __init__(self) -> None:
            self.calls = 0

        async def is_disconnected(self) -> bool:
            self.calls += 1
            return self.calls >= 2

    req_stub: Request = DisconnectAfterFirstChunkRequest()  # type: ignore[assignment]
    resp_a = await _handle_streaming_completion(
        request=req_stub,
        reservation_id=guard.reserve_budget(policy, 0.01),
        reserve_usd=0.01,
        request_id="req-g3-a",
        req_start=0.0,
        policy=policy,
        payload={"model": "mock-small", "stream": True, "messages": []},
        model_info=model_info,
        prompt_sha="a" * 64,
        prompt_text=None,
        route_hint="passthrough",
        timer=StageTimer(),
        upstream=upstream_a,
        guard=guard,
        writer=writer,
        redact_payloads=True,
    )
    with pytest.raises(asyncio.CancelledError):
        async for _chunk in resp_a.body_iterator:
            pass
    assert closed_a.is_set()
    await upstream_a.aclose()

    # Path B & C: CancelledError during wait and GeneratorExit/aclose after 1st chunk
    async def run_gated_path(req_id: str, *, use_cancel: bool) -> None:
        chunk1_seen = asyncio.Event()
        gate = asyncio.Event()
        closed_bc = asyncio.Event()

        class GatedStream(httpx.AsyncByteStream):
            async def __aiter__(self) -> AsyncIterator[bytes]:
                try:
                    yield b'data: {"choices":[{"delta":{"content":"ilk"}}]}\n\n'
                    await gate.wait()
                    yield b"data: [DONE]\n\n"
                except asyncio.CancelledError:
                    closed_bc.set()
                    raise

            async def aclose(self) -> None:
                closed_bc.set()

        upstream_bc = UpstreamClient(
            base_url="http://mock-upstream/v1",
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    stream=GatedStream(),
                )
            ),
        )

        class NeverDisconnectedRequest:
            async def is_disconnected(self) -> bool:
                return False

        never_req: Request = NeverDisconnectedRequest()  # type: ignore[assignment]
        resp_bc = await _handle_streaming_completion(
            request=never_req,
            reservation_id=guard.reserve_budget(policy, 0.01),
            reserve_usd=0.01,
            request_id=req_id,
            req_start=0.0,
            policy=policy,
            payload={"model": "mock-small", "stream": True, "messages": []},
            model_info=model_info,
            prompt_sha="b" * 64,
            prompt_text=None,
            route_hint="passthrough",
            timer=StageTimer(),
            upstream=upstream_bc,
            guard=guard,
            writer=writer,
            redact_payloads=True,
        )
        body_iter = resp_bc.body_iterator

        if use_cancel:

            async def consume_all() -> None:
                async for _ in body_iter:
                    chunk1_seen.set()

            task = asyncio.create_task(consume_all())
            await asyncio.wait_for(chunk1_seen.wait(), timeout=2.0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            gate.set()
        else:
            first_chunk = await body_iter.__anext__()
            assert b"ilk" in first_chunk
            await body_iter.aclose()  # type: ignore[attr-defined]
            gate.set()

        await upstream_bc.aclose()

    await run_gated_path("req-g3-b-cancel", use_cancel=True)
    await run_gated_path("req-g3-c-aclose", use_cancel=False)

    records = read_records(telemetry_path)
    assert [r.request_id for r in records] == ["req-g3-a", "req-g3-b-cancel", "req-g3-c-aclose"]
    assert all(
        r.error == "client_disconnected" and r.cost.usd == pytest.approx(0.0) for r in records
    )
    # Every disconnect path releases its reservation without charging the budget.
    assert guard._total_reserved(policy.key) == pytest.approx(0.0)
    assert guard._current_spend(policy.key) == pytest.approx(0.0)


async def test_g1_g4_real_uvicorn_tcp_disconnect_cancels_upstream(tmp_path: Path) -> None:
    """G1/G4: Real localhost Uvicorn TCP disconnects cancel both SSE and non-streaming upstream."""
    sse_cancelled = asyncio.Event()
    sse_gate = asyncio.Event()
    nonstream_started = asyncio.Event()
    nonstream_cancelled = asyncio.Event()
    nonstream_gate = asyncio.Event()

    class UvicornSseStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            try:
                yield b'data: {"choices":[{"delta":{"content":"Baslangic"}}]}\n\n'
                await sse_gate.wait()
                yield b"data: [DONE]\n\n"
            except asyncio.CancelledError:
                sse_cancelled.set()
                raise

        async def aclose(self) -> None:
            sse_cancelled.set()

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if body.get("stream"):
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=UvicornSseStream(),
            )
        nonstream_started.set()
        try:
            await nonstream_gate.wait()
        except asyncio.CancelledError:
            nonstream_cancelled.set()
            raise
        return httpx.Response(
            200,
            json={
                "id": "c-uvi",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    telemetry_path = tmp_path / "uvicorn-tcp-telemetry.jsonl"
    # Both S4 reservations ($0.026 + $0.029) fit at once, so the sub-tests do not depend on
    # the order in which the first reservation is released (AUD-SEC-02).
    config = _make_config(telemetry_path, daily_budget_usd=0.06)
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(config=config, upstream_client=upstream)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    sock.setblocking(False)
    port = sock.getsockname()[1]

    uvi_config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(uvi_config)
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    server_task = asyncio.create_task(server.serve(sockets=[sock]))

    async def send_raw_post(
        body_obj: dict[str, Any],
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        body_bytes = json.dumps(body_obj).encode("utf-8")
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        req = (
            "POST /v1/chat/completions HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            f"Authorization: Bearer {VALID_KEY}\r\n"
            "Content-Type: application/json\r\n"
            f"Content-Length: {len(body_bytes)}\r\n"
            "Connection: close\r\n"
            "\r\n"
        ).encode("ascii") + body_bytes
        writer.write(req)
        await writer.drain()
        return reader, writer

    try:
        async with asyncio.timeout(5.0):
            while not server.started:
                await asyncio.sleep(0.01)

        # Sub-test 1: Real TCP disconnect mid-SSE stream cancels upstream
        reader_sse, writer_sse = await send_raw_post(
            {
                "model": "mock-small",
                "stream": True,
                "max_tokens": 10,
                "messages": [{"role": "user", "content": "uvicorn sse kopma"}],
            }
        )
        buf = b""
        async with asyncio.timeout(5.0):
            while b"Baslangic" not in buf:
                chunk = await reader_sse.read(4096)
                if not chunk:
                    break
                buf += chunk
        assert b"Baslangic" in buf
        writer_sse.close()
        await writer_sse.wait_closed()
        await asyncio.wait_for(sse_cancelled.wait(), timeout=5.0)

        # Sub-test 2: Real TCP disconnect during non-streaming request cancels upstream
        _reader_ns, writer_ns = await send_raw_post(
            {
                "model": "mock-small",
                "stream": False,
                "max_tokens": 10,
                "messages": [{"role": "user", "content": "uvicorn non-stream kopma"}],
            }
        )
        await asyncio.wait_for(nonstream_started.wait(), timeout=5.0)
        writer_ns.close()
        await writer_ns.wait_closed()
        await asyncio.wait_for(nonstream_cancelled.wait(), timeout=5.0)
    finally:
        sse_gate.set()
        nonstream_gate.set()
        server.should_exit = True
        try:
            await asyncio.wait_for(server_task, timeout=5.0)
        except TimeoutError:
            server_task.cancel()
        sock.close()
        await upstream.aclose()

    records = read_records(telemetry_path)
    assert len(records) == 2
    assert all(
        r.error == "client_disconnected" and r.cost.usd == pytest.approx(0.0) for r in records
    )
