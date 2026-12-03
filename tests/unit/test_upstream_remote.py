"""Tests for remote (authenticated) upstream providers such as EVREN (ADR-004)."""

from pathlib import Path

import httpx
import pytest

from sayzek.config import GatewaySettings
from sayzek.gateway import GatewayError, UpstreamClient
from sayzek.gateway.app import apply_default_body, load_runtime_config

PAYLOAD = {"model": "m", "messages": [{"role": "user", "content": "merhaba"}]}


async def test_upstream_sends_bearer_key_when_configured() -> None:
    """A configured upstream API key is sent as an Authorization Bearer header."""
    seen: list[str | None] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("authorization"))
        return httpx.Response(200, json={"ok": True})

    client = UpstreamClient(
        base_url="https://remote/v1",
        api_key="sk-upstream-test",
        transport=httpx.MockTransport(handler),
    )
    try:
        await client.chat_completion(PAYLOAD)
        async for _ in client.stream_chat_completion(PAYLOAD):
            pass
    finally:
        await client.aclose()
    assert seen == ["Bearer sk-upstream-test", "Bearer sk-upstream-test"]


async def test_upstream_omits_authorization_without_key() -> None:
    """Local upstreams without a key receive no Authorization header."""
    seen: list[str | None] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("authorization"))
        return httpx.Response(200, json={"ok": True})

    client = UpstreamClient(base_url="http://local/v1", transport=httpx.MockTransport(handler))
    try:
        await client.chat_completion(PAYLOAD)
    finally:
        await client.aclose()
    assert seen == [None]


@pytest.mark.parametrize(
    ("upstream_status", "expected_status", "expected_code"),
    [
        (429, 429, "upstream_rate_limited"),
        (503, 503, "upstream_overloaded"),
        (500, 502, "upstream_error"),
        (401, 502, "upstream_auth_error"),
        (403, 502, "upstream_auth_error"),
    ],
)
async def test_upstream_quota_and_auth_errors_map_correctly(
    upstream_status: int, expected_status: int, expected_code: str
) -> None:
    """Upstream quota exhaustion stays 429; upstream key problems are gateway faults (502)."""

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(upstream_status, json={"error": {"message": "x"}})

    client = UpstreamClient(base_url="https://remote/v1", transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(GatewayError) as exc_plain:
            await client.chat_completion(PAYLOAD)
        assert exc_plain.value.status_code == expected_status
        assert exc_plain.value.code == expected_code

        with pytest.raises(GatewayError) as exc_stream:
            async for _ in client.stream_chat_completion(PAYLOAD):
                pass
        assert exc_stream.value.status_code == expected_status
        assert exc_stream.value.code == expected_code
    finally:
        await client.aclose()


def test_upstream_api_key_read_from_env_and_hidden(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """SAYZEK_UPSTREAM_API_KEY reaches runtime config but never appears in reprs."""
    monkeypatch.setenv("SAYZEK_UPSTREAM_API_KEY", "sk-secret-evren")
    settings = GatewaySettings()
    assert settings.upstream_api_key is not None
    assert settings.upstream_api_key.get_secret_value() == "sk-secret-evren"
    assert "sk-secret-evren" not in repr(settings)

    runtime = load_runtime_config(
        gateway_yaml=tmp_path / "missing.yaml", models_yaml=tmp_path / "missing.yaml"
    )
    assert runtime.upstream_api_key is not None
    assert runtime.upstream_api_key.get_secret_value() == "sk-secret-evren"
    assert "sk-secret-evren" not in repr(runtime)


def test_upstream_api_key_defaults_to_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the env var no upstream key is configured."""
    monkeypatch.delenv("SAYZEK_UPSTREAM_API_KEY", raising=False)
    assert GatewaySettings().upstream_api_key is None


def test_apply_default_body_injects_missing_keys_only() -> None:
    """Registry defaults (e.g. disabled thinking) fill gaps but never override the client."""
    defaults = {"chat_template_kwargs": {"enable_thinking": False}}
    merged = apply_default_body({"model": "m", "messages": []}, defaults)
    assert merged["chat_template_kwargs"] == {"enable_thinking": False}

    client_choice = {"model": "m", "chat_template_kwargs": {"enable_thinking": True}}
    kept = apply_default_body(client_choice, defaults)
    assert kept["chat_template_kwargs"] == {"enable_thinking": True}

    # Defaults are copied, so mutating the result never leaks into the registry.
    merged["chat_template_kwargs"]["enable_thinking"] = True
    assert defaults["chat_template_kwargs"]["enable_thinking"] is False


def test_runtime_config_loads_default_body_from_models_yaml(tmp_path: Path) -> None:
    """`defaults.extra_body` in models.yaml becomes the gateway default request body."""
    models_yaml = tmp_path / "models.yaml"
    models_yaml.write_text(
        "defaults:\n  extra_body:\n    chat_template_kwargs:\n      enable_thinking: false\n"
        "tiers: {}\n",
        encoding="utf-8",
    )
    runtime = load_runtime_config(gateway_yaml=tmp_path / "missing.yaml", models_yaml=models_yaml)
    assert runtime.default_body == {"chat_template_kwargs": {"enable_thinking": False}}


async def test_gateway_forwards_default_body_upstream(tmp_path: Path) -> None:
    """The gateway sends registry defaults to the upstream on non-streaming requests."""
    from httpx import ASGITransport, AsyncClient

    from sayzek.gateway import ApiKeyPolicy, GatewayRuntimeConfig, ModelInfo, create_app

    seen: list[dict[str, object]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        import json

        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Ankara"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1},
            },
        )

    config = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "t.jsonl",
        api_keys=[ApiKeyPolicy(key="k", tenant="t", rpm_limit=10, daily_budget_usd=1.0)],
        models=[ModelInfo(id="m", tier="small", revision="r1")],
        default_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    upstream = UpstreamClient(base_url="https://remote/v1", transport=httpx.MockTransport(handler))
    app = create_app(config=config, upstream_client=upstream)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://gw") as client:
            resp = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer k"},
                json=PAYLOAD,
            )
        assert resp.status_code == 200
        assert seen[0]["chat_template_kwargs"] == {"enable_thinking": False}
    finally:
        await upstream.aclose()


async def test_upstream_and_gateway_preserve_resets_at_and_retry_after() -> None:
    """503/429 retry hints (`resets_at` JSON field and `Retry-After` header) survive gateway."""
    from httpx import ASGITransport, AsyncClient

    from sayzek.gateway import ApiKeyPolicy, GatewayRuntimeConfig, ModelInfo, create_app

    async def handler(request: httpx.Request) -> httpx.Response:
        body_in = await request.aread()
        if b'"429"' in body_in:
            return httpx.Response(
                429,
                headers={"Retry-After": "9"},
                json={"error": {"message": "rate limited"}},
            )
        return httpx.Response(
            503,
            headers={"Retry-After": "12"},
            json={"error": {"message": "busy"}, "resets_at": "2026-12-03T00:10:00Z"},
        )

    config = GatewayRuntimeConfig(
        api_keys=[ApiKeyPolicy(key="k", tenant="t", rpm_limit=100, daily_budget_usd=10.0)],
        models=[
            ModelInfo(id="m", tier="small", revision="r1"),
            ModelInfo(id="429", tier="small", revision="r1"),
        ],
    )
    upstream = UpstreamClient(base_url="https://remote/v1", transport=httpx.MockTransport(handler))
    app = create_app(config=config, upstream_client=upstream)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://gw") as client:
            r503 = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer k"},
                json={"model": "m", "messages": [{"role": "user", "content": "503"}]},
            )
            assert r503.status_code == 503
            assert r503.headers.get("retry-after") == "12"
            assert r503.json()["error"]["resets_at"] == "2026-12-03T00:10:00Z"

            r429 = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer k"},
                json={"model": "429", "messages": [{"role": "user", "content": "429"}]},
            )
            assert r429.status_code == 429
            assert r429.headers.get("retry-after") == "9"
    finally:
        await upstream.aclose()


async def test_gateway_records_cached_tokens_in_non_streaming_and_sse(tmp_path: Path) -> None:
    """Gateway extracts prompt_tokens_details.cached_tokens into TelemetryRecord."""
    from httpx import ASGITransport, AsyncClient

    from sayzek.gateway import ApiKeyPolicy, GatewayRuntimeConfig, ModelInfo, create_app
    from sayzek.telemetry import read_records

    async def handler(request: httpx.Request) -> httpx.Response:
        if b'"stream":true' in request.content or b'"stream": true' in request.content:
            sse = (
                'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n'
                'data: {"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":5,'
                '"prompt_tokens_details":{"cached_tokens":60}}}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(
                200, content=sse.encode(), headers={"content-type": "text/event-stream"}
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 5,
                    "prompt_tokens_details": {"cached_tokens": 40},
                },
            },
        )

    telemetry_path = tmp_path / "gateway-telemetry.jsonl"
    config = GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        api_keys=[ApiKeyPolicy(key="k", tenant="t", rpm_limit=100, daily_budget_usd=10.0)],
        models=[ModelInfo(id="m", tier="small", revision="r1")],
    )
    upstream = UpstreamClient(base_url="https://remote/v1", transport=httpx.MockTransport(handler))
    app = create_app(config=config, upstream_client=upstream)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://gw") as client:
            r1 = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer k"},
                json=PAYLOAD,
            )
            assert r1.status_code == 200
            r2 = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer k"},
                json={**PAYLOAD, "stream": True},
            )
            assert r2.status_code == 200
    finally:
        await upstream.aclose()

    records = read_records(telemetry_path)
    assert len(records) == 2
    assert records[0].cached_tokens_in == 40
    assert records[1].cached_tokens_in == 60
