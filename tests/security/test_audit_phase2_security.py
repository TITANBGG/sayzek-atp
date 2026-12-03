"""Phase 1 Task 1.0 Stage 2 (Security Audit) offline verification and regression tests."""

from pathlib import Path

import httpx
import pytest
from tests.fixtures.mock_provider import MockProviderState, build_mock_transport

from sayzek.gateway import (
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
