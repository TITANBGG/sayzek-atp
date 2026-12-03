"""Phase 1 Task 1.0 Stage 2 (Security Audit) offline verification and regression tests."""

import json
from pathlib import Path

import httpx
import pytest
from tests.fixtures.mock_provider import MockProviderState, build_mock_transport

from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
    load_runtime_config,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


async def test_s1_hardcoded_dev_fallback_key_rejected_when_env_unset(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """S1: Unset SAYZEK_DEMO_API_KEY must not fall back to sk-sayzek-dev-placeholder."""
    monkeypatch.delenv("SAYZEK_DEMO_API_KEY", raising=False)
    runtime = load_runtime_config(
        gateway_yaml=REPO_ROOT / "configs" / "gateway.yaml",
        models_yaml=REPO_ROOT / "configs" / "models.yaml",
    )
    runtime = runtime.model_copy(update={"telemetry_path": tmp_path / "s1-telemetry.jsonl"})

    assert runtime.api_keys == []

    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=build_mock_transport(MockProviderState()),
    )
    app = create_app(config=runtime, upstream_client=upstream)
    model_id = runtime.models[0].id

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        headers = {"Authorization": "Bearer sk-sayzek-dev-placeholder"}
        models_resp = await client.get("/v1/models", headers=headers)
        chat_resp = await client.post(
            "/v1/chat/completions",
            headers=headers,
            json={"model": model_id, "messages": [{"role": "user", "content": "merhaba"}]},
        )

    assert models_resp.status_code == 401
    assert models_resp.json()["error"]["type"] == "authentication_error"
    assert chat_resp.status_code == 401
    assert chat_resp.json()["error"]["type"] == "authentication_error"


async def test_s2_unregistered_model_rejected_and_cannot_bypass_budget(tmp_path: Path) -> None:
    """S2: Unregistered model IDs must be rejected (400) before upstream call and cost=0 bypass."""
    upstream_calls = 0

    async def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal upstream_calls
        upstream_calls += 1
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-s2",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
            },
        )

    client_key = "sk-s2-budget-test"
    config = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "s2-telemetry.jsonl",
        redact_payloads=True,
        api_keys=[
            ApiKeyPolicy(
                key=client_key,
                tenant="s2-tenant",
                rpm_limit=50,
                daily_budget_usd=0.02,
            )
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-s2",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            )
        ],
    )
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(config=config, upstream_client=upstream)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        headers = {"Authorization": f"Bearer {client_key}"}
        non_stream = await client.post(
            "/v1/chat/completions",
            headers=headers,
            json={
                "model": "unregistered-evil-model",
                "messages": [{"role": "user", "content": "bütçeyi aş"}],
            },
        )
        stream_resp = await client.post(
            "/v1/chat/completions",
            headers=headers,
            json={
                "model": "unregistered-evil-model",
                "stream": True,
                "messages": [{"role": "user", "content": "stream ile bütçeyi aş"}],
            },
        )

    assert non_stream.status_code == 400
    assert non_stream.json()["error"]["type"] == "invalid_request_error"
    assert non_stream.json()["error"]["code"] == "model_not_found"
    assert non_stream.json()["error"]["param"] == "model"

    assert stream_resp.status_code == 400
    assert stream_resp.json()["error"]["type"] == "invalid_request_error"
    assert stream_resp.json()["error"]["code"] == "model_not_found"
    assert stream_resp.json()["error"]["param"] == "model"
    assert upstream_calls == 0


async def test_s5_error_envelopes_openai_format_and_no_secret_or_internal_leak(
    tmp_path: Path,
) -> None:
    """S5: Error bodies (400/401/429/502/504) use OpenAI shape and never leak secrets/paths."""
    mode = {"value": "upstream_401"}
    upstream_secret = "sk-upstream-top-secret-999"

    async def handler(request: httpx.Request) -> httpx.Response:
        cur = mode["value"]
        if cur == "upstream_401":
            return httpx.Response(
                401,
                json={"error": {"message": f"Invalid upstream token {upstream_secret}"}},
            )
        if cur == "upstream_403":
            return httpx.Response(
                403,
                json={"error": {"message": f"Forbidden for key {upstream_secret}"}},
            )
        if cur == "upstream_500":
            return httpx.Response(
                500,
                text="Traceback (most recent call last): File '/opt/vllm/server.py', line 42",
            )
        if cur == "connect_error":
            raise httpx.ConnectError(
                "Connection refused to http://10.0.0.9:11434/internal/secret-path",
                request=request,
            )
        if cur == "timeout":
            raise httpx.ReadTimeout("Upstream read timed out", request=request)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-s5",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50},
            },
        )

    client_key = "sk-s5-client"
    config = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "s5-telemetry.jsonl",
        redact_payloads=True,
        api_keys=[
            ApiKeyPolicy(
                key=client_key,
                tenant="s5-tenant",
                rpm_limit=10,
                daily_budget_usd=0.05,
            )
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-s5",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            )
        ],
    )
    upstream = UpstreamClient(
        base_url="http://10.0.0.9:11434/internal/secret-path/v1",
        api_key=upstream_secret,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(config=config, upstream_client=upstream)

    def assert_openai_error_safe(resp: httpx.Response, expected_status: int) -> None:
        assert resp.status_code == expected_status
        body = resp.json()
        err = body["error"]
        assert {"message", "type", "param", "code"}.issubset(err.keys())
        raw = resp.text
        for forbidden in (
            upstream_secret,
            "10.0.0.9",
            "/internal/secret-path",
            "Traceback",
            "/opt/vllm/server.py",
        ):
            assert forbidden not in raw

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        headers = {"Authorization": f"Bearer {client_key}"}
        valid_payload = {"model": "mock-small", "messages": [{"role": "user", "content": "test"}]}

        # 400 (bad JSON and missing messages)
        r400_json = await client.post(
            "/v1/chat/completions",
            headers={**headers, "Content-Type": "application/json"},
            content=b"{bad",
        )
        assert_openai_error_safe(r400_json, 400)
        r400_msg = await client.post("/v1/chat/completions", headers=headers, json={"model": "m"})
        assert_openai_error_safe(r400_msg, 400)

        # 401 (missing/wrong key)
        r401 = await client.post("/v1/chat/completions", json=valid_payload)
        assert_openai_error_safe(r401, 401)

        # 502 (upstream 401 / 403 / 500 / connect_error)
        for cur_mode in ("upstream_401", "upstream_403", "upstream_500", "connect_error"):
            mode["value"] = cur_mode
            r502 = await client.post("/v1/chat/completions", headers=headers, json=valid_payload)
            assert_openai_error_safe(r502, 502)

        # Streaming connect_error SSE payload
        mode["value"] = "connect_error"
        r502_stream = await client.post(
            "/v1/chat/completions",
            headers=headers,
            json={**valid_payload, "stream": True},
        )
        assert r502_stream.status_code == 200
        err_obj = json.loads(r502_stream.text.strip().removeprefix("data: "))
        assert {"message", "type", "param", "code"}.issubset(err_obj["error"].keys())
        assert "10.0.0.9" not in r502_stream.text
        assert "/internal/secret-path" not in r502_stream.text

        # 504 (timeout)
        mode["value"] = "timeout"
        r504 = await client.post("/v1/chat/completions", headers=headers, json=valid_payload)
        assert_openai_error_safe(r504, 504)

        # 429 (budget exhausted after 1 successful expensive call)
        mode["value"] = "ok"
        r_ok = await client.post("/v1/chat/completions", headers=headers, json=valid_payload)
        assert r_ok.status_code == 200
        r429 = await client.post("/v1/chat/completions", headers=headers, json=valid_payload)
        assert_openai_error_safe(r429, 429)
