"""ADR-002 embedded vector store: SQLite records, exact numpy cosine search inside a scope."""

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sayzek.cache.store import VectorStore


class _Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def _put(store: VectorStore, vector: list[float], **overrides: Any) -> int:
    fields: dict[str, Any] = {
        "scope_key": "scope-a",
        "vector": vector,
        "embedding_revision": "emb@1",
        "response_json": {"id": "r1", "choices": []},
        "category": "genel",
        "ttl_s": 3600.0,
        "source_request_id": "req-1",
        "model_id": "qwen",
        "model_revision": "rev-1",
        "tenant": "t1",
        "user_hash": "u1",
    }
    fields.update(overrides)
    return store.put(**fields)


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


@pytest.fixture
def store(tmp_path: Path, clock: _Clock) -> VectorStore:
    return VectorStore(tmp_path / "cache.sqlite3", policy_version=1, clock=clock)


def test_exact_vector_is_found_with_similarity_one(store: VectorStore) -> None:
    _put(store, [1.0, 0.0, 0.0])
    entry = store.search(
        scope_key="scope-a", vector=[2.0, 0.0, 0.0], embedding_revision="emb@1", threshold=0.9
    )
    assert entry is not None
    assert entry.similarity == pytest.approx(1.0)
    assert entry.response_json == {"id": "r1", "choices": []}
    assert entry.source_request_id == "req-1"
    assert entry.category == "genel"


def test_best_match_above_threshold_wins(store: VectorStore) -> None:
    _put(store, [1.0, 0.0], response_json={"id": "far"})
    _put(store, [0.8, 0.6], response_json={"id": "near"})
    entry = store.search(
        scope_key="scope-a", vector=[0.6, 0.8], embedding_revision="emb@1", threshold=0.5
    )
    assert entry is not None
    assert entry.response_json == {"id": "near"}
    assert entry.similarity == pytest.approx(0.96)


def test_below_threshold_is_a_miss(store: VectorStore) -> None:
    _put(store, [1.0, 0.0])
    miss = store.search(
        scope_key="scope-a", vector=[0.0, 1.0], embedding_revision="emb@1", threshold=0.5
    )
    assert miss is None


def test_search_never_crosses_scope(store: VectorStore) -> None:
    _put(store, [1.0, 0.0], scope_key="scope-a")
    miss = store.search(
        scope_key="scope-b", vector=[1.0, 0.0], embedding_revision="emb@1", threshold=0.5
    )
    assert miss is None


def test_other_embedding_revision_or_dimension_is_ignored(store: VectorStore) -> None:
    _put(store, [1.0, 0.0], embedding_revision="emb@0")
    _put(store, [1.0, 0.0, 0.0])
    assert (
        store.search(
            scope_key="scope-a", vector=[1.0, 0.0], embedding_revision="emb@1", threshold=0.5
        )
        is None
    )


def test_ttl_expired_entry_is_not_served(store: VectorStore, clock: _Clock) -> None:
    """ADR-006 L1 (read side): an expired entry is never a hit."""
    _put(store, [1.0, 0.0], ttl_s=10.0)
    clock.now += 11.0
    assert (
        store.search(
            scope_key="scope-a", vector=[1.0, 0.0], embedding_revision="emb@1", threshold=0.5
        )
        is None
    )


def test_other_policy_version_is_ignored(tmp_path: Path, clock: _Clock) -> None:
    path = tmp_path / "cache.sqlite3"
    old = VectorStore(path, policy_version=1, clock=clock)
    _put(old, [1.0, 0.0])
    old.close()
    new = VectorStore(path, policy_version=2, clock=clock)
    assert (
        new.search(
            scope_key="scope-a", vector=[1.0, 0.0], embedding_revision="emb@1", threshold=0.5
        )
        is None
    )
    assert new.count() == 1


def test_entries_persist_across_reopen(tmp_path: Path, clock: _Clock) -> None:
    path = tmp_path / "cache.sqlite3"
    first = VectorStore(path, policy_version=1, clock=clock)
    _put(first, [1.0, 0.0])
    first.close()
    second = VectorStore(path, policy_version=1, clock=clock)
    assert second.count() == 1
    assert (
        second.search(
            scope_key="scope-a", vector=[1.0, 0.0], embedding_revision="emb@1", threshold=0.5
        )
        is not None
    )


def test_record_keeps_provenance(store: VectorStore) -> None:
    entry_id = _put(store, [1.0, 0.0], source_request_id="req-9", model_revision="rev-7")
    row = store.provenance(entry_id)
    assert row["source_request_id"] == "req-9"
    assert row["model_revision"] == "rev-7"
    assert row["model_id"] == "qwen"
    assert row["schema_version"] == VectorStore.SCHEMA_VERSION
    assert row["policy_version"] == 1
    assert row["validation_status"] == "unverified"
    assert row["tenant"] == "t1"
    assert row["user_hash"] == "u1"
    assert row["created_at"] == pytest.approx(1_000_000.0)
    assert row["expires_at"] == pytest.approx(1_003_600.0)


def test_zero_or_non_finite_vectors_are_rejected(store: VectorStore) -> None:
    with pytest.raises(ValueError, match="norm"):
        _put(store, [0.0, 0.0])
    with pytest.raises(ValueError, match="finite"):
        store.search(
            scope_key="scope-a",
            vector=[float("nan"), 1.0],
            embedding_revision="emb@1",
            threshold=0.5,
        )
    with pytest.raises(ValueError, match="1-D"):
        _put(store, np.ones((2, 2)).tolist())


def test_non_positive_ttl_is_rejected(store: VectorStore) -> None:
    with pytest.raises(ValueError, match="ttl"):
        _put(store, [1.0, 0.0], ttl_s=0.0)


def test_hit_updates_last_access(store: VectorStore, clock: _Clock) -> None:
    entry_id = _put(store, [1.0, 0.0])
    clock.now += 5.0
    store.search(scope_key="scope-a", vector=[1.0, 0.0], embedding_revision="emb@1", threshold=0.5)
    assert store.provenance(entry_id)["last_access"] == pytest.approx(1_000_005.0)


def test_provenance_of_unknown_entry_raises(store: VectorStore) -> None:
    with pytest.raises(KeyError):
        store.provenance(42)
