"""PR-B regression tests: S4 pass-through budget reservation, telemetry fail-open,
token-limit validation, cascade usage labelling, header/tool-argument hygiene and the
request body size limit (AUD-SEC-02, AUD-ENG-02, AUD-SEC-01, AUD-ENG-03, AUD-SEC-03).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sayzek.cascade import CascadeConfig
from sayzek.cascade.tools import validate_tool_calls_against_schema
from sayzek.gateway import (
    ApiKeyPolicy,
    AuthAndQuotaGuard,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.telemetry import read_records

KEY = "sk-pr-b"
PRICE = 1000.0  # USD per 1M tokens -> 0.001 USD per token keeps arithmetic exact.


def _model(**overrides: Any) -> ModelInfo:
    fields: dict[str, Any] = {
        "id": "mock-small",
        "tier": "small",
        "revision": "rev-s",
        "price_per_1m_in_usd": PRICE,
        "price_per_1m_out_usd": PRICE,
    }
    fields.update(overrides)
    return ModelInfo(**fields)


def _config(
    tmp_path: Path,
    *,
    budget: float = 10.0,
    rpm: int = 1000,
    cascade: CascadeConfig | None = None,
    telemetry_path: Path | None = None,
    max_request_bytes: int | None = None,
    models: list[ModelInfo] | None = None,
) -> GatewayRuntimeConfig:
    extra: dict[str, Any] = {}
    if cascade is not None:
        extra["cascade"] = cascade
    if max_request_bytes is not None:
        extra["max_request_bytes"] = max_request_bytes
    return GatewayRuntimeConfig(
        telemetry_path=telemetry_path or tmp_path / "telemetry.jsonl",
        api_keys=[ApiKeyPolicy(key=KEY, tenant="t-b", rpm_limit=rpm, daily_budget_usd=budget)],
        models=models or [_model()],
        **extra,
    )


def _guard(app: FastAPI) -> AuthAndQuotaGuard:
    guard = app.state.guard
    assert isinstance(guard, AuthAndQuotaGuard)
    return guard


def _completion(prompt_tokens: int | None, completion_tokens: int | None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "cmpl-b",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "ok"},
                "finish_reason": "stop",
            }
        ],
    }
    if prompt_tokens is not None and completion_tokens is not None:
        body["usage"] = {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
    return body


class _SseStream(httpx.AsyncByteStream):
    def __init__(self, completion_tokens: int, *, with_usage: bool = True) -> None:
        self._completion_tokens = completion_tokens
        self._with_usage = with_usage

    async def __aiter__(self) -> AsyncIterator[bytes]:
        await asyncio.sleep(0.02)
        yield b'data: {"choices":[{"index":0,"delta":{"content":"ok"}}]}\n\n'
        if self._with_usage:
            usage = {"prompt_tokens": 10, "completion_tokens": self._completion_tokens}
            yield f'data: {{"choices":[],"usage":{json.dumps(usage)}}}\n\n'.encode()
        yield b"data: [DONE]\n\n"


def _honest_handler(*, with_usage: bool = True) -> Any:
    """Upstream that never returns more completion tokens than `max_tokens` allows."""

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        completion = int(body.get("max_tokens") or 50)
        if body.get("stream"):
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_SseStream(completion, with_usage=with_usage),
            )
        await asyncio.sleep(0.02)
        if with_usage:
            return httpx.Response(200, json=_completion(10, completion))
        return httpx.Response(200, json=_completion(None, None))

    return handler


def _app(cfg: GatewayRuntimeConfig, handler: Any) -> FastAPI:
    return create_app(
        config=cfg,
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(handler)
        ),
    )


# --------------------------------------------------------------------------- AUD-SEC-02


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("n_requests", [5, 20, 50])
async def test_passthrough_concurrent_spend_never_exceeds_budget(
    tmp_path: Path, n_requests: int, stream: bool
) -> None:
    """N concurrent pass-through requests sharing budget B never spend more than B."""
    budget = 2.0
    app = _app(_config(tmp_path, budget=budget), _honest_handler())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        responses = await asyncio.gather(
            *(
                client.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {KEY}"},
                    json={
                        "model": "mock-small",
                        "stream": stream,
                        "max_tokens": 500,
                        "messages": [{"role": "user", "content": "q"}],
                    },
                )
                for _ in range(n_requests)
            )
        )
    statuses = sorted({r.status_code for r in responses})
    assert set(statuses) <= {200, 429}
    assert any(r.status_code == 429 for r in responses)
    records = read_records(tmp_path / "telemetry.jsonl")
    spent = sum(r.cost.usd for r in records)
    assert spent <= budget + 1e-9
    assert spent > 0.0
    guard = _guard(app)
    assert guard._total_reserved(KEY) == pytest.approx(0.0)


async def test_passthrough_upstream_error_releases_reservation_without_spend(
    tmp_path: Path,
) -> None:
    async def failing(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"message": "busy"}})

    app = _app(_config(tmp_path, budget=1.0), failing)
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {KEY}"},
            json={
                "model": "mock-small",
                "max_tokens": 100,
                "messages": [{"role": "user", "content": "q"}],
            },
        )
    assert resp.status_code >= 500
    guard = _guard(app)
    assert guard._total_reserved(KEY) == pytest.approx(0.0)
    assert guard._current_spend(KEY) == pytest.approx(0.0)


@pytest.mark.parametrize("stream", [False, True])
def test_completed_without_usage_charges_reservation_and_labels_telemetry(
    tmp_path: Path, stream: bool
) -> None:
    """Unknown cost of a completed answer is charged conservatively (reservation)."""
    app = _app(_config(tmp_path, budget=10.0), _honest_handler(with_usage=False))
    payload = {
        "model": "mock-small",
        "stream": stream,
        "max_tokens": 100,
        "messages": [{"role": "user", "content": "q"}],
    }
    with TestClient(app) as client:
        resp = client.post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {KEY}"}, json=payload
        )
        _ = resp.content
    assert resp.status_code == 200
    guard = _guard(app)
    assert guard._total_reserved(KEY) == pytest.approx(0.0)
    # Reservation = estimated input + max_tokens (100) at 0.001 USD/token.
    assert guard._current_spend(KEY) > 100 * 0.001
    record = read_records(tmp_path / "telemetry.jsonl")[-1]
    assert record.error == "upstream_usage_missing"
    assert record.cost.usd == pytest.approx(0.0)  # telemetry keeps the measured value


async def test_stream_mid_disconnect_releases_reservation(tmp_path: Path) -> None:
    release = asyncio.Event()

    class Gated(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b'data: {"choices":[{"index":0,"delta":{"content":"a"}}]}\n\n'
            await release.wait()
            yield b"data: [DONE]\n\n"

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Gated())

    app = _app(_config(tmp_path, budget=1.0), handler)
    body = json.dumps(
        {
            "model": "mock-small",
            "stream": True,
            "max_tokens": 100,
            "messages": [{"role": "user", "content": "q"}],
        }
    ).encode()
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
            (b"authorization", f"Bearer {KEY}".encode()),
            (b"content-type", b"application/json"),
        ],
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 8000),
    }
    sent = False
    got_chunk = asyncio.Event()

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await got_chunk.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.body" and message.get("body"):
            got_chunk.set()

    async with app.router.lifespan_context(app):
        try:
            await asyncio.wait_for(app(scope, receive, send), timeout=2.0)
        finally:
            release.set()
    guard = _guard(app)
    assert guard._total_reserved(KEY) == pytest.approx(0.0)
    assert guard._current_spend(KEY) == pytest.approx(0.0)


def test_reservation_without_max_tokens_uses_tier_output_cap(tmp_path: Path) -> None:
    """Missing max_tokens reserves the tier cap: B below that cap rejects with 429."""
    model = _model(max_output_tokens=4096)
    app = _app(_config(tmp_path, budget=1.0, models=[model]), _honest_handler())
    with TestClient(app) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {KEY}"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": "q"}]},
        )
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "daily_budget_exceeded"


# --------------------------------------------------------------------------- AUD-ENG-02


@pytest.mark.parametrize("mode", ["passthrough", "stream", "cascade"])
def test_telemetry_write_failure_keeps_successful_response(tmp_path: Path, mode: str) -> None:
    bad_path = tmp_path / "telemetry_is_a_directory"
    bad_path.mkdir()
    cascade = (
        CascadeConfig(enabled=True, allow_missing_logprobs=True) if mode == "cascade" else None
    )
    app = _app(_config(tmp_path, telemetry_path=bad_path, cascade=cascade), _honest_handler())
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {KEY}"},
            json={
                "model": "mock-small",
                "stream": mode == "stream",
                "max_tokens": 5,
                "messages": [{"role": "user", "content": "q"}],
            },
        )
        content = resp.content
    assert resp.status_code == 200
    if mode == "stream":
        assert b"[DONE]" in content


# --------------------------------------------------------------------------- AUD-SEC-01


@pytest.mark.parametrize("cascade_on", [False, True])
@pytest.mark.parametrize("field", ["max_tokens", "max_completion_tokens"])
@pytest.mark.parametrize("value", ["abc", -5, 0, True, 1.5, [1]])
def test_invalid_token_limits_return_400(
    tmp_path: Path, cascade_on: bool, field: str, value: Any
) -> None:
    cascade = CascadeConfig(enabled=True, allow_missing_logprobs=True) if cascade_on else None
    app = _app(_config(tmp_path, cascade=cascade), _honest_handler())
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {KEY}"},
            json={
                "model": "mock-small",
                field: value,
                "messages": [{"role": "user", "content": "q"}],
            },
        )
    assert resp.status_code == 400
    error = resp.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert error["param"] == field


@pytest.mark.parametrize("value", [1, 64, None])
def test_valid_token_limits_pass(tmp_path: Path, value: int | None) -> None:
    app = _app(_config(tmp_path), _honest_handler())
    with TestClient(app) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {KEY}"},
            json={
                "model": "mock-small",
                "max_tokens": value,
                "messages": [{"role": "user", "content": "q"}],
            },
        )
    assert resp.status_code == 200


# --------------------------------------------------------------------------- AUD-ENG-03


def test_cascade_without_usage_labels_error_and_charges_reservation(tmp_path: Path) -> None:
    cascade = CascadeConfig(enabled=True, allow_missing_logprobs=True)
    app = _app(_config(tmp_path, cascade=cascade), _honest_handler(with_usage=False))
    with TestClient(app) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {KEY}"},
            json={
                "model": "mock-small",
                "max_tokens": 100,
                "messages": [{"role": "user", "content": "q"}],
            },
        )
    assert resp.status_code == 200
    record = read_records(tmp_path / "telemetry.jsonl")[-1]
    assert record.error == "upstream_usage_missing"
    guard = _guard(app)
    assert guard._total_reserved(KEY) == pytest.approx(0.0)
    assert guard._current_spend(KEY) > 100 * 0.001


# --------------------------------------------------------------------------- AUD-SEC-03


@pytest.mark.parametrize(
    "header_value",
    ["plan\u0007x", "x" * 65, "plan step", "../etc", "plan;rm"],
)
def test_invalid_agent_step_header_is_ignored_and_not_logged(
    tmp_path: Path, header_value: str, caplog: pytest.LogCaptureFixture
) -> None:
    app = _app(_config(tmp_path), _honest_handler())
    caplog.set_level(logging.DEBUG)
    with TestClient(app) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {KEY}", "X-Agent-Step": header_value},
            json={
                "model": "mock-small",
                "max_tokens": 5,
                "messages": [{"role": "user", "content": "q"}],
            },
        )
    assert resp.status_code == 200
    record = read_records(tmp_path / "telemetry.jsonl")[-1]
    assert record.route_decision == "passthrough"
    assert header_value not in caplog.text


def test_valid_agent_step_header_is_kept(tmp_path: Path) -> None:
    app = _app(_config(tmp_path), _honest_handler())
    with TestClient(app) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {KEY}", "X-Agent-Step": "plan"},
            json={
                "model": "mock-small",
                "max_tokens": 5,
                "messages": [{"role": "user", "content": "q"}],
            },
        )
    assert resp.status_code == 200
    assert read_records(tmp_path / "telemetry.jsonl")[-1].route_decision == "passthrough:plan"


_PING_TOOL: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "ping",
            "parameters": {
                "type": "object",
                "properties": {"count": {"type": "integer", "enum": [1, 2]}},
                "required": ["count"],
            },
        },
    }
]


def _tool_response(arguments: Any) -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "tool_calls": [
                        {"type": "function", "function": {"name": "ping", "arguments": arguments}}
                    ],
                }
            }
        ]
    }


def test_tool_arguments_must_be_json_string() -> None:
    assert (
        validate_tool_calls_against_schema(_tool_response({"count": 1}), _PING_TOOL).valid is False
    )
    assert validate_tool_calls_against_schema(_tool_response('{"count": 1}'), _PING_TOOL).valid


def test_invalid_tool_calls_error_body_does_not_echo_model_values(tmp_path: Path) -> None:
    # An integer outside the enum reaches the `value {value!r} not in enum` reason text.
    secret_like = 987654321

    async def handler(_request: httpx.Request) -> httpx.Response:
        body = _tool_response(json.dumps({"count": secret_like}))
        body["usage"] = {"prompt_tokens": 3, "completion_tokens": 3}
        return httpx.Response(200, json=body)

    cascade = CascadeConfig(enabled=True, allow_missing_logprobs=True)
    app = _app(_config(tmp_path, cascade=cascade), handler)
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {KEY}"},
            json={
                "model": "mock-small",
                "max_tokens": 5,
                "tools": _PING_TOOL,
                "messages": [{"role": "user", "content": "q"}],
            },
        )
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "invalid_tool_calls"
    assert str(secret_like) not in resp.text


def _body_of_size(size: int) -> bytes:
    base = {"model": "mock-small", "max_tokens": 5, "messages": [{"role": "user", "content": ""}]}
    empty = len(json.dumps(base).encode())
    base["messages"][0]["content"] = "a" * (size - empty)
    raw = json.dumps(base).encode()
    assert len(raw) == size
    return raw


def test_request_body_at_limit_is_accepted_and_above_limit_is_413(tmp_path: Path) -> None:
    limit = 2000
    app = _app(_config(tmp_path, max_request_bytes=limit), _honest_handler())
    headers = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
    with TestClient(app) as client:
        ok = client.post("/v1/chat/completions", headers=headers, content=_body_of_size(limit))
        too_big = client.post(
            "/v1/chat/completions", headers=headers, content=_body_of_size(limit + 1)
        )
    assert ok.status_code == 200
    assert too_big.status_code == 413
    assert too_big.json()["error"]["code"] == "request_too_large"


async def test_chunked_body_without_content_length_is_limited(tmp_path: Path) -> None:
    limit = 2000
    app = _app(_config(tmp_path, max_request_bytes=limit), _honest_handler())
    body = _body_of_size(limit + 500)
    parts = [body[i : i + 400] for i in range(0, len(body), 400)]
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
            (b"authorization", f"Bearer {KEY}".encode()),
            (b"content-type", b"application/json"),
            (b"transfer-encoding", b"chunked"),
        ],
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 8000),
    }
    queue = list(parts)
    status: list[int] = []

    async def receive() -> dict[str, Any]:
        if queue:
            part = queue.pop(0)
            return {"type": "http.request", "body": part, "more_body": bool(queue)}
        await asyncio.sleep(10)
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            status.append(int(message["status"]))

    async with app.router.lifespan_context(app):
        await asyncio.wait_for(app(scope, receive, send), timeout=2.0)
    assert status == [413]
