"""Phase 1 Task 1.0 Stage 2 (Security Audit) offline verification and regression tests."""

import asyncio
import inspect
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from tests.fixtures.mock_provider import MockProviderState, build_mock_transport

from sayzek.config import GatewaySettings, load_yaml_config
from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
    load_runtime_config,
)
from sayzek.telemetry import (
    JsonlTelemetryWriter,
    SingleWorkerLock,
    TelemetryRecord,
    hash_text,
    read_records,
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
        # max_tokens=10 keeps the S4 reservation (35 est. input + 10 output tokens = $0.045)
        # under the $0.05 budget so the 502/504 paths are reachable (AUD-SEC-02).
        valid_payload = {
            "model": "mock-small",
            "max_tokens": 10,
            "messages": [{"role": "user", "content": "test"}],
        }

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

        # Streaming connect_error before the first SSE byte: a real 502 since Y7
        mode["value"] = "connect_error"
        r502_stream = await client.post(
            "/v1/chat/completions",
            headers=headers,
            json={**valid_payload, "stream": True},
        )
        assert_openai_error_safe(r502_stream, 502)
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


async def test_s3_tenant_isolation_rpm_budget_and_telemetry(tmp_path: Path) -> None:
    """S3: Key A cannot exhaust Key B's RPM or budget, and telemetry records distinct tenants."""
    key_a_rpm = "sk-tenant-a-rpm"
    key_a_budget = "sk-tenant-a-budget"
    key_b = "sk-tenant-b"
    telemetry_path = tmp_path / "s3-telemetry.jsonl"
    config = GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=True,
        api_keys=[
            ApiKeyPolicy(key=key_a_rpm, tenant="tenant-a", rpm_limit=2, daily_budget_usd=10.0),
            ApiKeyPolicy(
                key=key_a_budget, tenant="tenant-a-low", rpm_limit=10, daily_budget_usd=0.05
            ),
            ApiKeyPolicy(key=key_b, tenant="tenant-b", rpm_limit=5, daily_budget_usd=10.0),
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-s3",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            )
        ],
    )
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=build_mock_transport(MockProviderState()),
    )
    app = create_app(config=config, upstream_client=upstream)
    # max_tokens=5 -> reservation 37 est. input + 5 output tokens = $0.042 (AUD-SEC-02)
    # (Faz 1.6 estimate: ceil(chars/2) + 16).
    payload = {
        "model": "mock-small",
        "max_tokens": 5,
        "messages": [{"role": "user", "content": "izolasyon"}],
    }

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # Exhaust key_a_rpm (rpm_limit=2)
        assert (
            await client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {key_a_rpm}"},
                json=payload,
            )
        ).status_code == 200
        assert (
            await client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {key_a_rpm}"},
                json=payload,
            )
        ).status_code == 200
        blocked_rpm = await client.post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {key_a_rpm}"}, json=payload
        )
        assert blocked_rpm.status_code == 429
        assert blocked_rpm.json()["error"]["code"] == "rate_limit_exceeded"

        # Exhaust key_a_budget: spend $0.023 + next reservation $0.042 = $0.065 > $0.05
        assert (
            await client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {key_a_budget}"},
                json=payload,
            )
        ).status_code == 200
        blocked_budget = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key_a_budget}"},
            json=payload,
        )
        assert blocked_budget.status_code == 429
        assert blocked_budget.json()["error"]["code"] == "daily_budget_exceeded"

        # Tenant B remains unaffected
        b_resp = await client.post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {key_b}"}, json=payload
        )
        assert b_resp.status_code == 200

    records = read_records(telemetry_path)
    assert len(records) == 4
    by_tenant = {(r.tenant, r.user_hash) for r in records}
    assert by_tenant == {
        ("tenant-a", hash_text(key_a_rpm)),
        ("tenant-a-low", hash_text(key_a_budget)),
        ("tenant-b", hash_text(key_b)),
    }


async def test_s4_rate_limit_exact_boundary_and_concurrent_requests(tmp_path: Path) -> None:
    """S4: Exact RPM limit, limit+1, and concurrent gather requests enforce 429 strictly."""
    seq_key = "sk-s4-seq"
    conc_key = "sk-s4-conc"
    config = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "s4-rpm.jsonl",
        api_keys=[
            ApiKeyPolicy(key=seq_key, tenant="s4-seq", rpm_limit=3, daily_budget_usd=10.0),
            ApiKeyPolicy(key=conc_key, tenant="s4-conc", rpm_limit=3, daily_budget_usd=10.0),
        ],
        models=[ModelInfo(id="mock-small", tier="small", revision="rev-s4")],
    )
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=build_mock_transport(MockProviderState()),
    )
    app = create_app(config=config, upstream_client=upstream)
    payload = {"model": "mock-small", "messages": [{"role": "user", "content": "sınır"}]}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        seq_statuses = [
            (
                await client.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {seq_key}"},
                    json=payload,
                )
            ).status_code
            for _ in range(4)
        ]
        assert seq_statuses == [200, 200, 200, 429]

        conc_resps = await asyncio.gather(
            *[
                client.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {conc_key}"},
                    json=payload,
                )
                for _ in range(6)
            ]
        )
        conc_statuses = sorted(r.status_code for r in conc_resps)
        assert conc_statuses == [200, 200, 200, 429, 429, 429]


async def test_s4_daily_budget_boundary_concurrent_overdraft_and_zero_budget_p2(
    tmp_path: Path,
) -> None:
    """S4: Exact budget boundary, concurrent reservation cap (AUD-SEC-02) and 0.0=unlimited."""

    async def slow_handler(_request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.04)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-s4",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "tamam"}}],
                "usage": {"prompt_tokens": 15, "completion_tokens": 8},
            },
        )

    exact_key = "sk-s4-exact"
    race_key = "sk-s4-race"
    zero_key = "sk-s4-zero"
    config = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "s4-budget.jsonl",
        api_keys=[
            # 23 tokens * $1000/1M = $0.023 exact
            ApiKeyPolicy(key=exact_key, tenant="exact", rpm_limit=20, daily_budget_usd=0.043),
            ApiKeyPolicy(key=race_key, tenant="race", rpm_limit=20, daily_budget_usd=0.087),
            ApiKeyPolicy(key=zero_key, tenant="zero", rpm_limit=20, daily_budget_usd=0.0),
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-s4",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            )
        ],
    )
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=httpx.MockTransport(slow_handler),
    )
    app = create_app(config=config, upstream_client=upstream)
    # max_tokens=8 -> reservation 35 est. input + 8 output tokens = $0.043 per request
    # (Faz 1.6 estimate: ceil(chars/2) + 16); each completed request spends $0.023.
    payload = {
        "model": "mock-small",
        "max_tokens": 8,
        "messages": [{"role": "user", "content": "bütçe"}],
    }

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # Exact boundary: 1st reservation $0.043 == daily_budget_usd fits, 2nd returns 429
        first = await client.post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {exact_key}"}, json=payload
        )
        second = await client.post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {exact_key}"}, json=payload
        )
        assert first.status_code == 200
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "daily_budget_exceeded"

        # AUD-SEC-02 fixed: in-flight reservations ($0.043 each, 2 fit in $0.087) cap concurrency;
        # after both spend $0.023 the remaining $0.041 no longer fits a reservation.
        # previously all three passed the pre-check and overdrew the budget (P2).
        race_resps = await asyncio.gather(
            *[
                client.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {race_key}"},
                    json=payload,
                )
                for _ in range(3)
            ]
        )
        assert sorted(r.status_code for r in race_resps) == [200, 200, 429]
        after_race = await client.post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {race_key}"}, json=payload
        )
        assert after_race.status_code == 429

        # P2 evidence 2: daily_budget_usd=0.0 is treated as unlimited
        z1 = await client.post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {zero_key}"}, json=payload
        )
        z2 = await client.post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {zero_key}"}, json=payload
        )
        assert z1.status_code == 200
        assert z2.status_code == 200


async def test_s6_redaction_default_and_no_prompt_response_or_auth_leak(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """S6: redact_payloads defaults to True and hides prompts, responses, and auth headers."""
    monkeypatch.setenv("SAYZEK_DEMO_API_KEY", "sk-s6-secret-client-key")
    assert GatewaySettings().redact_payloads is True
    assert GatewayRuntimeConfig().redact_payloads is True

    runtime = load_runtime_config(
        gateway_yaml=REPO_ROOT / "configs" / "gateway.yaml",
        models_yaml=REPO_ROOT / "configs" / "models.yaml",
    )
    assert runtime.redact_payloads is True

    secret_prompt = "TCKN 12345678901 Anne kizlik soyadi OZTURK"
    secret_response = "Gizli yanit: TCKN 98765432100 onaylandi"

    async def handler(request: httpx.Request) -> httpx.Response:
        if b'"stream":true' in request.content or b'"stream": true' in request.content:
            sse = (
                f'data: {{"choices":[{{"delta":{{"content":"{secret_response}"}}}}]}}\n\n'
                'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":5}}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(
                200, content=sse.encode("utf-8"), headers={"content-type": "text/event-stream"}
            )
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-s6",
                "object": "chat.completion",
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": secret_response}}
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    telemetry_path = tmp_path / "s6-telemetry.jsonl"
    runtime = runtime.model_copy(update={"telemetry_path": telemetry_path})
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(config=runtime, upstream_client=upstream)
    model_id = runtime.models[0].id
    headers = {"Authorization": "Bearer sk-s6-secret-client-key"}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        r1 = await client.post(
            "/v1/chat/completions",
            headers=headers,
            json={"model": model_id, "messages": [{"role": "user", "content": secret_prompt}]},
        )
        r2 = await client.post(
            "/v1/chat/completions",
            headers=headers,
            json={
                "model": model_id,
                "stream": True,
                "messages": [{"role": "user", "content": secret_prompt}],
            },
        )
        assert r1.status_code == 200
        assert r2.status_code == 200

    raw = telemetry_path.read_text(encoding="utf-8")
    for forbidden in (
        secret_prompt,
        secret_response,
        "12345678901",
        "98765432100",
        "sk-s6-secret-client-key",
        "Authorization",
        "Bearer",
    ):
        assert forbidden not in raw

    records = read_records(telemetry_path)
    assert len(records) == 2
    assert all(rec.redacted is True and rec.prompt_text is None for rec in records)


def test_s7_localhost_default_and_upstream_key_env_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """S7: Only loopback bind hosts are allowed; upstream key comes from env only."""
    monkeypatch.delenv("SAYZEK_GATEWAY_HOST", raising=False)
    monkeypatch.delenv("SAYZEK_UPSTREAM_API_KEY", raising=False)

    assert GatewaySettings().gateway_host == "127.0.0.1"
    repo_gw = load_yaml_config(REPO_ROOT / "configs" / "gateway.yaml")
    assert repo_gw["host"] == "127.0.0.1"

    safe_gw = tmp_path / "gateway-safe.yaml"
    safe_gw.write_text(
        'host: "127.0.0.1"\nupstream_api_key: "sk-yaml-should-be-ignored"\napi_keys: []\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("SAYZEK_UPSTREAM_API_KEY", "sk-env-upstream-secret")
    runtime = load_runtime_config(
        gateway_yaml=safe_gw,
        models_yaml=REPO_ROOT / "configs" / "models.yaml",
    )
    assert runtime.upstream_api_key is not None
    assert runtime.upstream_api_key.get_secret_value() == "sk-env-upstream-secret"
    assert "sk-yaml-should-be-ignored" not in repr(runtime)
    assert "sk-env-upstream-secret" not in repr(runtime)
    assert runtime.host == "127.0.0.1"

    # Valid loopback hosts must be accepted
    for valid_host in ("127.0.0.1", "::1", "localhost"):
        monkeypatch.setenv("SAYZEK_GATEWAY_HOST", valid_host)
        assert GatewaySettings().gateway_host == valid_host
        assert GatewayRuntimeConfig(host=valid_host).host == valid_host

    # Non-loopback bind hosts must be rejected at config/runtime validation time
    monkeypatch.setenv("SAYZEK_GATEWAY_HOST", "0.0.0.0")
    with pytest.raises(ValidationError):
        GatewaySettings()
    with pytest.raises(ValidationError):
        GatewayRuntimeConfig(host="0.0.0.0")

    monkeypatch.delenv("SAYZEK_GATEWAY_HOST", raising=False)
    bad_gw = tmp_path / "gateway-bad-host.yaml"
    bad_gw.write_text('host: "0.0.0.0"\napi_keys: []\n', encoding="utf-8")
    with pytest.raises(ValueError, match="loopback"):
        load_runtime_config(
            gateway_yaml=bad_gw,
            models_yaml=REPO_ROOT / "configs" / "models.yaml",
        )


async def test_s8_telemetry_writer_single_process_safe_and_multiworker_rejected(
    tmp_path: Path,
) -> None:
    """S8: Single-process asyncio.Lock writes cleanly; multi-worker startup is rejected."""
    telemetry_path = tmp_path / "s8-telemetry.jsonl"
    writer = JsonlTelemetryWriter(telemetry_path)

    # In-process asyncio.Lock serializes write(); since Stage 6 (Y4) write_sync also appends
    # under a threading lock, so loop-thread and worker-thread appends never overlap.
    assert isinstance(writer._lock, asyncio.Lock)
    assert "self._file_lock" in inspect.getsource(writer.write_sync)

    records_to_write = [
        TelemetryRecord(
            request_id=f"req-s8-{idx}",
            tenant="tenant-s8",
            user_hash="abc123",
            route_decision="passthrough",
            redacted=True,
            prompt_sha256="deadbeef" * 8,
            prompt_text=None,
        )
        for idx in range(25)
    ]
    await asyncio.gather(*(writer.write(rec) for rec in records_to_write))
    writer.write_sync(
        TelemetryRecord(
            request_id="req-s8-sync",
            tenant="tenant-s8",
            user_hash="abc123",
            route_decision="passthrough",
            redacted=True,
            prompt_sha256="deadbeef" * 8,
            prompt_text=None,
        )
    )

    loaded = read_records(telemetry_path)
    assert len(loaded) == 26
    assert {r.request_id for r in loaded} == {f"req-s8-{idx}" for idx in range(25)} | {
        "req-s8-sync"
    }


async def test_s8_multiworker_rejected_at_startup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """S8: Gateway lifespan rejects WEB_CONCURRENCY>1 and concurrent lock holders."""
    shared_telemetry = tmp_path / "shared-telemetry.jsonl"
    cfg = GatewayRuntimeConfig(
        telemetry_path=shared_telemetry,
        api_keys=[ApiKeyPolicy(key="sk-s8", tenant="t-s8")],
        models=[ModelInfo(id="mock-small", tier="small", revision="rev-s8")],
    )

    # Case 1: WEB_CONCURRENCY > 1 is rejected at startup
    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    app_wc = create_app(config=cfg)
    with pytest.raises(RuntimeError, match="single-worker|WEB_CONCURRENCY"):
        async with app_wc.router.lifespan_context(app_wc):
            pass

    # Case 2: Second concurrent gateway on the same telemetry path is rejected while first runs
    monkeypatch.delenv("WEB_CONCURRENCY", raising=False)
    app1 = create_app(config=cfg)
    app2 = create_app(config=cfg)
    async with app1.router.lifespan_context(app1):
        with pytest.raises(RuntimeError, match="multi-worker|lock"):
            async with app2.router.lifespan_context(app2):
                pass

    # After app1 exits lifespan and releases the lock, app2 can start cleanly
    async with app2.router.lifespan_context(app2):
        pass


def test_s8_cross_process_lock_contention_subprocess(tmp_path: Path) -> None:
    """S8: Two OS processes racing on SingleWorkerLock cannot both hold the telemetry lock."""
    telemetry_path = tmp_path / "proc-telemetry.jsonl"
    ready_file = tmp_path / "holder.ready"
    stop_file = tmp_path / "holder.stop"

    holder_script = (
        "from pathlib import Path\n"
        "import time\n"
        "from sayzek.telemetry import SingleWorkerLock\n"
        f"lock = SingleWorkerLock(Path({str(telemetry_path)!r}))\n"
        "lock.acquire()\n"
        "try:\n"
        f"    Path({str(ready_file)!r}).write_text('ready', encoding='utf-8')\n"
        "    deadline = time.monotonic() + 15.0\n"
        f"    while not Path({str(stop_file)!r}).exists() and time.monotonic() < deadline:\n"
        "        time.sleep(0.05)\n"
        "finally:\n"
        "    lock.release()\n"
    )
    contender_script = (
        "from pathlib import Path\n"
        "import sys, time\n"
        "from sayzek.telemetry import SingleWorkerLock\n"
        f"ready = Path({str(ready_file)!r})\n"
        "deadline = time.monotonic() + 10.0\n"
        "while not ready.exists() and time.monotonic() < deadline:\n"
        "    time.sleep(0.05)\n"
        "if not ready.exists():\n"
        "    sys.exit(2)\n"
        f"lock = SingleWorkerLock(Path({str(telemetry_path)!r}))\n"
        "try:\n"
        "    lock.acquire()\n"
        "except RuntimeError:\n"
        "    sys.exit(0)\n"
        "lock.release()\n"
        "sys.exit(1)\n"
    )

    holder = subprocess.Popen(
        [sys.executable, "-c", holder_script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        contender = subprocess.run(
            [sys.executable, "-c", contender_script],
            capture_output=True,
            text=True,
            timeout=10.0,
            check=False,
        )
        assert contender.returncode == 0, contender.stderr or contender.stdout
    finally:
        stop_file.write_text("stop", encoding="utf-8")
        try:
            holder.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            holder.kill()
            holder.wait(timeout=5.0)
    assert holder.returncode == 0

    reacquired = SingleWorkerLock(telemetry_path)
    reacquired.acquire()
    reacquired.release()
