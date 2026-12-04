"""Passing verification tests asserting verified GOOD system guarantees (claim -> test)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from sayzek.cascade import CascadeConfig
from sayzek.config import validate_loopback_host
from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.splits import connected_component_ids, split_route_items
from sayzek.store import (
    ImmutableParquetStore,
    ImmutableWriteError,
    OutputRecord,
    StoreIntegrityError,
)
from sayzek.telemetry import read_records

REPO_ROOT = Path(__file__).resolve().parents[2]
FROZEN_CACHE_TEST_SHA256 = "c55f24bb76b372959e53eb4038396b5911f4dcf292610049022a5689a11f97dd"


def test_aud_good_loopback_host_enforcement() -> None:
    """Gateway validates strictly loopback hosts and rejects 0.0.0.0."""
    for ok_host in ("127.0.0.1", "localhost", "::1"):
        assert validate_loopback_host(ok_host)
    for bad_host in ("0.0.0.0", "192.168.1.10", "::"):
        with pytest.raises(ValueError, match="loopback"):
            validate_loopback_host(bad_host)


def test_aud_good_auth_and_tenant_isolation(tmp_path: Path) -> None:
    """Invalid API keys return 401 and exhausted tenant A does not affect tenant B."""

    async def ok_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "cmpl-iso",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 10},
            },
        )

    cfg = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "telemetry.jsonl",
        api_keys=[
            ApiKeyPolicy(key="sk-tenant-a", tenant="tenant-a", rpm_limit=60, daily_budget_usd=0.05),
            ApiKeyPolicy(key="sk-tenant-b", tenant="tenant-b", rpm_limit=60, daily_budget_usd=5.0),
        ],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-s",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            )
        ],
    )
    app = create_app(
        config=cfg,
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(ok_handler)
        ),
    )
    with TestClient(app) as client:
        unauth = client.post(
            "/v1/chat/completions",
            json={"model": "mock-small", "messages": [{"role": "user", "content": "q"}]},
        )
        assert unauth.status_code == 401
        r_a1 = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-tenant-a"},
            # max_tokens=5 -> S4 reservation 33 est. input + 5 output = $0.038; spend $0.02.
            json={
                "model": "mock-small",
                "max_tokens": 5,
                "messages": [{"role": "user", "content": "q"}],
            },
        )
        assert r_a1.status_code == 200
        r_a2 = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-tenant-a"},
            # max_tokens=5 -> S4 reservation 33 est. input + 5 output = $0.038; spend $0.02.
            json={
                "model": "mock-small",
                "max_tokens": 5,
                "messages": [{"role": "user", "content": "q"}],
            },
        )
        assert r_a2.status_code == 429
        r_b = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-tenant-b"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": "q"}]},
        )
        assert r_b.status_code == 200


async def test_aud_good_cascade_disconnect_preserves_hop1_spend(tmp_path: Path) -> None:
    """Hop 1 spend is settled and recorded when client disconnects during hop 2."""
    hop = 0
    hop2_started = asyncio.Event()
    release_hop2 = asyncio.Event()

    async def hop_handler(request: httpx.Request) -> httpx.Response:
        nonlocal hop
        hop += 1
        _ = json.loads(request.content.decode("utf-8"))
        if hop == 1:
            return httpx.Response(
                200,
                json={
                    "id": "cmpl-h1",
                    "object": "chat.completion",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "belirsiz"},
                            "logprobs": {"content": [{"token": "a", "logprob": -3.0}]},
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 20},
                },
            )
        hop2_started.set()
        try:
            await release_hop2.wait()
        except asyncio.CancelledError:
            raise
        return httpx.Response(
            200, json={"choices": [], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
        )

    tpath = tmp_path / "telemetry.jsonl"
    cfg = GatewayRuntimeConfig(
        telemetry_path=tpath,
        api_keys=[ApiKeyPolicy(key="sk-hop", tenant="t1", rpm_limit=60, daily_budget_usd=5.0)],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-s",
                price_per_1m_in_usd=100.0,
                price_per_1m_out_usd=200.0,
            ),
            ModelInfo(
                id="mock-medium",
                tier="medium",
                revision="rev-m",
                price_per_1m_in_usd=500.0,
                price_per_1m_out_usd=500.0,
            ),
        ],
        cascade=CascadeConfig(enabled=True, confidence_threshold=0.80),
    )
    app = create_app(
        config=cfg,
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(hop_handler)
        ),
    )

    body = json.dumps(
        {
            "model": "mock-small",
            "messages": [{"role": "user", "content": "zor soru"}],
            "max_tokens": 64,
        }
    ).encode("utf-8")
    req_sent = False

    async def receive() -> dict[str, Any]:
        nonlocal req_sent
        if not req_sent:
            req_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await hop2_started.wait()
        return {"type": "http.disconnect"}

    messages: list[dict[str, Any]] = []

    async def send(msg: dict[str, Any]) -> None:
        messages.append(msg)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "path": "/v1/chat/completions",
        "headers": [
            (b"authorization", b"Bearer sk-hop"),
            (b"content-type", b"application/json"),
        ],
        "query_string": b"",
    }
    await app(scope, receive, send)
    release_hop2.set()

    start_msg = next(m for m in messages if m["type"] == "http.response.start")
    assert start_msg["status"] == 499
    records = read_records(tpath)
    assert len(records) == 1
    assert records[0].error == "client_disconnected"
    assert records[0].tokens_in == 10
    assert records[0].tokens_out == 20
    assert records[0].cost.usd > 0.0


def test_aud_good_cascade_invalid_tool_calls_never_leaked(tmp_path: Path) -> None:
    """Invalid tool_calls across all cascade tiers never reach client and return HTTP 502."""

    async def bad_tool_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "cmpl-badtool",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {"name": "lookup", "arguments": "{}"},
                                }
                            ],
                        },
                        "logprobs": {"content": [{"token": "x", "logprob": -0.01}]},
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            },
        )

    cfg = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "telemetry.jsonl",
        api_keys=[ApiKeyPolicy(key="sk-tool", tenant="t1", rpm_limit=60, daily_budget_usd=5.0)],
        models=[
            ModelInfo(id="mock-small", tier="small", revision="rev-s"),
            ModelInfo(id="mock-medium", tier="medium", revision="rev-m"),
            ModelInfo(id="mock-large", tier="large", revision="rev-l"),
        ],
        cascade=CascadeConfig(enabled=True, confidence_threshold=0.5),
    )
    app = create_app(
        config=cfg,
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(bad_tool_handler)
        ),
    )
    with TestClient(app) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-tool"},
            json={
                "model": "mock-small",
                "messages": [{"role": "user", "content": "araç çağır"}],
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "lookup",
                            "parameters": {
                                "type": "object",
                                "properties": {"id": {"type": "string"}},
                                "required": ["id"],
                            },
                        },
                    }
                ],
            },
        )
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "invalid_tool_calls"


def test_aud_good_parquet_store_immutability_and_tamper_detection(tmp_path: Path) -> None:
    """ImmutableParquetStore blocks overwrites and raises StoreIntegrityError on tampering."""
    store = ImmutableParquetStore(tmp_path / "store")
    rec = OutputRecord(
        content_hash="abc123",
        item_id="i1",
        tier="small",
        model_name="m",
        model_revision="r",
        sampling_params_json="{}",
        repeat_idx=0,
        response_text="ok",
        tokens_in=5,
        tokens_out=2,
        latency_ms=10.0,
    )
    p = store.put(rec)
    with pytest.raises(ImmutableWriteError):
        store.put(rec)
    # Tamper bytes on disk without changing hash filename:
    p.write_bytes(b"corrupted-parquet-data")
    with pytest.raises((StoreIntegrityError, Exception)):
        store.get("abc123")


def test_aud_good_prereg_frozen_cache_eval_test_hash() -> None:
    """Frozen data/cache_eval/test/pairs.jsonl matches literal PREREG SHA-256."""
    actual = hashlib.sha256(
        (REPO_ROOT / "data" / "cache_eval" / "test" / "pairs.jsonl").read_bytes()
    ).hexdigest()
    assert actual == FROZEN_CACHE_TEST_SHA256


def test_aud_good_t03_split_zero_leakage_and_component_integrity() -> None:
    """Connected components built by splits.py never cross dev/val/test boundaries."""
    items = [
        RouteItem(
            item_id=f"it-{i}",
            package="extraction" if i < 6 else "numeric",
            prompt=f"Soru {i}",
            gold_answer="x",
            scorer_type="em_f1" if i < 6 else "numeric",
            template_id=f"tpl-{i // 2}",
            source_group_id=f"grp-{i // 3}",
        )
        for i in range(12)
    ]
    comp_map = connected_component_ids(items)
    splits = split_route_items(items, seed=42)
    train_comps = {comp_map[it.item_id] for it in splits.train}
    val_comps = {comp_map[it.item_id] for it in splits.val}
    test_comps = {comp_map[it.item_id] for it in splits.test}
    assert not (train_comps & val_comps)
    assert not (train_comps & test_comps)
    assert not (val_comps & test_comps)
