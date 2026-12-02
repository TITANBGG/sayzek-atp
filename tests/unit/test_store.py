"""Unit tests for the immutable content-hashed Parquet output store (T07)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from sayzek.store import (
    ImmutableParquetStore,
    ImmutableWriteError,
    OutputRecord,
    compute_output_key,
)


def test_compute_output_key_is_deterministic_and_sensitive_to_inputs() -> None:
    """Content hash depends on prompt, model revision, sampling params, and repeat index."""
    base = compute_output_key(
        prompt="Raporda teslim tarihi ne?",
        model_revision="qwen2.5-3b-rev1",
        sampling_params={"temperature": 0.0, "max_tokens": 128},
        repeat_idx=0,
    )
    same_reordered = compute_output_key(
        prompt="Raporda teslim tarihi ne?",
        model_revision="qwen2.5-3b-rev1",
        sampling_params={"max_tokens": 128, "temperature": 0.0},
        repeat_idx=0,
    )
    diff_prompt = compute_output_key(
        prompt="Raporda teslim tarihi nedir?",
        model_revision="qwen2.5-3b-rev1",
        sampling_params={"temperature": 0.0, "max_tokens": 128},
        repeat_idx=0,
    )
    diff_rev = compute_output_key(
        prompt="Raporda teslim tarihi ne?",
        model_revision="qwen2.5-3b-rev2",
        sampling_params={"temperature": 0.0, "max_tokens": 128},
        repeat_idx=0,
    )
    diff_repeat = compute_output_key(
        prompt="Raporda teslim tarihi ne?",
        model_revision="qwen2.5-3b-rev1",
        sampling_params={"temperature": 0.0, "max_tokens": 128},
        repeat_idx=1,
    )

    assert len(base) == 64
    assert base == same_reordered
    assert len({base, diff_prompt, diff_rev, diff_repeat}) == 4


def test_immutable_parquet_store_roundtrip_and_overwrite_rejection(tmp_path: Path) -> None:
    """Store persists Parquet records cleanly and raises on duplicate content_hash writes."""
    store = ImmutableParquetStore(tmp_path / "store")
    key1 = compute_output_key(
        prompt="Soru 1",
        model_revision="rev-1",
        sampling_params={"temperature": 0.0},
        repeat_idx=0,
    )
    key2 = compute_output_key(
        prompt="Soru 2",
        model_revision="rev-1",
        sampling_params={"temperature": 0.0},
        repeat_idx=0,
    )

    rec1 = OutputRecord(
        content_hash=key1,
        item_id="item-1",
        tier="small",
        model_name="mock-3b",
        model_revision="rev-1",
        sampling_params_json='{"temperature": 0.0}',
        repeat_idx=0,
        response_text="18 Aralık 2026",
        tokens_in=12,
        tokens_out=5,
        latency_ms=42.5,
        gpu_seconds_isolated=0.04,
        gpu_seconds_amortized=0.015,
        created_at=datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC),
    )
    rec2 = OutputRecord(
        content_hash=key2,
        item_id="item-2",
        tier="large",
        model_name="mock-14b",
        model_revision="rev-1",
        sampling_params_json='{"temperature": 0.0}',
        repeat_idx=0,
        response_text="42",
        tokens_in=15,
        tokens_out=2,
        latency_ms=110.0,
        gpu_seconds_isolated=None,
        gpu_seconds_amortized=None,
    )

    assert not store.exists(key1)
    assert store.get(key1) is None

    store.put(rec1)
    store.put(rec2)
    assert store.exists(key1)

    loaded = store.get(key1)
    assert loaded is not None
    assert loaded.response_text == "18 Aralık 2026"
    assert loaded.gpu_seconds_isolated == pytest.approx(0.04)
    assert loaded.gpu_seconds_amortized == pytest.approx(0.015)

    duplicate = rec1.model_copy(update={"response_text": "DEĞİŞTİRİLMİŞ"})
    with pytest.raises(ImmutableWriteError):
        store.put(duplicate)

    # Original record must remain untouched after failed overwrite attempt.
    still_original = store.get(key1)
    assert still_original is not None
    assert still_original.response_text == "18 Aralık 2026"

    all_records = store.iter_all()
    assert [r.content_hash for r in all_records] == sorted([key1, key2])
