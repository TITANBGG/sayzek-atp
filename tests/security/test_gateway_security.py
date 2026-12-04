"""Security tests for gateway authentication, rate limits, budgets, and redaction."""

from pathlib import Path

import httpx
from tests.fixtures.mock_provider import MockProviderState, build_mock_transport

from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)

SECRET_PROMPT = "TCKN 12345678901 cok gizli kullanici metni"
VALID_KEY = "sk-sec-valid"


def _make_sec_client(
    tmp_path: Path,
    *,
    rpm_limit: int = 10,
    daily_budget_usd: float = 10.0,
    price_per_1m_in: float = 0.0,
    price_per_1m_out: float = 0.0,
) -> tuple[httpx.AsyncClient, Path]:
    telemetry_path = tmp_path / "sec-telemetry.jsonl"
    config = GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=True,
        api_keys=[
            ApiKeyPolicy(
                key=VALID_KEY,
                tenant="sec-tenant",
                rpm_limit=rpm_limit,
                daily_budget_usd=daily_budget_usd,
            )
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-sec",
                price_per_1m_in_usd=price_per_1m_in,
                price_per_1m_out_usd=price_per_1m_out,
            )
        ],
    )
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1",
        transport=build_mock_transport(MockProviderState()),
    )
    app = create_app(config=config, upstream_client=upstream)
    return (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver"),
        telemetry_path,
    )


async def test_missing_or_invalid_api_key_returns_401(tmp_path: Path) -> None:
    """Unauthenticated requests receive OpenAI 401 authentication_error."""
    client, _ = _make_sec_client(tmp_path)
    async with client:
        no_auth = await client.post(
            "/v1/chat/completions",
            json={"model": "mock-small", "messages": [{"role": "user", "content": "merhaba"}]},
        )
        bad_auth = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-wrong"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": "merhaba"}]},
        )
    assert no_auth.status_code == 401
    assert no_auth.json()["error"]["type"] == "authentication_error"
    assert bad_auth.status_code == 401
    assert bad_auth.json()["error"]["type"] == "authentication_error"


async def test_rate_limit_enforced_with_429(tmp_path: Path) -> None:
    """Requests exceeding per-key RPM receive OpenAI 429 rate_limit_error."""
    client, _ = _make_sec_client(tmp_path, rpm_limit=2)
    headers = {"Authorization": f"Bearer {VALID_KEY}"}
    payload = {"model": "mock-small", "messages": [{"role": "user", "content": "test"}]}
    async with client:
        r1 = await client.post("/v1/chat/completions", headers=headers, json=payload)
        r2 = await client.post("/v1/chat/completions", headers=headers, json=payload)
        r3 = await client.post("/v1/chat/completions", headers=headers, json=payload)
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert r3.json()["error"]["type"] == "rate_limit_error"


async def test_daily_budget_exceeded_returns_429(tmp_path: Path) -> None:
    """Once daily spend reaches daily_budget_usd, subsequent requests get 429."""
    # Mock response returns 15 prompt + 8 completion tokens.
    # At $1000/1M tokens, 23 tokens = $0.023; $0.023 + $0.042 reservation > $0.05 budget.
    client, _ = _make_sec_client(
        tmp_path,
        rpm_limit=50,
        daily_budget_usd=0.05,
        price_per_1m_in=1000.0,
        price_per_1m_out=1000.0,
    )
    headers = {"Authorization": f"Bearer {VALID_KEY}"}
    # max_tokens=4 -> S4 reservation 38 est. input + 4 output tokens = $0.042 <= $0.05
    # (Faz 1.6 estimate: ceil(chars/2) + 16); after $0.023 spend the next reservation
    # no longer fits.
    payload = {
        "model": "mock-small",
        "max_tokens": 4,
        "messages": [{"role": "user", "content": "bütçe testi"}],
    }
    async with client:
        first = await client.post("/v1/chat/completions", headers=headers, json=payload)
        second = await client.post("/v1/chat/completions", headers=headers, json=payload)
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "daily_budget_exceeded"


async def test_default_redaction_excludes_raw_text_from_telemetry(tmp_path: Path) -> None:
    """With default redact_payloads=True, raw prompt text never lands in telemetry.jsonl."""
    client, telemetry_path = _make_sec_client(tmp_path)
    async with client:
        resp = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {VALID_KEY}"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": SECRET_PROMPT}]},
        )
    assert resp.status_code == 200
    raw_telemetry = telemetry_path.read_text(encoding="utf-8")
    assert SECRET_PROMPT not in raw_telemetry
    assert "TCKN 12345678901" not in raw_telemetry
    assert "prompt_sha256" in raw_telemetry
