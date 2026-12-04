"""Immutable content-hashed Parquet output store (T07)."""

import errno
import hashlib
import json
import os
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, Field

KeyVersion = Literal["v0", "v1"]
LEGACY_V0_STORE_DIR = Path("runs/store")
DEFAULT_V1_STORE_DIR = Path("runs/store-v1")


class ImmutableWriteError(RuntimeError):
    """Raised when attempting to overwrite an existing record in the immutable store."""


class StoreIntegrityError(ValueError):
    """Raised when a stored Parquet record fails hash or integrity checksum validation."""


class OutputRecord(BaseModel):
    """Cached model output record keyed by content hash."""

    content_hash: str
    item_id: str
    tier: str
    model_name: str
    model_revision: str
    sampling_params_json: str
    repeat_idx: int = Field(ge=0)
    response_text: str
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    latency_ms: float = Field(ge=0.0)
    gpu_seconds_isolated: float | None = Field(default=None, ge=0.0)
    gpu_seconds_amortized: float | None = Field(default=None, ge=0.0)
    upstream_fingerprint: str | None = None
    schema_version: int = Field(default=2, ge=1)
    logprobs_json: str | None = None
    tool_calls_json: str | None = None
    cached_tokens_in: int | None = Field(default=None, ge=0)
    finish_reason: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    record_sha256: str | None = None


_PARQUET_SCHEMA = pa.schema(
    [
        ("content_hash", pa.string()),
        ("item_id", pa.string()),
        ("tier", pa.string()),
        ("model_name", pa.string()),
        ("model_revision", pa.string()),
        ("sampling_params_json", pa.string()),
        ("repeat_idx", pa.int64()),
        ("response_text", pa.string()),
        ("tokens_in", pa.int64()),
        ("tokens_out", pa.int64()),
        ("latency_ms", pa.float64()),
        ("gpu_seconds_isolated", pa.float64()),
        ("gpu_seconds_amortized", pa.float64()),
        ("upstream_fingerprint", pa.string()),
        ("schema_version", pa.int64()),
        ("logprobs_json", pa.string()),
        ("tool_calls_json", pa.string()),
        ("cached_tokens_in", pa.int64()),
        ("finish_reason", pa.string()),
        ("created_at", pa.string()),
        ("record_sha256", pa.string()),
    ]
)


def _compute_record_sha256_v1(record: OutputRecord) -> str:
    """Compute legacy schema v1 SHA-256 checksum over the original 14 payload fields."""
    canonical = json.dumps(
        {
            "content_hash": record.content_hash,
            "item_id": record.item_id,
            "tier": record.tier,
            "model_name": record.model_name,
            "model_revision": record.model_revision,
            "sampling_params_json": record.sampling_params_json,
            "repeat_idx": record.repeat_idx,
            "response_text": record.response_text,
            "tokens_in": record.tokens_in,
            "tokens_out": record.tokens_out,
            "latency_ms": record.latency_ms,
            "gpu_seconds_isolated": record.gpu_seconds_isolated,
            "gpu_seconds_amortized": record.gpu_seconds_amortized,
            "upstream_fingerprint": record.upstream_fingerprint,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_record_sha256(record: OutputRecord) -> str:
    """Compute a deterministic SHA-256 checksum over an OutputRecord's payload fields."""
    if record.schema_version == 1:
        return _compute_record_sha256_v1(record)
    canonical = json.dumps(
        {
            "content_hash": record.content_hash,
            "item_id": record.item_id,
            "tier": record.tier,
            "model_name": record.model_name,
            "model_revision": record.model_revision,
            "sampling_params_json": record.sampling_params_json,
            "repeat_idx": record.repeat_idx,
            "response_text": record.response_text,
            "tokens_in": record.tokens_in,
            "tokens_out": record.tokens_out,
            "latency_ms": record.latency_ms,
            "gpu_seconds_isolated": record.gpu_seconds_isolated,
            "gpu_seconds_amortized": record.gpu_seconds_amortized,
            "upstream_fingerprint": record.upstream_fingerprint,
            "schema_version": record.schema_version,
            "logprobs_json": record.logprobs_json,
            "tool_calls_json": record.tool_calls_json,
            "cached_tokens_in": record.cached_tokens_in,
            "finish_reason": record.finish_reason,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_loaded_record(record: OutputRecord, expected_hash: str) -> OutputRecord:
    """Verify shard content_hash and optional record_sha256 integrity checksum."""
    if record.content_hash != expected_hash:
        msg = (
            "Store record content_hash mismatch: "
            f"expected {expected_hash}, got {record.content_hash}"
        )
        raise StoreIntegrityError(msg)
    if record.record_sha256 is not None:
        actual = compute_record_sha256(record)
        if record.record_sha256 != actual:
            msg = (
                "Store record integrity checksum mismatch for "
                f"{expected_hash}: expected {record.record_sha256}, got {actual}"
            )
            raise StoreIntegrityError(msg)
    return record


def compute_output_key_v0(
    *,
    prompt: str,
    model_revision: str,
    sampling_params: dict[str, Any],
    repeat_idx: int,
) -> str:
    """Compute frozen legacy (v0) SHA-256 content hash for an output record."""
    canonical = json.dumps(
        {
            "prompt": prompt,
            "model_revision": model_revision,
            "sampling_params": sampling_params,
            "repeat_idx": repeat_idx,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_output_key_v1(
    *,
    request_body: Mapping[str, Any],
    model_revision: str,
    repeat_idx: int,
) -> str:
    """Compute versioned (v1) SHA-256 key over the effective request body."""
    canonical = json.dumps(
        {
            "key_version": "v1",
            "model_revision": model_revision,
            "request_body": dict(request_body),
            "repeat_idx": repeat_idx,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# Frozen legacy default; new collection runs select v1 explicitly via compute_output_key_v1.
compute_output_key = compute_output_key_v0


def _row_to_record(row: dict[str, Any], expected_hash: str) -> OutputRecord:
    """Normalize legacy rows missing `schema_version` to schema v1 and validate integrity."""
    normalized = row if row.get("schema_version") is not None else {**row, "schema_version": 1}
    loaded = OutputRecord.model_validate(normalized)
    return _validate_loaded_record(loaded, expected_hash)


class ImmutableParquetStore:
    """Append-only content-hashed Parquet store that forbids overwriting existing keys."""

    def __init__(self, root_dir: Path) -> None:
        """Bind store to a directory on disk."""
        self._root_dir = root_dir

    @property
    def root_dir(self) -> Path:
        """Return the store root directory."""
        return self._root_dir

    def _record_path(self, content_hash: str) -> Path:
        """Return shard path `<root_dir>/<prefix2>/<content_hash>.parquet`."""
        return self._root_dir / content_hash[:2] / f"{content_hash}.parquet"

    def exists(self, content_hash: str) -> bool:
        """Return True if a record with `content_hash` already exists."""
        return self._record_path(content_hash).exists()

    def has_legacy_schema_records(self) -> bool:
        """Return True if the store contains any schema_version=1 (or unversioned) Parquet rows."""
        if not self._root_dir.exists():
            return False
        for parquet_path in sorted(self._root_dir.glob("*/*.parquet")):
            schema = pq.read_schema(parquet_path)
            if "schema_version" not in schema.names:
                return True
            versions = pq.read_table(parquet_path, columns=["schema_version"]).column(
                "schema_version"
            )
            if any(v is None or v == 1 for v in versions.to_pylist()):
                return True
        return False

    def put(self, record: OutputRecord) -> Path:
        """Write an OutputRecord as an immutable Parquet file; fail if key already exists."""
        target = self._record_path(record.content_hash)
        if target.exists():
            msg = f"Refusing to overwrite immutable store entry: {record.content_hash}"
            raise ImmutableWriteError(msg)

        target.parent.mkdir(parents=True, exist_ok=True)
        digest = compute_record_sha256(record)
        row = {
            "content_hash": record.content_hash,
            "item_id": record.item_id,
            "tier": record.tier,
            "model_name": record.model_name,
            "model_revision": record.model_revision,
            "sampling_params_json": record.sampling_params_json,
            "repeat_idx": record.repeat_idx,
            "response_text": record.response_text,
            "tokens_in": record.tokens_in,
            "tokens_out": record.tokens_out,
            "latency_ms": record.latency_ms,
            "gpu_seconds_isolated": record.gpu_seconds_isolated,
            "gpu_seconds_amortized": record.gpu_seconds_amortized,
            "upstream_fingerprint": record.upstream_fingerprint,
            "schema_version": record.schema_version,
            "logprobs_json": record.logprobs_json,
            "tool_calls_json": record.tool_calls_json,
            "cached_tokens_in": record.cached_tokens_in,
            "finish_reason": record.finish_reason,
            "created_at": record.created_at.astimezone(UTC).isoformat(),
            "record_sha256": digest,
        }
        table = pa.Table.from_pylist([row], schema=_PARQUET_SCHEMA)
        tmp_path = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            pq.write_table(table, tmp_path)
            try:
                os.link(tmp_path, target)
            except FileExistsError as exc:
                msg = f"Refusing to overwrite immutable store entry: {record.content_hash}"
                raise ImmutableWriteError(msg) from exc
            except OSError as exc:
                if exc.errno not in (errno.EPERM, errno.EXDEV, errno.ENOTSUP, errno.EACCES):
                    raise
                if target.exists():
                    msg = f"Refusing to overwrite immutable store entry: {record.content_hash}"
                    raise ImmutableWriteError(msg) from exc
                os.replace(tmp_path, target)
            else:
                tmp_path.unlink(missing_ok=True)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        return target

    def get(self, content_hash: str) -> OutputRecord | None:
        """Load an OutputRecord by content hash, or return None if absent."""
        target = self._record_path(content_hash)
        if not target.exists():
            return None
        table = pq.read_table(target)
        rows = table.to_pylist()
        if not rows:
            return None
        return _row_to_record(rows[0], content_hash)

    def iter_all(self) -> list[OutputRecord]:
        """Return all stored OutputRecord entries sorted deterministically by content_hash."""
        if not self._root_dir.exists():
            return []
        records: list[OutputRecord] = []
        for parquet_path in sorted(self._root_dir.glob("*/*.parquet")):
            expected_hash = parquet_path.stem
            table = pq.read_table(parquet_path)
            for row in table.to_pylist():
                records.append(_row_to_record(row, expected_hash))
        records.sort(key=lambda rec: rec.content_hash)
        return records


def ensure_store_compatible_with_key_version(
    store: ImmutableParquetStore,
    key_version: KeyVersion,
) -> None:
    """Forbid mixing v1 effective-body keys into `runs/store` or legacy v1-schema stores."""
    if key_version != "v1":
        return
    resolved = store.root_dir.resolve()
    if (
        store.root_dir.as_posix().rstrip("/") == "runs/store"
        or resolved == (Path.cwd() / LEGACY_V0_STORE_DIR).resolve()
    ):
        msg = (
            "Refusing to write key_version='v1' records into legacy store 'runs/store'; "
            f"use '{DEFAULT_V1_STORE_DIR.as_posix()}'."
        )
        raise ImmutableWriteError(msg)
    if store.has_legacy_schema_records():
        msg = (
            "Refusing to write key_version='v1' records into a store containing legacy "
            "schema_version=1 records; use a dedicated v1 store directory."
        )
        raise ImmutableWriteError(msg)
