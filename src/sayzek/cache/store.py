"""Embedded vector store (ADR-002 option A): SQLite records + exact numpy cosine search.

Search runs only over the records of one ADR-006 scope key, so a hit can never cross tenant,
user, role, system prompt, document, parameter or model-revision boundaries. Vectors are stored
L2-normalised as float32; cosine similarity is then a dot product.
"""

import json
import sqlite3
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cache_entries (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope_key TEXT NOT NULL,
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
    schema_version INTEGER NOT NULL,
    policy_version INTEGER NOT NULL,
    validation_status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cache_scope ON cache_entries (scope_key, embedding_revision, dim);
"""


@dataclass(frozen=True)
class CacheEntry:
    """A cache hit: the stored answer plus the similarity that selected it."""

    entry_id: int
    similarity: float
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

    SCHEMA_VERSION = 1

    def __init__(
        self,
        path: Path | str,
        *,
        policy_version: int,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Open (or create) the store file; `policy_version` gates which entries are served."""
        if isinstance(path, Path):
            path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._lock = threading.Lock()
        self._policy_version = policy_version
        self._clock = clock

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
    ) -> int:
        """Insert one entry with its provenance (ADR-006 rule 5) and return its id."""
        if ttl_s <= 0.0:
            msg = "Cache entry ttl_s must be positive"
            raise ValueError(msg)
        unit = _unit_vector(vector)
        now = self._clock()
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "INSERT INTO cache_entries (scope_key, embedding_revision, dim, vector,"
                " response_json, category, created_at, expires_at, last_access,"
                " source_request_id, model_id, model_revision, tenant, user_hash,"
                " schema_version, policy_version, validation_status)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unverified')",
                (
                    scope_key,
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
                    self.SCHEMA_VERSION,
                    self._policy_version,
                ),
            )
        return int(cursor.lastrowid or 0)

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
                "SELECT entry_id, vector, response_json, category, source_request_id,"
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
            response_json=json.loads(row["response_json"]),
            category=str(row["category"]),
            source_request_id=str(row["source_request_id"]),
            model_revision=str(row["model_revision"]),
        )

    def provenance(self, entry_id: int) -> dict[str, Any]:
        """Return the stored metadata of one entry (without vector and answer)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM cache_entries WHERE entry_id = ?", (entry_id,)
            ).fetchone()
        if row is None:
            msg = f"No cache entry {entry_id}"
            raise KeyError(msg)
        record = dict(row)
        return {k: v for k, v in record.items() if k not in ("vector", "response_json")}
