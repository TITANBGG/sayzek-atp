"""Unit tests for JSONL telemetry schema, stage timer, and async/sync writer."""

import asyncio
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from sayzek.telemetry import (
    TELEMETRY_SCHEMA_VERSION,
    CostRecord,
    JsonlTelemetryWriter,
    StageTimer,
    StageTimings,
    TelemetryRecord,
    extract_cached_input_tokens,
    hash_text,
    read_records,
)


def test_telemetry_record_defaults() -> None:
    """TelemetryRecord sets schema version, redaction default, and nullable router/cache fields."""
    record = TelemetryRecord(request_id="req-001", tenant="dev-tenant")
    assert record.schema_version == TELEMETRY_SCHEMA_VERSION
    assert record.redacted is True
    assert record.prompt_text is None
    assert record.route_decision is None
    assert record.scores is None
    assert record.cache_decision is None
    assert record.cache_reason is None
    assert record.tokens_in == 0
    assert record.tokens_out == 0
    assert record.cached_tokens_in == 0
    assert record.retry_count == 0
    assert record.retry_wait_ms == 0.0
    assert isinstance(record.stage_ms, StageTimings)
    assert isinstance(record.cost, CostRecord)

    with pytest.raises(ValidationError):
        TelemetryRecord(request_id="req-bad", tenant="dev-tenant", cached_tokens_in=-1)
    with pytest.raises(ValidationError):
        TelemetryRecord(request_id="req-bad", tenant="dev-tenant", retry_count=-1)


def test_extract_cached_input_tokens_variants() -> None:
    """Cached input tokens are extracted from OpenAI, Anthropic, and EVREN usage shapes."""
    assert extract_cached_input_tokens({"prompt_tokens": 100}) == 0
    assert extract_cached_input_tokens({"prompt_tokens_details": {"cached_tokens": 42}}) == 42
    assert extract_cached_input_tokens({"cache_read_input_tokens": 25}) == 25
    assert extract_cached_input_tokens({"evren": {"cached_prompt_tokens": 17}}) == 17
    assert extract_cached_input_tokens({"prompt_tokens_details": {"cached_tokens": -5}}) == 0


def test_telemetry_record_rejects_raw_prompt_when_redacted() -> None:
    """Redacted records must not carry raw prompt text."""
    with pytest.raises(ValidationError):
        TelemetryRecord(
            request_id="req-002",
            tenant="dev-tenant",
            redacted=True,
            prompt_text="Gizli kullanıcı metni",
        )


def test_telemetry_record_allows_prompt_text_when_unredacted() -> None:
    """Unredacted mode permits prompt_text for open-data experiment configs."""
    record = TelemetryRecord(
        request_id="req-003",
        tenant="dev-tenant",
        redacted=False,
        prompt_text="Açık veri sorusu",
        prompt_sha256=hash_text("Açık veri sorusu"),
    )
    assert record.prompt_text == "Açık veri sorusu"
    assert record.prompt_sha256 is not None


def test_hash_text_is_deterministic_for_turkish_utf8() -> None:
    """hash_text produces a deterministic 64-char SHA-256 hex digest for Turkish text."""
    digest_a = hash_text("İstanbul ışığı ŞĞÜÖÇ")
    digest_b = hash_text("İstanbul ışığı ŞĞÜÖÇ")
    digest_other = hash_text("istanbul isigi")
    assert len(digest_a) == 64
    assert digest_a == digest_b
    assert digest_a != digest_other


def test_stage_timer_measures_and_accumulates_stages() -> None:
    """StageTimer measures stages in milliseconds and accumulates repeated entries."""
    ticks = iter([10.0, 10.015, 10.020, 10.025, 10.030, 10.130])
    timer = StageTimer(clock=lambda: next(ticks))

    with timer.stage("normalize"):
        pass
    with timer.stage("normalize"):
        pass
    with timer.stage("upstream"):
        pass

    timings = timer.to_stage_timings()
    assert timings.normalize == pytest.approx(20.0)
    assert timings.upstream == pytest.approx(100.0)
    assert timings.embed is None
    assert timings.search is None
    assert timings.guard is None
    assert timings.route is None
    assert timings.total == pytest.approx(120.0)


def test_stage_timer_rejects_unknown_stage() -> None:
    """Unknown stage names raise ValueError."""
    timer = StageTimer()
    with pytest.raises(ValueError, match="Unknown stage"), timer.stage("nonexistent"):
        pass


async def test_jsonl_writer_concurrent_async_writes(tmp_path: Path) -> None:
    """Concurrent async writes produce N valid single-line JSONL records."""
    log_path = tmp_path / "nested" / "telemetry.jsonl"
    writer = JsonlTelemetryWriter(log_path)

    records = [
        TelemetryRecord(
            request_id=f"req-{idx:03d}",
            tenant="dev-tenant",
            prompt_sha256=hash_text(f"Sorgu {idx}"),
            tokens_in=10 + idx,
            tokens_out=20 + idx,
        )
        for idx in range(12)
    ]
    await asyncio.gather(*(writer.write(record) for record in records))

    raw_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(raw_lines) == 12
    for line in raw_lines:
        parsed = json.loads(line)
        assert parsed["schema_version"] == TELEMETRY_SCHEMA_VERSION

    loaded = read_records(log_path)
    assert {r.request_id for r in loaded} == {f"req-{idx:03d}" for idx in range(12)}


def test_jsonl_writer_sync_roundtrip(tmp_path: Path) -> None:
    """write_sync appends records and read_records returns an empty list if missing."""
    log_path = tmp_path / "sync-telemetry.jsonl"
    assert read_records(log_path) == []

    writer = JsonlTelemetryWriter(log_path)
    record = TelemetryRecord(request_id="req-sync", tenant="t1", error=None)
    writer.write_sync(record)

    loaded = read_records(log_path)
    assert len(loaded) == 1
    assert loaded[0].request_id == "req-sync"
