"""Contract tests using the official `openai` Python SDK against SAYZEK-ATP gateway."""

import json
from pathlib import Path

import httpx
import openai
import pytest
from tests.fixtures.mock_provider import MockProviderState, build_mock_transport

from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.telemetry import read_records

pytestmark = pytest.mark.contract

CONTRACT_KEY = "sk-contract-key"


def _make_sdk_client(
    tmp_path: Path,
    state: MockProviderState,
    *,
    rpm_limit: int = 60,
    api_key: str = CONTRACT_KEY,
) -> openai.AsyncOpenAI:
    config = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "contract-telemetry.jsonl",
        api_keys=[ApiKeyPolicy(key=CONTRACT_KEY, tenant="contract-tenant", rpm_limit=rpm_limit)],
        models=[ModelInfo(id="mock-small", tier="small", revision="rev-c1")],
    )
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=build_mock_transport(state),
    )
    app = create_app(config=config, upstream_client=upstream)
    http_client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    )
    return openai.AsyncOpenAI(
        api_key=api_key,
        base_url="http://testserver/v1",
        http_client=http_client,
        max_retries=0,
    )


async def test_sdk_models_list_and_chat_completion(tmp_path: Path) -> None:
    """Official AsyncOpenAI SDK lists models and parses non-streaming chat completion."""
    state = MockProviderState()
    client = _make_sdk_client(tmp_path, state)
    async with client:
        models = await client.models.list()
        assert [m.id for m in models.data] == ["mock-small"]

        completion = await client.chat.completions.create(
            model="mock-small",
            messages=[{"role": "user", "content": "Başkent neresi?"}],
        )
        assert completion.choices[0].message.content == "Ankara Türkiye'nin başkentidir."


async def test_sdk_streaming_sse_chunks(tmp_path: Path) -> None:
    """Official AsyncOpenAI SDK consumes SSE stream chunks cleanly."""
    state = MockProviderState()
    client = _make_sdk_client(tmp_path, state)
    parts: list[str] = []
    async with client:
        stream = await client.chat.completions.create(
            model="mock-small",
            messages=[{"role": "user", "content": "Selamla"}],
            stream=True,
        )
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                parts.append(chunk.choices[0].delta.content)
    assert "".join(parts) == "Merhaba dünya!"


async def test_sdk_streaming_tool_calls_delta_reassembly(tmp_path: Path) -> None:
    """Official AsyncOpenAI SDK streams tool_calls deltas and reassembles JSON arguments."""
    state = MockProviderState(mode="tool_stream")
    client = _make_sdk_client(tmp_path, state)
    tool_name = ""
    arg_fragments: list[str] = []
    async with client:
        stream = await client.chat.completions.create(
            model="mock-small",
            messages=[{"role": "user", "content": "Ankara hava durumu?"}],
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "get_weather",
                        "parameters": {
                            "type": "object",
                            "properties": {"city": {"type": "string"}},
                            "required": ["city"],
                        },
                    },
                }
            ],
            stream=True,
        )
        async for chunk in stream:
            for choice in chunk.choices:
                for tc in choice.delta.tool_calls or []:
                    if tc.function and tc.function.name:
                        tool_name = tc.function.name
                    if tc.function and tc.function.arguments:
                        arg_fragments.append(tc.function.arguments)

    assert tool_name == "get_weather"
    assert json.loads("".join(arg_fragments)) == {"city": "Ankara"}


async def test_sdk_error_envelopes_map_to_openai_exceptions(tmp_path: Path) -> None:
    """OpenAI SDK raises typed AuthenticationError, RateLimitError, and APIStatusError."""
    state = MockProviderState()
    bad_client = _make_sdk_client(tmp_path, state, api_key="sk-invalid")
    async with bad_client:
        with pytest.raises(openai.AuthenticationError):
            await bad_client.models.list()

    limited_client = _make_sdk_client(tmp_path, state, rpm_limit=1)
    async with limited_client:
        await limited_client.chat.completions.create(
            model="mock-small",
            messages=[{"role": "user", "content": "1"}],
        )
        with pytest.raises(openai.RateLimitError):
            await limited_client.chat.completions.create(
                model="mock-small",
                messages=[{"role": "user", "content": "2"}],
            )

    err_state = MockProviderState(mode="error_500")
    err_client = _make_sdk_client(tmp_path, err_state)
    async with err_client:
        with pytest.raises(openai.APIStatusError) as exc_info:
            await err_client.chat.completions.create(
                model="mock-small",
                messages=[{"role": "user", "content": "fail"}],
            )
        assert exc_info.value.status_code == 502


async def test_sdk_multi_step_agent_tool_calling_loop_and_telemetry(tmp_path: Path) -> None:
    """OpenAI SDK executes a 3-step plan -> tool_call -> summarize loop through the gateway."""
    state = MockProviderState(mode="agent_loop")
    client = _make_sdk_client(tmp_path, state)
    weather_tool: list[dict[str, object]] = [
        {
            "type": "function",
            "function": {
                "name": "get_weather",
                "parameters": {
                    "type": "object",
                    "properties": {"city": {"type": "string"}},
                    "required": ["city"],
                },
            },
        }
    ]
    user_msg = {"role": "user", "content": "Ankara hava durumunu öğren ve özetle."}

    async with client:
        plan_resp = await client.chat.completions.create(
            model="mock-small",
            messages=[user_msg],  # type: ignore[list-item]
            extra_headers={"X-Agent-Step": "plan"},
        )
        plan_text = plan_resp.choices[0].message.content or ""
        assert "get_weather" in plan_text

        tool_resp = await client.chat.completions.create(
            model="mock-small",
            messages=[
                user_msg,
                {"role": "assistant", "content": plan_text},
                {"role": "user", "content": "Şimdi aracı çağır."},
            ],  # type: ignore[list-item]
            tools=weather_tool,  # type: ignore[arg-type]
            extra_headers={"X-Agent-Step": "tool_call"},
        )
        tool_calls = tool_resp.choices[0].message.tool_calls or []
        assert len(tool_calls) == 1
        tc = tool_calls[0]
        assert tc.id == "call_tr_agent_1"
        assert tc.function.name == "get_weather"
        assert json.loads(tc.function.arguments) == {"city": "Ankara"}

        final_resp = await client.chat.completions.create(
            model="mock-small",
            messages=[
                user_msg,
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                    ],
                },
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": '{"temp_c": 14, "condition": "parçalı bulutlu"}',
                },
            ],  # type: ignore[list-item]
            tools=weather_tool,  # type: ignore[arg-type]
            extra_headers={"X-Agent-Step": "summarize"},
        )
        assert "14°C" in (final_resp.choices[0].message.content or "")

    records = read_records(tmp_path / "contract-telemetry.jsonl")
    assert len(records) == 3
    assert [r.route_decision for r in records] == [
        "passthrough:plan",
        "passthrough:tool_call",
        "passthrough:summarize",
    ]
    assert all(r.redacted is True and r.prompt_text is None for r in records)


async def test_sdk_bad_request_and_timeout_error_envelopes(tmp_path: Path) -> None:
    """OpenAI SDK raises BadRequestError (400) and APIStatusError (504) for invalid/slow calls."""
    state = MockProviderState()
    client = _make_sdk_client(tmp_path, state)
    async with client:
        with pytest.raises(openai.BadRequestError) as bad_exc:
            await client.chat.completions.create(model="mock-small", messages=[])
        assert bad_exc.value.status_code == 400

    timeout_client = _make_sdk_client(tmp_path, MockProviderState(mode="timeout"))
    async with timeout_client:
        with pytest.raises(openai.APIStatusError) as timeout_exc:
            await timeout_client.chat.completions.create(
                model="mock-small",
                messages=[{"role": "user", "content": "zaman aşımı"}],
            )
        assert timeout_exc.value.status_code == 504
