"""Pydantic schemas for single-line JSONL request telemetry."""

import hashlib
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

# 1.1: `stage_ms.upstream_wait` and `stage_ms.ttft` (Y5); 1.2: cache verifier (ADR-011)
TELEMETRY_SCHEMA_VERSION = "1.2"


def hash_text(text: str) -> str:
    """Return a deterministic SHA-256 hex digest for UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def extract_cached_input_tokens(usage: dict[str, Any] | None) -> int:
    """Extract cached input token count from OpenAI, Anthropic, or EVREN usage dicts."""
    if not isinstance(usage, dict):
        return 0
    raw: Any = None
    details = usage.get("prompt_tokens_details")
    if isinstance(details, dict) and details.get("cached_tokens") is not None:
        raw = details.get("cached_tokens")
    elif usage.get("cache_read_input_tokens") is not None:
        raw = usage.get("cache_read_input_tokens")
    elif isinstance(usage.get("evren"), dict):
        evren_usage = usage["evren"]
        raw = evren_usage.get("cached_prompt_tokens")
        if raw is None:
            raw = evren_usage.get("cached_tokens")
    try:
        return max(0, int(raw)) if raw is not None else 0
    except (TypeError, ValueError):
        return 0


class StageTimings(BaseModel):
    """Per-stage latency measurements in milliseconds."""

    normalize: float | None = Field(default=None, ge=0.0)
    embed: float | None = Field(default=None, ge=0.0)
    search: float | None = Field(default=None, ge=0.0)
    verify: float | None = Field(default=None, ge=0.0)
    guard: float | None = Field(default=None, ge=0.0)
    route: float | None = Field(default=None, ge=0.0)
    upstream: float | None = Field(default=None, ge=0.0)
    # Streamed pass-through only (schema 1.1, audit Y5); `upstream` there also includes the
    # time the client spends consuming chunks.
    upstream_wait: float | None = Field(default=None, ge=0.0)
    """Sum of time spent awaiting the next upstream chunk; excludes client consumption."""
    ttft: float | None = Field(default=None, ge=0.0)
    """From request receipt to the first upstream chunk carrying content or tool calls."""
    total: float = Field(default=0.0, ge=0.0)


class CostRecord(BaseModel):
    """Token-based and GPU-second cost metrics kept strictly separate (ADR-005)."""

    usd: float = Field(default=0.0, ge=0.0)
    verifier_usd: float = Field(default=0.0, ge=0.0)
    """Part of `usd` that the cache verifier cost (ADR-011)."""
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
    cached_tokens_in: int = Field(default=0, ge=0)
    retry_count: int = Field(default=0, ge=0)
    retry_wait_ms: float = Field(default=0.0, ge=0.0)
    stage_ms: StageTimings = Field(default_factory=StageTimings)
    cost: CostRecord = Field(default_factory=CostRecord)
    cache_decision: str | None = None
    cache_reason: str | None = None
    cache_verify: str | None = None
    """What the cache verifier decided; None when it had no candidate or is off (ADR-011)."""
    cache_verify_score: float | None = None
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
