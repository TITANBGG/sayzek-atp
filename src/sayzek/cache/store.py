"""Embedded vector store (ADR-002 option A): SQLite records + exact numpy cosine search.

Search runs only over the records of one ADR-006 scope key, so a hit can never cross tenant,
user, role, system prompt, document, parameter or model-revision boundaries. Vectors are stored
L2-normalised as float32; cosine similarity is then a dot product.

Lifecycle (ADR-006 L1-L9, Faz 2.3): expired entries are never served and are evicted on write
(L1); entries above `max_entries` are evicted least-recently-accessed first (L6); revision,
role and false-hit purges are explicit calls (L3, L5, L7); opening the file with a new schema or
policy version drops every older entry (L8).
"""

import json
import sqlite3
import threading
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

_FALSE_HIT_WHERE = (
    "source_request_id = (SELECT source_request_id FROM cache_entries WHERE entry_id = ?)"
)
_META = "CREATE TABLE IF NOT EXISTS cache_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS cache_entries (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope_key TEXT NOT NULL,
    question TEXT NOT NULL,
    embedding_revision TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector BLOB NOT NULL,
    response_json TEXT NOT NULL,
    category TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    last_access REAL NOT NULL,
    source_request_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    model_revision TEXT NOT NULL,
    tenant TEXT NOT NULL,
    user_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    policy_version INTEGER NOT NULL,
    validation_status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cache_scope ON cache_entries (scope_key, embedding_revision, dim);
CREATE INDEX IF NOT EXISTS ix_cache_source ON cache_entries (source_request_id);
CREATE INDEX IF NOT EXISTS ix_cache_user ON cache_entries (tenant, user_hash);
"""


@dataclass(frozen=True)
class CacheEntry:
    """A cache hit: the stored answer plus the similarity that selected it."""

    entry_id: int
    similarity: float
    question: str
    """Raw message whose answer this is; the verifier compares it (ADR-011)."""
    response_json: dict[str, Any]
    category: str
    source_request_id: str
    model_revision: str


def _unit_vector(vector: Sequence[float]) -> npt.NDArray[np.float32]:
    array = np.asarray(vector, dtype=np.float64)
    if array.ndim != 1 or array.size == 0:
        msg = "Cache vector must be a non-empty 1-D sequence"
        raise ValueError(msg)
    if not np.all(np.isfinite(array)):
        msg = "Cache vector must be finite"
        raise ValueError(msg)
    norm = float(np.linalg.norm(array))
    if norm == 0.0:
        msg = "Cache vector must have non-zero norm"
        raise ValueError(msg)
    return (array / norm).astype(np.float32)


class VectorStore:
    """Thread-safe SQLite-backed store; every call is short and synchronous."""

    SCHEMA_VERSION = 3
    """Bumped whenever the table layout changes; v2 added `role`, v3 `question` (ADR-011)."""

    def __init__(
        self,
        path: Path | str,
        *,
        policy_version: int,
        clock: Callable[[], float] = time.time,
        max_entries: int | None = None,
    ) -> None:
        """Open (or create) the store; entries of other schema/policy versions are dropped."""
        if max_entries is not None and max_entries < 1:
            msg = "max_entries must be a positive integer"
            raise ValueError(msg)
        if isinstance(path, Path):
            path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._policy_version = policy_version
        self._clock = clock
        self._max_entries = max_entries
        self._migrate()

    def _migrate(self) -> None:
        """L8: rebuild on a schema change, delete entries of another policy version."""
        with self._conn:
            self._conn.execute(_META)
            row = self._conn.execute(
                "SELECT value FROM cache_meta WHERE key = 'schema_version'"
            ).fetchone()
            if row is None or int(row[0]) != self.SCHEMA_VERSION:
                self._conn.execute("DROP TABLE IF EXISTS cache_entries")
                self._conn.execute(
                    "INSERT OR REPLACE INTO cache_meta (key, value) VALUES ('schema_version', ?)",
                    (str(self.SCHEMA_VERSION),),
                )
        self._conn.executescript(_SCHEMA)
        with self._conn:
            self._conn.execute(
                "DELETE FROM cache_entries WHERE policy_version != ?", (self._policy_version,)
            )

    def close(self) -> None:
        """Close the SQLite connection."""
        with self._lock:
            self._conn.close()

    def count(self) -> int:
        """Return the number of stored entries of any version."""
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) FROM cache_entries").fetchone()
        return int(row[0])

    def put(
        self,
        *,
        scope_key: str,
        question: str,
        vector: Sequence[float],
        embedding_revision: str,
        response_json: dict[str, Any],
        category: str,
        ttl_s: float,
        source_request_id: str,
        model_id: str,
        model_revision: str,
        tenant: str,
        user_hash: str,
        role: str,
    ) -> int:
        """Insert one entry with its provenance (ADR-006 rule 5), then apply L1 and L6."""
        if ttl_s <= 0.0:
            msg = "Cache entry ttl_s must be positive"
            raise ValueError(msg)
        unit = _unit_vector(vector)
        now = self._clock()
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "INSERT INTO cache_entries (scope_key, question, embedding_revision, dim, vector,"
                " response_json, category, created_at, expires_at, last_access,"
                " source_request_id, model_id, model_revision, tenant, user_hash, role,"
                " schema_version, policy_version, validation_status)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unverified')",
                (
                    scope_key,
                    question,
                    embedding_revision,
                    int(unit.size),
                    unit.tobytes(),
                    json.dumps(response_json, ensure_ascii=False),
                    category,
                    now,
                    now + ttl_s,
                    now,
                    source_request_id,
                    model_id,
                    model_revision,
                    tenant,
                    user_hash,
                    role,
                    self.SCHEMA_VERSION,
                    self._policy_version,
                ),
            )
            self._conn.execute("DELETE FROM cache_entries WHERE expires_at <= ?", (now,))
            if self._max_entries is not None:
                self._conn.execute(
                    "DELETE FROM cache_entries WHERE entry_id IN (SELECT entry_id"
                    " FROM cache_entries ORDER BY last_access ASC, entry_id ASC"
                    " LIMIT max(0, (SELECT COUNT(*) FROM cache_entries) - ?))",
                    (self._max_entries,),
                )
        return int(cursor.lastrowid or 0)

    def _delete(self, where: str, params: Sequence[Any]) -> int:
        with self._lock, self._conn:
            cursor = self._conn.execute(f"DELETE FROM cache_entries WHERE {where}", params)  # noqa: S608
        return int(cursor.rowcount)

    def evict_expired(self) -> int:
        """L1: delete every entry whose TTL has passed; return the number deleted."""
        return self._delete("expires_at <= ?", (self._clock(),))

    def purge_model_revisions(self, registered: Collection[str]) -> int:
        """L3: delete entries answered by a model revision that is no longer registered."""
        revisions = sorted(set(registered))
        if not revisions:
            return self._delete("1 = 1", ())
        marks = ", ".join("?" for _ in revisions)
        return self._delete(f"model_revision NOT IN ({marks})", revisions)

    def purge_role_changes(self, roles: Mapping[tuple[str, str], str]) -> int:
        """L5: delete all entries of a (tenant, user) whose stored role differs from `roles`."""
        removed = 0
        for (tenant, user_hash), role in sorted(roles.items()):
            removed += self._delete(
                "tenant = ? AND user_hash = ? AND role != ?", (tenant, user_hash, role)
            )
        return removed

    def purge_false_hit(self, entry_id: int) -> int:
        """L7: delete the entry and every entry written from the same source request."""
        return self._delete(_FALSE_HIT_WHERE, (entry_id,))

    def search(
        self,
        *,
        scope_key: str,
        vector: Sequence[float],
        embedding_revision: str,
        threshold: float,
    ) -> CacheEntry | None:
        """Return the most similar live entry in the scope with cosine `>= threshold`."""
        query = _unit_vector(vector)
        now = self._clock()
        with self._lock:
            rows = self._conn.execute(
                "SELECT entry_id, question, vector, response_json, category, source_request_id,"
                " model_revision FROM cache_entries"
                " WHERE scope_key = ? AND embedding_revision = ? AND dim = ?"
                " AND schema_version = ? AND policy_version = ? AND expires_at > ?",
                (
                    scope_key,
                    embedding_revision,
                    int(query.size),
                    self.SCHEMA_VERSION,
                    self._policy_version,
                    now,
                ),
            ).fetchall()
            if not rows:
                return None
            matrix = np.vstack([np.frombuffer(row["vector"], dtype=np.float32) for row in rows])
            scores = matrix @ query
            best = int(np.argmax(scores))
            similarity = float(scores[best])
            if similarity < threshold:
                return None
            row = rows[best]
            with self._conn:
                self._conn.execute(
                    "UPDATE cache_entries SET last_access = ? WHERE entry_id = ?",
                    (now, row["entry_id"]),
                )
        return CacheEntry(
            entry_id=int(row["entry_id"]),
            similarity=similarity,
            question=str(row["question"]),
            response_json=json.loads(row["response_json"]),
            category=str(row["category"]),
            source_request_id=str(row["source_request_id"]),
            model_revision=str(row["model_revision"]),
        )

    def provenance(self, entry_id: int) -> dict[str, Any]:
        """Return the stored metadata of one entry (without vector, question and answer)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM cache_entries WHERE entry_id = ?", (entry_id,)
            ).fetchone()
        if row is None:
            msg = f"No cache entry {entry_id}"
            raise KeyError(msg)
        record = dict(row)
        return {k: v for k, v in record.items() if k not in ("vector", "question", "response_json")}


def purge_false_hit_in_file(path: Path, entry_id: int) -> int:
    """L7 operator path: purge a false hit without migrating or touching other entries."""
    if not path.is_file():
        msg = f"Cache store {path} does not exist"
        raise FileNotFoundError(msg)
    conn = sqlite3.connect(str(path))
    try:
        with conn:
            cursor = conn.execute(
                f"DELETE FROM cache_entries WHERE {_FALSE_HIT_WHERE}",  # noqa: S608
                (entry_id,),
            )
        return int(cursor.rowcount)
    finally:
        conn.close()
