"""Faz 2.2 semantic cache core: embedding client, lookup/offer, write policy, fail-open,
single-flight (ADR-003, ADR-006)."""

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from sayzek.cache.embedder import Embedding, UpstreamEmbedder, extract_embedding_usage
from sayzek.cache.semantic import (
    TTL_SECONDS,
    CacheConfig,
    SemanticCache,
    write_decision,
)
from sayzek.cache.store import VectorStore
from sayzek.gateway import GatewayError, UpstreamClient


class FakeEmbedder:
    """Deterministic embedder: known texts map to fixed vectors, others to a default."""

    def __init__(self, vectors: dict[str, list[float]] | None = None) -> None:
        self.vectors = vectors or {}
        self.calls: list[str] = []

    async def embed(self, text: str) -> Embedding:
        self.calls.append(text)
        return Embedding(vector=self.vectors.get(text, [1.0, 0.0, 0.0]), revision="emb@1")


class FailingEmbedder:
    async def embed(self, text: str) -> Embedding:
        raise RuntimeError("embedding backend crashed")


class SlowEmbedder:
    async def embed(self, text: str) -> Embedding:
        await asyncio.sleep(5)
        return Embedding(vector=[1.0], revision="emb@1")


class BrokenStore(VectorStore):
    def search(self, **_: Any) -> None:  # type: ignore[override]
        raise OSError("disk gone")

    def put(self, **_: Any) -> int:  # type: ignore[override]
        raise OSError("disk gone")


def _answer(content: str = "Ankara.", *, finish: str = "stop", **message: Any) -> dict[str, Any]:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content, **message},
                "finish_reason": finish,
            }
        ],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2},
    }


def _body(text: str = "Türkiye'nin başkenti neresidir?", **extra: Any) -> dict[str, Any]:
    return {"model": "qwen", "messages": [{"role": "user", "content": text}], **extra}


def _config(**overrides: Any) -> CacheConfig:
    base: dict[str, Any] = {
        "enabled": True,
        "similarity_threshold": 0.9,
        "embed_timeout_ms": 200,
        "store_timeout_ms": 5000,
    }
    base.update(overrides)
    return CacheConfig(**base)


def _cache(tmp_path: Path, embedder: Any = None, store: VectorStore | None = None) -> SemanticCache:
    return SemanticCache(
        config=_config(),
        store=store or VectorStore(tmp_path / "c.sqlite3", policy_version=1),
        embedder=embedder or FakeEmbedder(),
    )


def _prepare(cache: SemanticCache, body: dict[str, Any] | None = None, **kw: Any) -> Any:
    args: dict[str, Any] = {
        "tenant": "t1",
        "user_hash": "u1",
        "role": "default",
        "model_id": "qwen",
        "model_revision": "rev-1",
    }
    args.update(kw)
    return cache.prepare(body or _body(), **args)


# --- configuration -----------------------------------------------------------------------------


def test_enabled_cache_requires_threshold_chosen_on_dev() -> None:
    with pytest.raises(ValidationError, match="similarity_threshold"):
        CacheConfig(enabled=True)
    assert CacheConfig().enabled is False


def test_ttl_table_matches_adr_006() -> None:
    assert TTL_SECONDS == {"genel": 30 * 86400.0, "belge_bagli": 7 * 86400.0}


# --- embedding client --------------------------------------------------------------------------


async def test_upstream_embedder_returns_vector_and_routed_revision() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/embeddings"
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "data": [{"embedding": [0.1, 0.2]}],
                "model": "qwen3-embedding-8b",
                "usage": {"evren": {"routed_model": "qwen/qwen3-embedding-8b"}},
            },
        )

    upstream = UpstreamClient(base_url="http://up/v1", transport=httpx.MockTransport(handler))
    embedder = UpstreamEmbedder(upstream, model="qwen3-embedding-8b")
    result = await embedder.embed("merhaba")
    assert result.vector == [0.1, 0.2]
    assert result.revision == "qwen3-embedding-8b@qwen/qwen3-embedding-8b"
    assert seen == [{"model": "qwen3-embedding-8b", "input": "merhaba"}]
    await upstream.aclose()


async def test_upstream_embedder_falls_back_to_response_model_revision() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"embedding": [1.0]}], "model": "m-x"})

    upstream = UpstreamClient(base_url="http://up/v1", transport=httpx.MockTransport(handler))
    result = await UpstreamEmbedder(upstream, model="m").embed("x")
    assert result.revision == "m@m-x"
    await upstream.aclose()


@pytest.mark.parametrize(
    ("raw", "credits"),
    [("0.0001", 0.0001), (0.0001, 0.0001), ("x", 0.0), ("nan", 0.0), (True, 0.0), (None, 0.0)],
)
def test_embedding_credits_are_read_as_text_too(raw: object, credits: float) -> None:
    """EVREN sends the charge as a string; it used to be logged as zero."""
    body = {"usage": {"prompt_tokens": 4, "evren": {"credits_charged_cr": raw}}}
    assert extract_embedding_usage(body) == (4, 4, credits)


async def test_upstream_embedder_logs_usage_and_handles_missing_usage(
    caplog: pytest.LogCaptureFixture,
) -> None:
    responses = [
        {
            "data": [{"embedding": [0.1, 0.2]}],
            "model": "qwen3-embedding-8b",
            "usage": {
                "prompt_tokens": 17,
                "total_tokens": 17,
                "evren": {
                    "routed_model": "qwen/qwen3-embedding-8b",
                    "credits_charged_cr": 0.000123,
                },
            },
        },
        {
            "data": [{"embedding": [0.3, 0.4]}],
            "model": "qwen3-embedding-8b",
            "usage": {"prompt_tokens": 9, "evren": {"credits_charged_cr": True}},
        },
        {
            "data": [{"embedding": [0.5, 0.6]}],
            "model": "qwen3-embedding-8b",
        },
    ]

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=responses.pop(0))

    upstream = UpstreamClient(base_url="http://up/v1", transport=httpx.MockTransport(handler))
    embedder = UpstreamEmbedder(upstream, model="qwen3-embedding-8b")
    with caplog.at_level(logging.INFO, logger="sayzek.cache.embedder"):
        await embedder.embed("bir")
        await embedder.embed("iki")
        await embedder.embed("uc")
    await upstream.aclose()

    usage_logs = [
        rec.getMessage() for rec in caplog.records if "embedding_usage" in rec.getMessage()
    ]
    assert len(usage_logs) == 3
    assert (
        "model=qwen3-embedding-8b revision=qwen3-embedding-8b@qwen/qwen3-embedding-8b "
        "prompt_tokens=17 total_tokens=17 credits_cr=0.000123"
    ) in usage_logs[0]
    assert "prompt_tokens=9 total_tokens=9 credits_cr=0.000000" in usage_logs[1]
    assert "prompt_tokens=0 total_tokens=0 credits_cr=0.000000" in usage_logs[2]


@pytest.mark.parametrize(
    "payload",
    [
        {"data": []},
        {"data": [{"embedding": "x"}]},
        {"data": [{"embedding": [1.0, "a"]}]},
        {"data": [{"embedding": [True]}]},
        {"data": [{"embedding": [float("nan")]}]},
    ],
)
async def test_upstream_embedder_rejects_malformed_payload(payload: dict[str, Any]) -> None:
    upstream = UpstreamClient(
        base_url="http://up/v1",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                content=json.dumps(payload).encode(),
                headers={"content-type": "application/json"},
            )
        ),
    )
    with pytest.raises(ValueError, match="embedding"):
        await UpstreamEmbedder(upstream, model="m").embed("x")
    await upstream.aclose()


async def test_upstream_embeddings_maps_http_errors() -> None:
    upstream = UpstreamClient(
        base_url="http://up/v1",
        transport=httpx.MockTransport(lambda _: httpx.Response(503)),
    )
    with pytest.raises(GatewayError) as excinfo:
        await upstream.embeddings({"model": "m", "input": "x"})
    assert excinfo.value.code == "upstream_overloaded"
    await upstream.aclose()


# --- write policy (ADR-006 rule 4) --------------------------------------------------------------


@pytest.mark.parametrize(
    ("response", "tier", "accepted", "reason"),
    [
        (_answer(), "medium", False, None),
        (_answer(), "large", False, None),
        (_answer(), "small", True, None),
        (_answer(), "small", False, "small_tier_without_cascade"),
        (_answer(finish="length"), "large", False, "finish_reason"),
        (_answer(tool_calls=[{"id": "c"}]), "large", False, "tool_calls"),
        (_answer(""), "large", False, "empty_content"),
        ({"choices": []}, "large", False, "choices"),
        ({"choices": [_answer()["choices"][0]] * 2}, "large", False, "choices"),
        ({"choices": ["x"]}, "large", False, "choices"),
    ],
)
def test_write_decision(
    response: dict[str, Any], tier: str, accepted: bool, reason: str | None
) -> None:
    assert write_decision(response, tier=tier, cascade_accepted=accepted) == reason


# --- lookup / offer ----------------------------------------------------------------------------


async def test_ineligible_request_is_bypassed_without_embedding(tmp_path: Path) -> None:
    embedder = FakeEmbedder()
    cache = _cache(tmp_path, embedder)
    request = _prepare(cache, _body(tools=[{"type": "function"}]))
    assert not request.eligible
    assert request.bypass_reason == "tools"
    assert embedder.calls == []


async def test_miss_then_write_then_hit(tmp_path: Path) -> None:
    cache = _cache(tmp_path)
    request = _prepare(cache)
    first = await cache.lookup(request)
    assert first.decision == "miss"
    assert first.embed_ms is not None and first.search_ms is not None
    written = await cache.offer(
        request,
        first,
        _answer(),
        tier="large",
        cascade_accepted=False,
        request_id="req-1",
        model_id="qwen",
        model_revision="rev-1",
    )
    assert written is None
    second = await cache.lookup(_prepare(cache))
    assert second.decision == "hit"
    assert second.entry is not None
    assert second.entry.response_json == _answer()
    assert second.entry.source_request_id == "req-1"


async def test_question_is_normalized_before_embedding(tmp_path: Path) -> None:
    embedder = FakeEmbedder()
    cache = _cache(tmp_path, embedder)
    await cache.lookup(_prepare(cache, _body("  İSTANBUL   nerede?  ")))
    assert embedder.calls == ["istanbul nerede?"]


async def test_scope_isolates_users(tmp_path: Path) -> None:
    cache = _cache(tmp_path)
    request = _prepare(cache, user_hash="user-a")
    lookup = await cache.lookup(request)
    await cache.offer(
        request,
        lookup,
        _answer(),
        tier="large",
        cascade_accepted=False,
        request_id="req-a",
        model_id="qwen",
        model_revision="rev-1",
    )
    other = await cache.lookup(_prepare(cache, user_hash="user-b"))
    assert other.decision == "miss"


async def test_unwritable_response_is_not_stored(tmp_path: Path) -> None:
    store = VectorStore(tmp_path / "c.sqlite3", policy_version=1)
    cache = _cache(tmp_path, store=store)
    request = _prepare(cache)
    lookup = await cache.lookup(request)
    reason = await cache.offer(
        request,
        lookup,
        _answer(finish="length"),
        tier="large",
        cascade_accepted=False,
        request_id="r",
        model_id="qwen",
        model_revision="rev-1",
    )
    assert reason == "finish_reason"
    assert store.count() == 0


async def test_offer_without_lookup_vector_is_not_stored(tmp_path: Path) -> None:
    store = VectorStore(tmp_path / "c.sqlite3", policy_version=1)
    cache = _cache(tmp_path, FailingEmbedder(), store=store)
    request = _prepare(cache)
    lookup = await cache.lookup(request)
    reason = await cache.offer(
        request,
        lookup,
        _answer(),
        tier="large",
        cascade_accepted=False,
        request_id="r",
        model_id="qwen",
        model_revision="rev-1",
    )
    assert reason == "no_vector"
    assert store.count() == 0


async def test_offer_for_ineligible_request_is_refused(tmp_path: Path) -> None:
    cache = _cache(tmp_path)
    request = _prepare(cache, _body(tools=[{"type": "function"}]))
    lookup = await cache.lookup(request)
    assert lookup.decision == "bypass"
    assert lookup.reason == "tools"
    reason = await cache.offer(
        request,
        lookup,
        _answer(),
        tier="large",
        cascade_accepted=False,
        request_id="r",
        model_id="qwen",
        model_revision="rev-1",
    )
    assert reason == "ineligible"


# --- fail-open ---------------------------------------------------------------------------------


async def test_embedding_crash_fails_open(tmp_path: Path) -> None:
    cache = _cache(tmp_path, FailingEmbedder())
    result = await cache.lookup(_prepare(cache))
    assert result.decision == "error"
    assert result.reason == "embed_error"
    assert result.entry is None


async def test_embedding_timeout_fails_open(tmp_path: Path) -> None:
    cache = _cache(tmp_path, SlowEmbedder())
    result = await asyncio.wait_for(cache.lookup(_prepare(cache)), timeout=2.0)
    assert result.decision == "error"
    assert result.reason == "embed_timeout"


async def test_search_crash_fails_open(tmp_path: Path) -> None:
    store = BrokenStore(tmp_path / "c.sqlite3", policy_version=1)
    cache = _cache(tmp_path, store=store)
    result = await cache.lookup(_prepare(cache))
    assert result.decision == "error"
    assert result.reason == "search_error"


async def test_write_crash_fails_open(tmp_path: Path) -> None:
    good = _cache(tmp_path)
    request = _prepare(good)
    lookup = await good.lookup(request)
    broken = _cache(tmp_path, store=BrokenStore(tmp_path / "b.sqlite3", policy_version=1))
    reason = await broken.offer(
        request,
        lookup,
        _answer(),
        tier="large",
        cascade_accepted=False,
        request_id="r",
        model_id="qwen",
        model_revision="rev-1",
    )
    assert reason == "write_error"


def test_prepare_crash_fails_open(tmp_path: Path) -> None:
    cache = _cache(tmp_path)
    request = _prepare(cache, {"messages": [{"role": "user", "content": "x"}], "bad": {1}})
    assert not request.eligible
    assert request.bypass_reason == "cache_error"


# --- single-flight -----------------------------------------------------------------------------


async def test_concurrent_identical_requests_share_leader_answer(tmp_path: Path) -> None:
    cache = _cache(tmp_path)
    request = _prepare(cache)
    release = asyncio.Event()
    roles: list[str] = []

    async def leader() -> None:
        async with cache.flight(request) as flight:
            roles.append("leader" if flight.leader else "follower")
            await release.wait()
            flight.publish(_answer("Ankara."))

    async def follower() -> dict[str, Any] | None:
        await asyncio.sleep(0)
        async with cache.flight(_prepare(cache)) as flight:
            roles.append("leader" if flight.leader else "follower")
            return flight.shared

    leader_task = asyncio.create_task(leader())
    follower_task = asyncio.create_task(follower())
    await asyncio.sleep(0.01)
    assert not follower_task.done()
    release.set()
    await leader_task
    assert await follower_task == _answer("Ankara.")
    assert roles == ["leader", "follower"]


async def test_follower_proceeds_alone_when_leader_publishes_nothing(tmp_path: Path) -> None:
    cache = _cache(tmp_path)
    request = _prepare(cache)
    started = asyncio.Event()

    async def leader() -> None:
        async with cache.flight(request):
            started.set()
            await asyncio.sleep(0.01)
            raise RuntimeError("upstream failed")

    leader_task = asyncio.create_task(leader())
    await started.wait()
    async with cache.flight(_prepare(cache)) as flight:
        assert not flight.leader
        assert flight.shared is None
    with pytest.raises(RuntimeError):
        await leader_task


async def test_flight_is_released_after_leader_finishes(tmp_path: Path) -> None:
    cache = _cache(tmp_path)
    async with cache.flight(_prepare(cache)) as first:
        assert first.leader
    async with cache.flight(_prepare(cache)) as second:
        assert second.leader


async def test_different_questions_do_not_merge(tmp_path: Path) -> None:
    cache = _cache(tmp_path)
    first = _prepare(cache, _body("Ankara nerede?"))
    second = _prepare(cache, _body("İzmir nerede?"))
    async with cache.flight(first) as a, cache.flight(second) as b:
        assert a.leader and b.leader


async def test_cancelled_follower_does_not_disturb_leader(tmp_path: Path) -> None:
    cache = _cache(tmp_path)
    request = _prepare(cache)
    release = asyncio.Event()
    results: list[dict[str, Any] | None] = []

    async def leader() -> None:
        async with cache.flight(request) as flight:
            await release.wait()
            flight.publish(_answer())

    async def follower() -> None:
        async with cache.flight(_prepare(cache)) as flight:
            results.append(flight.shared)

    leader_task = asyncio.create_task(leader())
    await asyncio.sleep(0)
    cancelled = asyncio.create_task(follower())
    survivor = asyncio.create_task(follower())
    await asyncio.sleep(0.01)
    cancelled.cancel()
    release.set()
    await leader_task
    await survivor
    assert results == [_answer()]
    with pytest.raises(asyncio.CancelledError):
        await cancelled


async def test_ineligible_request_never_joins_a_flight(tmp_path: Path) -> None:
    cache = _cache(tmp_path)
    request = _prepare(cache, _body(tools=[{"type": "function"}]))
    async with cache.flight(request) as a, cache.flight(request) as b:
        assert a.leader and b.leader


class SlowStore(VectorStore):
    def search(self, **_: Any) -> None:  # type: ignore[override]
        import time

        time.sleep(0.3)


def test_cache_refuses_config_without_threshold(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="similarity_threshold"):
        SemanticCache(
            config=CacheConfig(),
            store=VectorStore(tmp_path / "c.sqlite3", policy_version=1),
            embedder=FakeEmbedder(),
        )


async def test_search_timeout_fails_open(tmp_path: Path) -> None:
    store = SlowStore(tmp_path / "c.sqlite3", policy_version=1)
    cache = SemanticCache(config=_config(store_timeout_ms=20), store=store, embedder=FakeEmbedder())
    result = await cache.lookup(_prepare(cache))
    assert result.decision == "error"
    assert result.reason == "search_timeout"
