"""Pydantic schemas for single-line JSONL request telemetry."""

import hashlib
from datetime import UTC, datetime

from pydantic import BaseModel, Field, model_validator

TELEMETRY_SCHEMA_VERSION = "1.0"


def hash_text(text: str) -> str:
    """Return a deterministic SHA-256 hex digest for UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class StageTimings(BaseModel):
    """Per-stage latency measurements in milliseconds."""

    normalize: float | None = Field(default=None, ge=0.0)
    embed: float | None = Field(default=None, ge=0.0)
    search: float | None = Field(default=None, ge=0.0)
    guard: float | None = Field(default=None, ge=0.0)
    route: float | None = Field(default=None, ge=0.0)
    upstream: float | None = Field(default=None, ge=0.0)
    total: float = Field(default=0.0, ge=0.0)


class CostRecord(BaseModel):
    """Token-based and GPU-second cost metrics kept strictly separate (ADR-005)."""

    usd: float = Field(default=0.0, ge=0.0)
    gpu_seconds_isolated: float | None = Field(default=None, ge=0.0)
    gpu_seconds_amortized: float | None = Field(default=None, ge=0.0)


class TelemetryRecord(BaseModel):
    """Single-line JSONL telemetry record emitted once per gateway/eval request."""

    schema_version: str = TELEMETRY_SCHEMA_VERSION
    request_id: str
    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))
    tenant: str
    user_hash: str | None = None
    route_decision: str | None = None
    scores: dict[str, float] | None = None
    tier: str | None = None
    model_revision: str | None = None
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    stage_ms: StageTimings = Field(default_factory=StageTimings)
    cost: CostRecord = Field(default_factory=CostRecord)
    cache_decision: str | None = None
    cache_reason: str | None = None
    error: str | None = None
    redacted: bool = True
    prompt_sha256: str | None = None
    prompt_text: str | None = None

    @model_validator(mode="after")
    def _enforce_redaction(self) -> "TelemetryRecord":
        """Disallow raw prompt text when payload redaction is enabled."""
        if self.redacted and self.prompt_text is not None:
            msg = "prompt_text must be None when redacted=True"
            raise ValueError(msg)
        return self
