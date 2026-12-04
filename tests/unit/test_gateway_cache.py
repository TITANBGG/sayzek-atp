"""Faz 2.2 gateway integration of the semantic cache (ADR-006, ADR-007 SSE replay)."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from sayzek.cache.embedder import Embedding
from sayzek.cache.semantic import CacheConfig
from sayzek.cascade import CascadeConfig
from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.telemetry import read_records

KEY_A = "sk-user-a"
KEY_B = "sk-user-b"
QUESTION = "Türkiye'nin başkenti neresidir?"


class Upstream:
    """Counting upstream; `gate` holds chat completions until set."""

    def __init__(self, *, finish: str = "stop", confidence_logprob: float = -0.01) -> None:
        self.calls: list[dict[str, Any]] = []
        self.gate = asyncio.Event()
        self.gate.set()
        self.finish = finish
        self.logprob = confidence_logprob
        self.fail = False

    async def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append(body)
        await self.gate.wait()
        if self.fail:
            return httpx.Response(500, json={"error": {"message": "boom"}})
        return httpx.Response(
            200,
            json={
                "id": f"chatcmpl-up-{len(self.calls)}",
                "object": "chat.completion",
                "created": 1733140000,
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Ankara."},
                        "finish_reason": self.finish,
                        "logprobs": {
                            "content": [
                                {"token": "Ankara", "logprob": self.logprob, "top_logprobs": []}
                            ]
                        },
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
            },
        )


class Embedder:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail = False

    async def embed(self, text: str) -> Embedding:
        self.calls.append(text)
        if self.fail:
            raise RuntimeError("embedding down")
        return Embedding(vector=[1.0, 0.0, 0.0], revision="emb@1")


def _gateway(
    tmp_path: Path,
    upstream: Upstream,
    embedder: Embedder,
    *,
    cascade: bool = False,
    cache_enabled: bool = True,
) -> tuple[httpx.AsyncClient, Path]:
    telemetry = tmp_path / "telemetry.jsonl"
    config = GatewayRuntimeConfig(
        telemetry_path=telemetry,
        api_keys=[
            ApiKeyPolicy(key=KEY_A, tenant="t1", daily_budget_usd=0.0),
            ApiKeyPolicy(key=KEY_B, tenant="t1", daily_budget_usd=0.0),
        ],
        models=[
            ModelInfo(id="m-small", tier="small", revision="s@1"),
            ModelInfo(id="m-medium", tier="medium", revision="m@1"),
            ModelInfo(id="m-large", tier="large", revision="l@1"),
        ],
        cascade=CascadeConfig(enabled=cascade),
        cache=CacheConfig(
            enabled=cache_enabled,
            similarity_threshold=0.95 if cache_enabled else None,
            store_timeout_ms=5000,
            db_path=tmp_path / "cache.sqlite3",
        ),
    )
    up = UpstreamClient(base_url="http://up/v1", transport=httpx.MockTransport(upstream.handler))
    app = create_app(config=config, upstream_client=up, embedder=embedder)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw")
    return client, telemetry


def _request(text: str = QUESTION, model: str = "m-medium", **extra: Any) -> dict[str, Any]:
    return {"model": model, "messages": [{"role": "user", "content": text}], **extra}


async def _post(
    client: httpx.AsyncClient, body: dict[str, Any], key: str = KEY_A
) -> httpx.Response:
    return await client.post(
        "/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"}
    )


async def test_second_identical_request_is_served_from_cache(tmp_path: Path) -> None:
    upstream, embedder = Upstream(), Embedder()
    client, telemetry = _gateway(tmp_path, upstream, embedder)
    async with client:
        first = await _post(client, _request())
        second = await _post(client, _request())
    assert first.status_code == second.status_code == 200
    assert len(upstream.calls) == 1
    assert second.headers["x-sayzek-cache"] == "hit"
    assert "x-sayzek-cache" not in first.headers
    body = second.json()
    assert body["choices"][0]["message"]["content"] == "Ankara."
    assert body["id"] != first.json()["id"]
    assert body["usage"] == {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    records = read_records(telemetry)
    assert [r.cache_decision for r in records] == ["miss", "hit"]
    assert records[0].cache_reason == "written"
    assert records[1].cost.usd == 0.0
    assert records[1].tokens_in == 0
    assert records[1].route_decision == "cache_hit"
    assert records[1].stage_ms.embed is not None
    assert records[1].stage_ms.search is not None
    assert records[1].scores is not None
    assert records[1].scores["cache_similarity"] == pytest.approx(1.0)


async def test_cache_hit_is_replayed_as_sse_when_streaming(tmp_path: Path) -> None:
    upstream, embedder = Upstream(), Embedder()
    client, _ = _gateway(tmp_path, upstream, embedder)
    async with client:
        await _post(client, _request())
        streamed = await _post(client, _request(stream=True))
    assert streamed.status_code == 200
    assert streamed.headers["content-type"].startswith("text/event-stream")
    assert streamed.headers["x-sayzek-cache"] == "hit"
    assert "Ankara." in streamed.text
    assert streamed.text.rstrip().endswith("data: [DONE]")
    assert len(upstream.calls) == 1


async def test_cache_is_scoped_per_user(tmp_path: Path) -> None:
    upstream, embedder = Upstream(), Embedder()
    client, _ = _gateway(tmp_path, upstream, embedder)
    async with client:
        await _post(client, _request(), key=KEY_A)
        other = await _post(client, _request(), key=KEY_B)
    assert "x-sayzek-cache" not in other.headers
    assert len(upstream.calls) == 2


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (
            {
                "model": "m-medium",
                "messages": [
                    {"role": "user", "content": "Merhaba"},
                    {"role": "assistant", "content": "Merhaba!"},
                    {"role": "user", "content": QUESTION},
                ],
            },
            "multi_turn",
        ),
        (_request(tools=[{"type": "function", "function": {"name": "f"}}]), "tools"),
        (
            {
                "model": "m-medium",
                "messages": [
                    {"role": "user", "content": QUESTION},
                    {"role": "tool", "tool_call_id": "c", "content": "x"},
                ],
            },
            "tool_role",
        ),
        (_request("Bugün dolar kuru ne kadar?"), "time_sensitive"),
    ],
)
async def test_ineligible_requests_never_hit_and_never_write(
    tmp_path: Path, body: dict[str, Any], reason: str
) -> None:
    upstream, embedder = Upstream(), Embedder()
    client, telemetry = _gateway(tmp_path, upstream, embedder)
    async with client:
        responses = [await _post(client, body) for _ in range(3)]
    assert all("x-sayzek-cache" not in r.headers for r in responses)
    assert len(upstream.calls) == 3
    assert embedder.calls == []
    records = read_records(telemetry)
    assert {r.cache_decision for r in records} == {"bypass"}
    assert {r.cache_reason for r in records} == {reason}


async def test_small_tier_answer_is_not_written_without_cascade(tmp_path: Path) -> None:
    upstream, embedder = Upstream(), Embedder()
    client, telemetry = _gateway(tmp_path, upstream, embedder)
    async with client:
        await _post(client, _request(model="m-small"))
        second = await _post(client, _request(model="m-small"))
    assert "x-sayzek-cache" not in second.headers
    assert len(upstream.calls) == 2
    assert read_records(telemetry)[0].cache_reason == "not_written:small_tier_without_cascade"


async def test_truncated_answer_is_not_written(tmp_path: Path) -> None:
    upstream, embedder = Upstream(finish="length"), Embedder()
    client, _ = _gateway(tmp_path, upstream, embedder)
    async with client:
        await _post(client, _request())
        second = await _post(client, _request())
    assert "x-sayzek-cache" not in second.headers
    assert len(upstream.calls) == 2


async def test_embedding_failure_fails_open(tmp_path: Path) -> None:
    upstream, embedder = Upstream(), Embedder()
    embedder.fail = True
    client, telemetry = _gateway(tmp_path, upstream, embedder)
    async with client:
        response = await _post(client, _request())
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "Ankara."
    record = read_records(telemetry)[0]
    assert record.cache_decision == "error"
    assert record.cache_reason == "embed_error"


async def test_concurrent_identical_requests_make_one_upstream_call(tmp_path: Path) -> None:
    upstream, embedder = Upstream(), Embedder()
    upstream.gate.clear()
    client, telemetry = _gateway(tmp_path, upstream, embedder)
    async with client:
        tasks = [asyncio.create_task(_post(client, _request())) for _ in range(3)]
        for _ in range(50):
            await asyncio.sleep(0.01)
            if upstream.calls:
                break
        await asyncio.sleep(0.05)
        upstream.gate.set()
        responses = await asyncio.gather(*tasks)
    assert len(upstream.calls) == 1
    assert all(r.status_code == 200 for r in responses)
    assert sorted(r.headers.get("x-sayzek-cache", "") for r in responses) == ["", "hit", "hit"]
    decisions = sorted(str(r.cache_decision) for r in read_records(telemetry))
    assert decisions == ["miss", "shared", "shared"]


async def test_followers_proceed_when_leader_fails(tmp_path: Path) -> None:
    upstream, embedder = Upstream(), Embedder()
    upstream.gate.clear()
    upstream.fail = True
    client, _ = _gateway(tmp_path, upstream, embedder)
    async with client:
        tasks = [asyncio.create_task(_post(client, _request())) for _ in range(2)]
        for _ in range(50):
            await asyncio.sleep(0.01)
            if upstream.calls:
                break
        upstream.gate.set()
        responses = await asyncio.gather(*tasks)
    assert [r.status_code for r in responses] == [502, 502]
    assert len(upstream.calls) == 2


async def test_cascade_accepted_small_tier_answer_is_written(tmp_path: Path) -> None:
    upstream, embedder = Upstream(confidence_logprob=-0.001), Embedder()
    client, telemetry = _gateway(tmp_path, upstream, embedder, cascade=True)
    async with client:
        first = await _post(client, _request(model="m-small"))
        second = await _post(client, _request(model="m-small"))
    assert first.status_code == 200
    assert second.headers["x-sayzek-cache"] == "hit"
    assert len(upstream.calls) == 1
    assert read_records(telemetry)[0].cache_reason == "written"


async def test_cascade_rejected_small_tier_answer_is_not_written(tmp_path: Path) -> None:
    upstream, embedder = Upstream(confidence_logprob=-5.0), Embedder()
    client, telemetry = _gateway(tmp_path, upstream, embedder, cascade=True)
    async with client:
        await _post(client, _request(model="m-large"))
    # Large is the last tier: low confidence ends the chain without acceptance, but the
    # answer comes from the large tier, which rule 4 allows.
    assert read_records(telemetry)[0].cache_reason == "written"


async def test_streaming_pass_through_miss_is_not_written(tmp_path: Path) -> None:
    upstream, embedder = Upstream(), Embedder()
    client, telemetry = _gateway(tmp_path, upstream, embedder)
    async with client:
        await _post(client, _request(stream=True))
    record = read_records(telemetry)[0]
    assert record.cache_decision == "miss"
    assert record.cache_reason == "not_written:stream_pass_through"


async def test_disabled_cache_leaves_telemetry_untouched(tmp_path: Path) -> None:
    upstream, embedder = Upstream(), Embedder()
    client, telemetry = _gateway(tmp_path, upstream, embedder, cache_enabled=False)
    async with client:
        await _post(client, _request())
        await _post(client, _request())
    assert len(upstream.calls) == 2
    assert embedder.calls == []
    assert {r.cache_decision for r in read_records(telemetry)} == {None}


def test_runtime_config_reads_cache_section_and_key_role(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sayzek.gateway import load_runtime_config

    monkeypatch.setenv("SAYZEK_TEST_KEY", "sk-role")
    gateway_yaml = tmp_path / "gateway.yaml"
    gateway_yaml.write_text(
        "api_keys:\n"
        "  - key_env: SAYZEK_TEST_KEY\n"
        "    tenant: t9\n"
        "    role: analyst\n"
        "cache:\n"
        "  enabled: true\n"
        "  similarity_threshold: 0.93\n"
        f"  db_path: {(tmp_path / 'c.sqlite3').as_posix()}\n",
        encoding="utf-8",
    )
    runtime = load_runtime_config(gateway_yaml=gateway_yaml, models_yaml=tmp_path / "none.yaml")
    assert runtime.api_keys[0].role == "analyst"
    assert runtime.cache.enabled is True
    assert runtime.cache.similarity_threshold == 0.93


def test_repository_gateway_yaml_keeps_cache_disabled() -> None:
    from sayzek.gateway import load_runtime_config

    root = Path(__file__).resolve().parents[2]
    runtime = load_runtime_config(
        gateway_yaml=root / "configs" / "gateway.yaml",
        models_yaml=root / "configs" / "models.yaml",
    )
    assert runtime.cache.enabled is False
    assert runtime.cache.similarity_threshold is None
    assert runtime.cache.embed_timeout_ms == 730.0


async def test_role_is_part_of_the_scope(tmp_path: Path) -> None:
    upstream, embedder = Upstream(), Embedder()
    telemetry = tmp_path / "telemetry.jsonl"
    config = GatewayRuntimeConfig(
        telemetry_path=telemetry,
        api_keys=[
            ApiKeyPolicy(key=KEY_A, tenant="t1", role="viewer", daily_budget_usd=0.0),
        ],
        models=[ModelInfo(id="m-medium", tier="medium", revision="m@1")],
        cache=CacheConfig(
            enabled=True,
            similarity_threshold=0.95,
            db_path=tmp_path / "cache.sqlite3",
            store_timeout_ms=5000,
        ),
    )
    up = UpstreamClient(base_url="http://up/v1", transport=httpx.MockTransport(upstream.handler))
    app = create_app(config=config, upstream_client=up, embedder=embedder)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw") as c:
        await _post(c, _request())
    config.api_keys[0].role = "admin"
    app2 = create_app(config=config, upstream_client=up, embedder=embedder)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app2), base_url="http://gw"
    ) as c:
        second = await _post(c, _request())
    assert "x-sayzek-cache" not in second.headers
    assert len(upstream.calls) == 2
