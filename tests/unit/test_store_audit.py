"""Phase 1 Task 1.0 Stage 4 (Store & Manifest Integrity Audit) tests (D1-D5)."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from sayzek.store import (
    ImmutableParquetStore,
    OutputRecord,
    compute_output_key,
)
from sayzek.store.parquet_store import _PARQUET_SCHEMA


def _sample_record(
    *,
    prompt: str = "2 + 2?",
    revision: str = "m-small@rev1",
    response_text: str = "4",
) -> OutputRecord:
    key = compute_output_key(
        prompt=prompt,
        model_revision=revision,
        sampling_params={"temperature": 0.7},
        repeat_idx=0,
    )
    return OutputRecord(
        content_hash=key,
        item_id="i1",
        tier="small",
        model_name="m-small",
        model_revision=revision,
        sampling_params_json='{"temperature": 0.7}',
        repeat_idx=0,
        response_text=response_text,
        tokens_in=10,
        tokens_out=2,
        latency_ms=12.5,
        created_at=datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC),
    )


def test_d3_interrupted_write_leaves_no_partial_file_and_allows_retry(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """D3: An interrupted pq.write_table must leave zero partial files and allow clean retry."""
    store = ImmutableParquetStore(tmp_path / "store")
    rec = _sample_record()

    def broken_write(_table: pa.Table, where: Any, **_kwargs: Any) -> None:
        Path(where).write_bytes(b"PAR1-corrupt-partial-chunk")
        raise OSError("simulated disk full")

    monkeypatch.setattr(pq, "write_table", broken_write)
    with pytest.raises(OSError, match="simulated disk full"):
        store.put(rec)

    assert not store.exists(rec.content_hash)
    assert store.get(rec.content_hash) is None
    assert store.iter_all() == []
    assert list((tmp_path / "store").rglob("*.*")) == []

    monkeypatch.undo()
    store.put(rec)
    loaded = store.get(rec.content_hash)
    assert loaded is not None
    assert loaded.response_text == "4"


def test_d4_tampered_record_content_or_hash_detected_on_read(tmp_path: Path) -> None:
    """D4: External payload tampering or content_hash mismatch must fail read validation."""
    store = ImmutableParquetStore(tmp_path / "store")
    rec = _sample_record(response_text="orijinal yanit")
    target = store.put(rec)

    # Case A: Modify response_text in place while keeping content_hash untouched
    table_a = pq.read_table(target)
    row_a = table_a.to_pylist()[0]
    row_a["response_text"] = "degistirilmis yanit"
    pq.write_table(pa.Table.from_pylist([row_a], schema=table_a.schema), target)

    with pytest.raises(ValueError, match="integrity|mismatch|checksum"):
        store.get(rec.content_hash)
    with pytest.raises(ValueError, match="integrity|mismatch|checksum"):
        store.iter_all()

    # Case B: Corrupt content_hash column relative to shard filename
    rec_b = _sample_record(prompt="3 + 3?", response_text="6")
    target_b = store.put(rec_b)
    row_b = pq.read_table(target_b).to_pylist()[0]
    row_b["content_hash"] = "0" * 64
    schema_b = pa.Table.from_pylist([row_b], schema=_PARQUET_SCHEMA)
    pq.write_table(schema_b, target_b)

    with pytest.raises(ValueError, match="integrity|mismatch|checksum"):
        store.get(rec_b.content_hash)
    with pytest.raises(ValueError, match="integrity|mismatch|checksum"):
        store.iter_all()
