"""Edge-case tests for AuthAndQuotaGuard, UpstreamClient, and gateway error paths."""

from datetime import date
from pathlib import Path

import httpx
import pytest

from sayzek.gateway import (
    ApiKeyPolicy,
    AuthAndQuotaGuard,
    GatewayError,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.telemetry import read_records


def test_auth_guard_sliding_window_and_utc_day_rollover() -> None:
    """RPM window expires after 60s and daily spend resets on UTC date rollover."""
    now = 100.0
    today = date(2026, 12, 2)
    policy = ApiKeyPolicy(key="k1", tenant="t1", rpm_limit=2, daily_budget_usd=1.0)
    guard = AuthAndQuotaGuard(
        [policy],
        clock=lambda: now,
        today_fn=lambda: today,
    )

    guard.check_and_consume_quota(policy)
    guard.check_and_consume_quota(policy)
    with pytest.raises(GatewayError) as exc_rpm:
        guard.check_and_consume_quota(policy)
    assert exc_rpm.value.status_code == 429

    # Advance past 60s sliding window
    now = 161.0
    guard.check_and_consume_quota(policy)

    # Non-positive spend is ignored; reaching budget blocks until UTC rollover
    guard.record_spend(policy, 0.0)
    guard.record_spend(policy, -1.0)
    guard.record_spend(policy, 1.0)
    with pytest.raises(GatewayError) as exc_budget:
        guard.check_and_consume_quota(policy)
    assert exc_budget.value.code == "daily_budget_exceeded"

    today = date(2026, 12, 3)
    guard.check_and_consume_quota(policy)


async def test_upstream_client_error_mappings() -> None:
    """UpstreamClient maps 4xx, 5xx, non-dict JSON, connect errors, and timeouts."""
    scenario = {"mode": "400"}

    async def handler(request: httpx.Request) -> httpx.Response:
        mode = scenario["mode"]
        if mode == "400":
            return httpx.Response(400, json={"error": {"message": "bad"}})
        if mode == "500":
            return httpx.Response(500, text="boom")
        if mode == "list_json":
            return httpx.Response(200, json=[1, 2, 3])
        if mode == "connect_error":
            raise httpx.ConnectError("refused", request=request)
        if mode == "timeout":
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(200, json={"ok": True})

    client = UpstreamClient(
        base_url="http://upstream/v1",
        transport=httpx.MockTransport(handler),
    )
    payload = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
    try:
        with pytest.raises(GatewayError) as exc400:
            await client.chat_completion(payload)
        assert exc400.value.status_code == 400

        scenario["mode"] = "list_json"
        with pytest.raises(GatewayError) as exc_list:
            await client.chat_completion(payload)
        assert exc_list.value.status_code == 502

        scenario["mode"] = "connect_error"
        with pytest.raises(GatewayError) as exc_conn:
            await client.chat_completion(payload)
        assert exc_conn.value.status_code == 502

        # Streaming error paths
        scenario["mode"] = "500"
        with pytest.raises(GatewayError) as exc_s500:
            async for _ in client.stream_chat_completion(payload):
                pass
        assert exc_s500.value.status_code == 502

        scenario["mode"] = "400"
        with pytest.raises(GatewayError) as exc_s400:
            async for _ in client.stream_chat_completion(payload):
                pass
        assert exc_s400.value.status_code == 400

        scenario["mode"] = "timeout"
        with pytest.raises(GatewayError) as exc_stimeout:
            async for _ in client.stream_chat_completion(payload):
                pass
        assert exc_stimeout.value.status_code == 504

        scenario["mode"] = "connect_error"
        with pytest.raises(GatewayError) as exc_sconn:
            async for _ in client.stream_chat_completion(payload):
                pass
        assert exc_sconn.value.status_code == 502
    finally:
        await client.aclose()


async def test_gateway_bad_json_unredacted_and_streaming_upstream_500(tmp_path: Path) -> None:
    """Gateway rejects bad JSON/lists, supports unredacted logs, and emits SSE error on 500."""
    telemetry_path = tmp_path / "edge-telemetry.jsonl"
    mode = {"value": "ok"}

    async def handler(_request: httpx.Request) -> httpx.Response:
        if mode["value"] == "500":
            return httpx.Response(500, json={"error": {"message": "fail"}})
        return httpx.Response(
            200,
            json={
                "id": "c1",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "tamam"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            },
        )

    config = GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=False,
        api_keys=[ApiKeyPolicy(key="sk-edge", tenant="t-edge")],
        models=[ModelInfo(id="m1", tier="small", revision="r1")],
    )
    upstream = UpstreamClient(
        base_url="http://mock/v1",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(config=config, upstream_client=upstream)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        bad_json = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-edge", "Content-Type": "application/json"},
            content=b"{broken",
        )
        assert bad_json.status_code == 400
        assert bad_json.json()["error"]["code"] == "invalid_json"

        non_obj = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-edge"},
            json=[1, 2],
        )
        assert non_obj.status_code == 400
        assert non_obj.json()["error"]["code"] == "invalid_request"

        ok_resp = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-edge"},
            json={"model": "m1", "messages": [{"role": "user", "content": "Açık veri testi"}]},
        )
        assert ok_resp.status_code == 200

        mode["value"] = "500"
        sse_err = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-edge"},
            json={
                "model": "m1",
                "stream": True,
                "messages": [{"role": "user", "content": "stream fail"}],
            },
        )
        # Since Y7 an upstream error before the first SSE byte is a real HTTP error.
        assert sse_err.status_code == 502
        assert sse_err.json()["error"]["type"] == "bad_gateway_error"

    records = read_records(telemetry_path)
    assert len(records) == 2
    assert records[0].redacted is False
    assert records[0].prompt_text == "user:Açık veri testi"
    assert records[1].error == "upstream_error"
