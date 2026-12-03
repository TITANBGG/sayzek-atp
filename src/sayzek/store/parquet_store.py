"""Immutable content-hashed Parquet output store (T07)."""

import errno
import hashlib
import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, Field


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
        ("created_at", pa.string()),
        ("record_sha256", pa.string()),
    ]
)


def compute_record_sha256(record: OutputRecord) -> str:
    """Compute a deterministic SHA-256 checksum over an OutputRecord's payload fields."""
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


def compute_output_key(
    *,
    prompt: str,
    model_revision: str,
    sampling_params: dict[str, Any],
    repeat_idx: int,
) -> str:
    """Compute a deterministic SHA-256 content hash for a model output record."""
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
        loaded = OutputRecord.model_validate(rows[0])
        return _validate_loaded_record(loaded, content_hash)

    def iter_all(self) -> list[OutputRecord]:
        """Return all stored OutputRecord entries sorted deterministically by content_hash."""
        if not self._root_dir.exists():
            return []
        records: list[OutputRecord] = []
        for parquet_path in sorted(self._root_dir.glob("*/*.parquet")):
            expected_hash = parquet_path.stem
            table = pq.read_table(parquet_path)
            for row in table.to_pylist():
                loaded = OutputRecord.model_validate(row)
                records.append(_validate_loaded_record(loaded, expected_hash))
        records.sort(key=lambda rec: rec.content_hash)
        return records
