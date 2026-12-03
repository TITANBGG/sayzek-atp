"""Phase 1 Task 1.0 Stage 6 (gateway load/performance audit) offline tests (Y1-Y6).

All tests are event-driven and use `httpx.MockTransport`; none asserts wall-clock thresholds.
"""

import json
from collections.abc import AsyncIterator
from pathlib import Path

import httpx

from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.telemetry import read_records

VALID_KEY = "sk-y-performance"
AUTH = {"Authorization": f"Bearer {VALID_KEY}"}


def _make_config(
    telemetry_path: Path,
    *,
    rpm_limit: int = 1000,
    daily_budget_usd: float = 10.0,
) -> GatewayRuntimeConfig:
    return GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        redact_payloads=True,
        api_keys=[
            ApiKeyPolicy(
                key=VALID_KEY,
                tenant="perf-tenant",
                rpm_limit=rpm_limit,
                daily_budget_usd=daily_budget_usd,
            )
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-y",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            )
        ],
    )


class _ChunkStream(httpx.AsyncByteStream):
    """Async byte stream yielding pre-split raw chunks exactly as given."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk

    async def aclose(self) -> None:
        return None


def _split_usage_sse_chunks() -> list[bytes]:
    """Build a valid SSE stream whose final `usage` event is split across two TCP chunks."""
    content_event = {
        "id": "c-y3",
        "object": "chat.completion.chunk",
        "choices": [{"index": 0, "delta": {"content": "Merhaba"}, "finish_reason": None}],
    }
    usage_event = {
        "id": "c-y3",
        "object": "chat.completion.chunk",
        "choices": [],
        "usage": {"prompt_tokens": 40, "completion_tokens": 20, "total_tokens": 60},
    }
    usage_line = f"data: {json.dumps(usage_event)}\n\n".encode()
    cut = usage_line.index(b'"usage"') + 4
    return [
        f"data: {json.dumps(content_event)}\n\n".encode(),
        usage_line[:cut],
        usage_line[cut:],
        b"data: [DONE]\n\n",
    ]


async def test_y3_split_sse_usage_event_is_counted_for_cost_and_budget(tmp_path: Path) -> None:
    """Y3: A `usage` event split across upstream chunks must still be billed and logged."""

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_ChunkStream(_split_usage_sse_chunks()),
        )

    telemetry_path = tmp_path / "y3-telemetry.jsonl"
    # 60 tokens * 1000 USD / 1M = 0.06 USD > 0.05 budget: the next request must be refused.
    config = _make_config(telemetry_path, daily_budget_usd=0.05)
    upstream = UpstreamClient(
        base_url="http://mock-upstream/v1", transport=httpx.MockTransport(handler)
    )
    app = create_app(config=config, upstream_client=upstream)
    body = {
        "model": "mock-small",
        "stream": True,
        "messages": [{"role": "user", "content": "bolunmus usage"}],
    }

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway") as client:
        first = await client.post("/v1/chat/completions", json=body, headers=AUTH)
        assert first.status_code == 200
        assert "data: [DONE]" in first.text
        second = await client.post("/v1/chat/completions", json=body, headers=AUTH)

    records = read_records(telemetry_path)
    assert records[0].tokens_in == 40
    assert records[0].tokens_out == 20
    assert records[0].cost.usd > 0.0
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "daily_budget_exceeded"
    await upstream.aclose()
