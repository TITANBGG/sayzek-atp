"""Offline protocol, safety and retry tests for independent judges."""

import json
import logging
from unittest.mock import AsyncMock, call

import httpx
import pytest

from sayzek.scoring.judge_backends import (
    AnthropicMessagesJudgeBackend,
    JudgeHTTPError,
    ModelRevisionDriftError,
    OpenAICompatibleJudgeBackend,
)

SECRET = "synthetic-judge-secret"
KEY = "SAYZEK_JUDGE_API_KEY"


def reply(model: str = "stable") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        },
    )


@pytest.mark.parametrize("anthropic", [False, True])
async def test_wire_protocol(monkeypatch: pytest.MonkeyPatch, anthropic: bool) -> None:
    monkeypatch.setenv(KEY, SECRET)

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        body = json.loads(request.content)
        assert body["temperature"] == 0 and body["max_tokens"] == 50 and body["model"] == "alias"
        assert body["messages"][-1] == {"role": "user", "content": "u"}
        if anthropic:
            assert request.url.path == "/v1/messages"
            assert request.headers["x-api-key"] == SECRET and request.headers["anthropic-version"]
            assert body["system"] == "s" and len(body["messages"]) == 1
            return httpx.Response(
                200,
                json={
                    "model": "stable",
                    "content": [{"type": "text", "text": "{"}, {"type": "text", "text": "}"}],
                    "usage": {"input_tokens": 10, "output_tokens": 2},
                },
            )
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == f"Bearer {SECRET}"
        assert body["messages"][0] == {"role": "system", "content": "s"}
        assert body["seed"] == 42 and body["response_format"] == {"type": "json_object"}
        return reply()

    cls = AnthropicMessagesJudgeBackend if anthropic else OpenAICompatibleJudgeBackend
    async with cls(
        base_url="https://judge.invalid/v1/",
        pinned_model_revision="stable",
        max_tokens=50,
        transport=httpx.MockTransport(respond),
        seed=42,
        json_mode=True,
    ) as backend:
        for _ in range(2):
            raw = await backend.complete("s", "u", model_id="alias")
            assert (raw.text, raw.returned_model, raw.tokens_in, raw.tokens_out) == (
                "{}",
                "stable",
                10,
                2,
            )


@pytest.mark.parametrize("status", [401, 400, 429, 503, 200, 0])
@pytest.mark.parametrize("cls", [AnthropicMessagesJudgeBackend, OpenAICompatibleJudgeBackend])
async def test_secret_and_failures(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    status: int,
    cls: type[OpenAICompatibleJudgeBackend] | type[AnthropicMessagesJudgeBackend],
) -> None:
    calls = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if not status:
            raise httpx.ReadTimeout(SECRET)
        return httpx.Response(status, json={"model": SECRET, "error": SECRET})

    monkeypatch.delenv(KEY, raising=False)
    transport = httpx.MockTransport(respond)
    with pytest.raises(ValueError, match=KEY):
        cls(
            base_url="https://judge.invalid",
            pinned_model_revision="stable",
            max_tokens=20,
            transport=transport,
        )
    monkeypatch.setenv(KEY, SECRET)
    monkeypatch.setattr("asyncio.sleep", AsyncMock())
    caplog.set_level(logging.DEBUG)
    async with cls(
        base_url="https://judge.invalid",
        pinned_model_revision="stable",
        max_tokens=20,
        transport=transport,
    ) as backend:
        with pytest.raises(ModelRevisionDriftError if status == 200 else JudgeHTTPError) as err:
            await backend.complete("s", "u", model_id="alias")
        assert SECRET not in repr(backend) + str(err.value) + repr(err.value) + caplog.text
        assert calls == (3 if status in (429, 503, 0) else 1)


async def test_retry_after_and_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY, SECRET)
    sleep = AsyncMock()
    monkeypatch.setattr("asyncio.sleep", sleep)
    replies = iter(
        [httpx.Response(429, headers={"Retry-After": "5"}), httpx.Response(502), reply()]
    )

    def respond(request: httpx.Request) -> httpx.Response:
        assert "seed" not in json.loads(request.content)
        assert "response_format" not in json.loads(request.content)
        return next(replies)

    async with OpenAICompatibleJudgeBackend(
        base_url="https://judge.invalid",
        pinned_model_revision="stable",
        max_tokens=20,
        transport=httpx.MockTransport(respond),
    ) as b:
        assert (await b.complete("s", "u", model_id="alias")).tokens_in == 10
    assert sleep.await_args_list == [call(5), call(2)]


@pytest.mark.parametrize("header,expected", [("Thu, 01 Jan 1970 00:00:10 GMT", 8), ("bad", 1)])
async def test_retry_http_date_and_malformed_usage(
    monkeypatch: pytest.MonkeyPatch, header: str, expected: int
) -> None:
    monkeypatch.setenv(KEY, SECRET)
    monkeypatch.setattr("time.time", lambda: 2)
    sleep = AsyncMock()
    monkeypatch.setattr("asyncio.sleep", sleep)
    replies = iter(
        [
            httpx.Response(503, headers={"Retry-After": header}),
            httpx.Response(200, json={"model": "stable", "usage": {}}),
        ]
    )
    async with OpenAICompatibleJudgeBackend(
        base_url="https://judge.invalid",
        pinned_model_revision="stable",
        max_tokens=20,
        transport=httpx.MockTransport(lambda _: next(replies)),
    ) as b:
        with pytest.raises(JudgeHTTPError, match="Malformed"):
            await b.complete("s", "u", model_id="alias")
    sleep.assert_awaited_once_with(expected)


@pytest.mark.parametrize("effort", [None, "none"])
async def test_reasoning_effort_is_sent_only_when_set(
    monkeypatch: pytest.MonkeyPatch, effort: str | None
) -> None:
    monkeypatch.setenv(KEY, SECRET)
    bodies: list[dict[str, object]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return reply()

    async with OpenAICompatibleJudgeBackend(
        base_url="https://judge.invalid/v1/",
        pinned_model_revision="stable",
        max_tokens=50,
        transport=httpx.MockTransport(respond),
        reasoning_effort=effort,
    ) as backend:
        await backend.complete("s", "u", model_id="alias")
    assert bodies[0].get("reasoning_effort") == effort
    assert ("reasoning_effort" in bodies[0]) is (effort is not None)
