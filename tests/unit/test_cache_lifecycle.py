"""Faz 2.3 (T01 code): one automated test per ADR-006 lifecycle rule L1-L9.

Test names are fixed in the ADR-006 lifecycle table; `test_every_adr_006_rule_has_its_test`
keeps the table and this module in sync.
"""

import re
import sqlite3
from pathlib import Path
from typing import Any

import httpx
import pytest
from tests.unit.test_gateway_cache import KEY_A, KEY_B, Embedder, Upstream, _post, _request

from sayzek.cache.embedder import Embedding
from sayzek.cache.semantic import CacheConfig, SemanticCache
from sayzek.cache.store import VectorStore
from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.telemetry import hash_text, read_records

REPO_ROOT = Path(__file__).resolve().parents[2]
ADR_006 = REPO_ROOT / "docs" / "adr" / "0006-cache-key-eligibility-lifecycle.md"


class _Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


class _VectorEmbedder:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def embed(self, text: str) -> Embedding:
        self.calls.append(text)
        return Embedding(vector=[1.0, 0.0], revision="emb@1")


def _put(store: VectorStore, **overrides: Any) -> int:
    fields: dict[str, Any] = {
        "scope_key": "scope-a",
        "question": "soru",
        "vector": [1.0, 0.0],
        "embedding_revision": "emb@1",
        "response_json": {"id": "r"},
        "category": "genel",
        "ttl_s": 3600.0,
        "source_request_id": "req-1",
        "model_id": "qwen",
        "model_revision": "rev-1",
        "tenant": "t1",
        "user_hash": "u1",
        "role": "default",
    }
    fields.update(overrides)
    return store.put(**fields)


def _search(store: VectorStore, scope: str = "scope-a", vector: list[float] | None = None) -> Any:
    return store.search(
        scope_key=scope,
        vector=vector or [1.0, 0.0],
        embedding_revision="emb@1",
        threshold=0.9,
    )


def _answer(finish: str = "stop") -> dict[str, Any]:
    return {
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "Ankara."},
                "finish_reason": finish,
            }
        ]
    }


def _semantic(tmp_path: Path, embedder: Any = None) -> tuple[SemanticCache, VectorStore]:
    store = VectorStore(tmp_path / "c.sqlite3", policy_version=1)
    cache = SemanticCache(
        config=CacheConfig(enabled=True, similarity_threshold=0.9, store_timeout_ms=5000),
        store=store,
        embedder=embedder or _VectorEmbedder(),
    )
    return cache, store


def _prepare(cache: SemanticCache, body: dict[str, Any]) -> Any:
    return cache.prepare(
        body,
        tenant="t1",
        user_hash="u1",
        role="default",
        model_id="qwen",
        model_revision="rev-1",
    )


async def _write(cache: SemanticCache, body: dict[str, Any], finish: str = "stop") -> str | None:
    request = _prepare(cache, body)
    lookup = await cache.lookup(request)
    return await cache.offer(
        request,
        lookup,
        _answer(finish),
        tier="large",
        cascade_accepted=False,
        request_id="req-w",
        model_id="qwen",
        model_revision="rev-1",
    )


def _gateway(
    tmp_path: Path,
    upstream: Upstream,
    *,
    revision: str = "m@1",
    role_a: str = "default",
    max_entries: int = 1000,
) -> httpx.AsyncClient:
    config = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "telemetry.jsonl",
        api_keys=[
            ApiKeyPolicy(key=KEY_A, tenant="t1", role=role_a, daily_budget_usd=0.0),
            ApiKeyPolicy(key=KEY_B, tenant="t1", daily_budget_usd=0.0),
        ],
        models=[ModelInfo(id="m-medium", tier="medium", revision=revision)],
        cache=CacheConfig(
            enabled=True,
            similarity_threshold=0.95,
            store_timeout_ms=5000,
            db_path=tmp_path / "cache.sqlite3",
            max_entries=max_entries,
        ),
    )
    up = UpstreamClient(base_url="http://up/v1", transport=httpx.MockTransport(upstream.handler))
    app = create_app(config=config, upstream_client=up, embedder=Embedder())
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw")


def _rows(tmp_path: Path) -> list[tuple[str, str]]:
    with sqlite3.connect(tmp_path / "cache.sqlite3") as conn:
        return [
            (str(r[0]), str(r[1]))
            for r in conn.execute("SELECT user_hash, model_revision FROM cache_entries")
        ]


# --- L1 ----------------------------------------------------------------------------------------


def test_ttl_expired_entry_is_not_served(tmp_path: Path) -> None:
    """L1: an expired entry is never a hit and is evicted."""
    clock = _Clock()
    store = VectorStore(tmp_path / "c.sqlite3", policy_version=1, clock=clock)
    _put(store, ttl_s=10.0)
    _put(store, ttl_s=1000.0, scope_key="scope-b")
    clock.now += 11.0
    assert _search(store) is None
    assert store.evict_expired() == 1
    assert store.count() == 1
    _put(store, ttl_s=5.0, scope_key="scope-c")
    clock.now += 6.0
    _put(store, scope_key="scope-d")
    assert store.count() == 2, "put evicts expired entries"


# --- L2 ----------------------------------------------------------------------------------------


async def test_time_sensitive_request_bypasses_cache(tmp_path: Path) -> None:
    """L2: no read and no write; telemetry reason `time_sensitive`."""
    upstream = Upstream()
    async with _gateway(tmp_path, upstream) as client:
        for _ in range(2):
            response = await _post(client, _request("Bugün dolar kuru ne kadar?"))
            assert "x-sayzek-cache" not in response.headers
    assert len(upstream.calls) == 2
    assert _rows(tmp_path) == []
    records = read_records(tmp_path / "telemetry.jsonl")
    assert {(r.cache_decision, r.cache_reason) for r in records} == {("bypass", "time_sensitive")}


# --- L3 ----------------------------------------------------------------------------------------


async def test_model_revision_change_invalidates_entries(tmp_path: Path) -> None:
    """L3 (Hard Gate 8): entries answered by a revision no longer registered are deleted."""
    upstream = Upstream()
    async with _gateway(tmp_path, upstream, revision="m@1") as client:
        await _post(client, _request())
    assert _rows(tmp_path) == [(hash_text(KEY_A), "m@1")]
    async with _gateway(tmp_path, upstream, revision="m@2") as client:
        assert _rows(tmp_path) == []
        response = await _post(client, _request())
    assert "x-sayzek-cache" not in response.headers
    assert len(upstream.calls) == 2


def test_purge_model_revisions_keeps_registered_revisions(tmp_path: Path) -> None:
    store = VectorStore(tmp_path / "c.sqlite3", policy_version=1)
    _put(store, model_revision="rev-1")
    _put(store, model_revision="rev-2")
    assert store.purge_model_revisions({"rev-2"}) == 1
    assert store.count() == 1


# --- L4 ----------------------------------------------------------------------------------------


async def test_changed_system_prompt_or_document_misses(tmp_path: Path) -> None:
    """L4: a changed system prompt or document changes the key, so the old entry never matches."""
    cache, _ = _semantic(tmp_path)

    def body(system: str, document: str) -> dict[str, Any]:
        return {
            "model": "qwen",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": f"{document}\n\nDepozito kaç aylık?"},
            ],
        }

    assert await _write(cache, body("Kısa yanıt ver.", "Depozito iki aydır.")) is None
    same = await cache.lookup(_prepare(cache, body("Kısa yanıt ver.", "Depozito iki aydır.")))
    assert same.decision == "hit"
    new_prompt = await cache.lookup(_prepare(cache, body("Uzun yanıt ver.", "Depozito iki aydır.")))
    assert new_prompt.decision == "miss"
    new_document = await cache.lookup(
        _prepare(cache, body("Kısa yanıt ver.", "Depozito üç aydır."))
    )
    assert new_document.decision == "miss"


# --- L5 ----------------------------------------------------------------------------------------


async def test_role_change_purges_user_entries(tmp_path: Path) -> None:
    """L5: when a key's configured role changes, all of that user's entries are deleted."""
    upstream = Upstream()
    async with _gateway(tmp_path, upstream, role_a="viewer") as client:
        await _post(client, _request(), key=KEY_A)
        await _post(client, _request(), key=KEY_B)
    assert len(_rows(tmp_path)) == 2
    async with _gateway(tmp_path, upstream, role_a="admin") as client:
        assert _rows(tmp_path) == [(hash_text(KEY_B), "m@1")]
        response = await _post(client, _request(), key=KEY_A)
    assert "x-sayzek-cache" not in response.headers


def test_purge_role_changes_only_touches_changed_users(tmp_path: Path) -> None:
    store = VectorStore(tmp_path / "c.sqlite3", policy_version=1)
    _put(store, user_hash="u1", role="viewer")
    _put(store, user_hash="u2", role="viewer")
    _put(store, user_hash="u3", role="viewer", tenant="t2")
    removed = store.purge_role_changes({("t1", "u1"): "admin", ("t1", "u2"): "viewer"})
    assert removed == 1
    assert store.count() == 2


# --- L6 ----------------------------------------------------------------------------------------


def test_lru_eviction_at_capacity(tmp_path: Path) -> None:
    """L6: above `max_entries` the least recently accessed entries are evicted."""
    clock = _Clock()
    store = VectorStore(tmp_path / "c.sqlite3", policy_version=1, clock=clock, max_entries=2)
    _put(store, scope_key="a")
    clock.now += 1
    _put(store, scope_key="b")
    clock.now += 1
    assert _search(store, scope="a") is not None
    clock.now += 1
    _put(store, scope_key="c")
    assert store.count() == 2
    assert _search(store, scope="a") is not None
    assert _search(store, scope="b") is None
    assert _search(store, scope="c") is not None


def test_max_entries_must_be_positive(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="max_entries"):
        VectorStore(tmp_path / "c.sqlite3", policy_version=1, max_entries=0)


# --- L7 ----------------------------------------------------------------------------------------


def test_false_hit_purges_entry_and_siblings(tmp_path: Path) -> None:
    """L7: a reported false hit deletes the entry and every entry from the same source request."""
    store = VectorStore(tmp_path / "c.sqlite3", policy_version=1)
    bad = _put(store, source_request_id="req-1")
    _put(store, source_request_id="req-1", scope_key="scope-b")
    _put(store, source_request_id="req-2", scope_key="scope-c")
    assert store.purge_false_hit(bad) == 2
    assert store.count() == 1
    assert store.purge_false_hit(bad) == 0


async def test_cache_hit_telemetry_names_the_entry(tmp_path: Path) -> None:
    """L7 needs the served entry id: hit telemetry carries it in `cache_reason`."""
    upstream = Upstream()
    async with _gateway(tmp_path, upstream) as client:
        await _post(client, _request())
        await _post(client, _request())
    hit = read_records(tmp_path / "telemetry.jsonl")[1]
    assert hit.cache_decision == "hit"
    assert hit.cache_reason is not None
    assert re.fullmatch(r"entry:\d+", hit.cache_reason)


# --- L8 ----------------------------------------------------------------------------------------


def test_schema_version_bump_invalidates_all(tmp_path: Path) -> None:
    """L8: opening the store with a new schema or policy version drops all older entries."""
    path = tmp_path / "c.sqlite3"
    first = VectorStore(path, policy_version=1)
    _put(first)
    first.close()

    bumped_policy = VectorStore(path, policy_version=2)
    assert bumped_policy.count() == 0
    _put(bumped_policy)
    bumped_policy.close()

    class NextSchema(VectorStore):
        SCHEMA_VERSION = VectorStore.SCHEMA_VERSION + 1

    bumped_schema = NextSchema(path, policy_version=2)
    assert bumped_schema.count() == 0
    _put(bumped_schema)
    assert bumped_schema.count() == 1


def test_legacy_store_without_metadata_is_rebuilt(tmp_path: Path) -> None:
    path = tmp_path / "c.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE cache_entries (entry_id INTEGER PRIMARY KEY, scope_key TEXT)")
        conn.execute("INSERT INTO cache_entries (scope_key) VALUES ('old')")
    store = VectorStore(path, policy_version=1)
    assert store.count() == 0
    _put(store)
    assert store.count() == 1


# --- L9 ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("finish", ["length", "content_filter", None])
async def test_incomplete_response_is_not_written(tmp_path: Path, finish: str | None) -> None:
    """L9: an answer that did not finish with `stop` is never written."""
    upstream = Upstream(finish=finish)  # type: ignore[arg-type]
    async with _gateway(tmp_path, upstream) as client:
        await _post(client, _request())
        second = await _post(client, _request())
    assert "x-sayzek-cache" not in second.headers
    assert _rows(tmp_path) == []
    first = read_records(tmp_path / "telemetry.jsonl")[0]
    assert first.cache_reason == "not_written:finish_reason"


# --- traceability ------------------------------------------------------------------------------


def test_every_adr_006_rule_has_its_test() -> None:
    """Each L1-L9 row in ADR-006 names a test defined in this module."""
    rows = re.findall(r"^\| (L\d) \|.*\| `(test_\w+)` \|$", ADR_006.read_text("utf-8"), re.M)
    assert [rule for rule, _ in rows] == [f"L{i}" for i in range(1, 10)]
    source = Path(__file__).read_text("utf-8")
    for rule, name in rows:
        assert re.search(rf"^(async )?def {name}\(", source, re.M), f"{rule}: {name} missing"


def test_cli_purges_false_hit(tmp_path: Path) -> None:
    """L7 operator path: `sayzek cache purge-false-hit --db PATH --entry-id N`."""
    from sayzek.cli import main as cli_main

    path = tmp_path / "c.sqlite3"
    store = VectorStore(path, policy_version=1)
    bad = _put(store)
    _put(store, scope_key="scope-b")
    store.close()
    args = ["cache", "purge-false-hit", "--db", str(path), "--entry-id", str(bad)]
    assert cli_main(args) == 0
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM cache_entries").fetchone()[0] == 0
    assert cli_main(args) == 1, "unknown entry is an error"
    missing = ["cache", "purge-false-hit", "--db", str(tmp_path / "no.sqlite3"), "--entry-id", "1"]
    assert cli_main(missing) == 1


async def test_unopenable_store_disables_cache_without_failing_requests(tmp_path: Path) -> None:
    upstream = Upstream()
    (tmp_path / "cache.sqlite3").mkdir()
    async with _gateway(tmp_path, upstream) as client:
        responses = [await _post(client, _request()) for _ in range(2)]
    assert [r.status_code for r in responses] == [200, 200]
    assert all("x-sayzek-cache" not in r.headers for r in responses)
    assert {r.cache_decision for r in read_records(tmp_path / "telemetry.jsonl")} == {None}


async def test_failed_startup_purge_disables_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: VectorStore, registered: Any) -> int:
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(VectorStore, "purge_model_revisions", broken)
    upstream = Upstream()
    async with _gateway(tmp_path, upstream) as client:
        await _post(client, _request())
        second = await _post(client, _request())
    assert "x-sayzek-cache" not in second.headers
    assert len(upstream.calls) == 2


def test_purge_with_no_registered_revision_clears_store(tmp_path: Path) -> None:
    store = VectorStore(tmp_path / "c.sqlite3", policy_version=1)
    _put(store)
    assert store.purge_model_revisions(set()) == 1
