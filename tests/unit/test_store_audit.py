"""Phase 1 Task 1.0 Stage 4 (Store & Manifest Integrity Audit) tests (D1-D5)."""

import errno
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from sayzek.manifest import ModelEntry, create_manifest
from sayzek.sim import RevisionDriftError, RouteItem, TierPricing, collect_outputs
from sayzek.store import (
    ImmutableParquetStore,
    ImmutableWriteError,
    OutputRecord,
    StoreIntegrityError,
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

    with pytest.raises(StoreIntegrityError, match="integrity|mismatch|checksum"):
        store.get(rec.content_hash)
    with pytest.raises(StoreIntegrityError, match="integrity|mismatch|checksum"):
        store.iter_all()

    # Case B: Corrupt content_hash column relative to shard filename
    rec_b = _sample_record(prompt="3 + 3?", response_text="6")
    target_b = store.put(rec_b)
    row_b = pq.read_table(target_b).to_pylist()[0]
    row_b["content_hash"] = "0" * 64
    schema_b = pa.Table.from_pylist([row_b], schema=_PARQUET_SCHEMA)
    pq.write_table(schema_b, target_b)

    with pytest.raises(StoreIntegrityError, match="integrity|mismatch|checksum"):
        store.get(rec_b.content_hash)
    with pytest.raises(StoreIntegrityError, match="integrity|mismatch|checksum"):
        store.iter_all()


def test_d1_overwrite_rejected_in_process_and_for_external_file(tmp_path: Path) -> None:
    """D1: Overwrites fail both in-process and when an external file occupies the key."""
    store = ImmutableParquetStore(tmp_path / "store")
    rec1 = _sample_record(prompt="p1", response_text="ilk")
    store.put(rec1)

    with pytest.raises(ImmutableWriteError):
        store.put(rec1.model_copy(update={"response_text": "ikinci"}))
    loaded_rec = store.get(rec1.content_hash)
    assert loaded_rec is not None
    assert loaded_rec.response_text == "ilk"

    rec2 = _sample_record(prompt="p2", response_text="dis")
    ext_path = store._record_path(rec2.content_hash)
    ext_path.parent.mkdir(parents=True, exist_ok=True)
    ext_path.write_bytes(b"external-sentinel")

    with pytest.raises(ImmutableWriteError):
        store.put(rec2)
    assert ext_path.read_bytes() == b"external-sentinel"


def test_d2_empty_parquet_table_read_and_write_behavior(tmp_path: Path) -> None:
    """D2: A 0-row Parquet table reads as None/[] cleanly and blocks overwrite via put."""
    store = ImmutableParquetStore(tmp_path / "store")
    rec = _sample_record(prompt="empty-table-test")
    target = store._record_path(rec.content_hash)
    target.parent.mkdir(parents=True, exist_ok=True)

    empty_table = pa.Table.from_pylist([], schema=_PARQUET_SCHEMA)
    pq.write_table(empty_table, target)

    assert store.exists(rec.content_hash) is True
    assert store.get(rec.content_hash) is None
    assert store.iter_all() == []
    with pytest.raises(ImmutableWriteError):
        store.put(rec)


async def test_d5_manifest_required_fields_and_hard_gate_8_revision_change(
    tmp_path: Path,
) -> None:
    """D5: Manifest records git_commit/config_sha256/revision; revision drift triggers new run."""
    cfg_1 = tmp_path / "exp1.yaml"
    cfg_2 = tmp_path / "exp2.yaml"
    data = tmp_path / "data.jsonl"
    cfg_1.write_text("experiment_id: exp-1\nseed: 42\n", encoding="utf-8")
    cfg_2.write_text("experiment_id: exp-2\nseed: 42\n", encoding="utf-8")
    data.write_text('{"item_id": "1"}\n', encoding="utf-8")

    fixed_ts = datetime(2026, 12, 3, 14, 0, 0, tzinfo=UTC)
    models = [
        ModelEntry(
            tier="large",
            name="glm-5.3",
            revision="glm-5.3@vendor/glm-5.3",
            quantization="bf16",
            server="evren",
        )
    ]
    m1 = create_manifest(
        config_path=cfg_1,
        data_version="v1",
        data_path=data,
        models=models,
        prompt_version="p1",
        scorer_version="s1",
        seed=42,
        git_commit="abc1234",
        git_dirty=False,
        created_at=fixed_ts,
    )
    m2 = create_manifest(
        config_path=cfg_2,
        data_version="v1",
        data_path=data,
        models=models,
        prompt_version="p1",
        scorer_version="s1",
        seed=42,
        git_commit="abc1234",
        git_dirty=False,
        created_at=fixed_ts,
    )
    assert m1.git_commit == "abc1234"
    assert len(m1.config_sha256) == 64
    assert len(m1.data_sha256) == 64
    assert m1.models[0].revision == "glm-5.3@vendor/glm-5.3"
    assert m1.run_id != m2.run_id

    # Hard Gate 8: If upstream revision changes vs registered, collect_outputs refuses to proceed
    def drifted_probe(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "glm-5.3",
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {
                    "prompt_tokens": 5,
                    "completion_tokens": 1,
                    "evren": {"routed_model": "vendor/glm-5.3-new"},
                },
            },
        )

    store = ImmutableParquetStore(tmp_path / "gate8-store")
    items = [
        RouteItem(
            item_id="i1",
            package="numeric",
            prompt="2+2?",
            gold_answer="4",
            scorer_type="numeric",
            template_id="t",
            source_group_id="g",
        )
    ]
    tiers = {
        "large": TierPricing(
            tier="large",
            name="glm-5.3",
            revision="glm-5.3@vendor/glm-5.3",
        )
    }
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(drifted_probe), base_url="http://gw/v1"
    ) as client:
        with pytest.raises(RevisionDriftError, match="Hard Gate 8"):
            await collect_outputs(
                items,
                tiers,
                store,
                client=client,
                sampling_params={"temperature": 0.0, "max_tokens": 8},
                repeats=1,
            )
    assert store.iter_all() == []


def test_d3_os_link_fallback_and_concurrent_race(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """D3: Covers os.link unsupported fallback, concurrent existence races, and OSError cleanup."""
    store = ImmutableParquetStore(tmp_path / "store")

    # Case A: os.link raises ENOTSUP -> falls back cleanly to os.replace
    rec1 = _sample_record(prompt="fallback-ok", response_text="tamam")

    def link_enotsup(_src: str | os.PathLike[str], _dst: str | os.PathLike[str]) -> None:
        raise OSError(errno.ENOTSUP, "hard links unsupported")

    monkeypatch.setattr(os, "link", link_enotsup)
    target1 = store.put(rec1)
    assert target1.exists()
    loaded1 = store.get(rec1.content_hash)
    assert loaded1 is not None
    assert loaded1.response_text == "tamam"
    assert [p for p in (tmp_path / "store").rglob("*.tmp")] == []

    # Case B: os.link raises ENOTSUP after another writer creates target -> ImmutableWriteError
    rec2 = _sample_record(prompt="fallback-race", response_text="ikinci")

    def link_enotsup_race(_src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        Path(dst).write_bytes(b"concurrent-writer")
        raise OSError(errno.ENOTSUP, "hard links unsupported")

    monkeypatch.setattr(os, "link", link_enotsup_race)
    with pytest.raises(ImmutableWriteError):
        store.put(rec2)
    assert store._record_path(rec2.content_hash).read_bytes() == b"concurrent-writer"
    assert [p for p in (tmp_path / "store").rglob("*.tmp")] == []

    # Case C: os.link raises FileExistsError directly -> ImmutableWriteError + tmp cleanup
    rec3 = _sample_record(prompt="link-exists-race", response_text="ucuncu")

    def link_exists(_src: str | os.PathLike[str], _dst: str | os.PathLike[str]) -> None:
        raise FileExistsError(errno.EEXIST, "file exists")

    monkeypatch.setattr(os, "link", link_exists)
    with pytest.raises(ImmutableWriteError):
        store.put(rec3)
    assert [p for p in (tmp_path / "store").rglob("*.tmp")] == []

    # Case D: os.link raises unrelated OSError (ENOSPC) -> propagates and cleans up tmp
    rec4 = _sample_record(prompt="link-enospc", response_text="dorduncu")

    def link_enospc(_src: str | os.PathLike[str], _dst: str | os.PathLike[str]) -> None:
        raise OSError(errno.ENOSPC, "no space left on device")

    monkeypatch.setattr(os, "link", link_enospc)
    with pytest.raises(OSError, match="no space"):
        store.put(rec4)
    assert not store.exists(rec4.content_hash)
    assert [p for p in (tmp_path / "store").rglob("*.tmp")] == []
