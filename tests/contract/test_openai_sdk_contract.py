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
