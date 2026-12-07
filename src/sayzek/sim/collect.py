"""Collect oracle outputs (tier × item × repeat) from an OpenAI-compatible endpoint.

Outputs are written once into the immutable Parquet store under the same content key the
offline simulator uses, so B0/B1 and the 2/3 oracle rule run later without any model calls.
The revision is pinned per tier from a probe call as ``<model>@<routed source model>`` (EVREN
``usage.evren.routed_model``), falling back to ``system_fingerprint`` for other providers. EVREN
load-balances replicas whose deployment fingerprints differ per request, so fingerprints are
recorded per output and counted, not pinned. A routed-model change aborts the run (Hard Gate 8).
"""

import asyncio
import json
import logging
import os
import random
import secrets
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

from sayzek.config import load_env_file, load_yaml_config
from sayzek.gateway import ApiKeyPolicy, UpstreamClient, create_app
from sayzek.gateway.app import load_runtime_config
from sayzek.manifest import (
    CostSummary,
    ModelEntry,
    build_run_id,
    create_manifest,
    sha256_file,
    write_manifest,
)
from sayzek.scoring import SCORER_VERSION
from sayzek.sim.b0_b1 import (
    RouteItem,
    TierPricing,
    build_effective_request_body,
    effective_sampling_params,
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
    parse_key_version,
    repeat_seed,
)
from sayzek.store import (
    DEFAULT_V1_STORE_DIR,
    ImmutableParquetStore,
    KeyVersion,
    OutputRecord,
    compute_output_key_v0,
    compute_output_key_v1,
    ensure_store_compatible_with_key_version,
)
from sayzek.telemetry import (
    CostRecord,
    JsonlTelemetryWriter,
    StageTimings,
    TelemetryRecord,
    extract_cached_input_tokens,
    hash_text,
)

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = frozenset({429, 502, 503, 504})
TSI_TZ = timezone(timedelta(hours=3))


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded exponential backoff + jitter policy honoring upstream retry hints."""

    max_retries: int = 8
    base_delay_s: float = 2.0
    max_delay_s: float = 60.0
    max_total_wait_s: float = 300.0
    jitter_ratio: float = 0.25
    capacity_window_size: int = 50
    capacity_failure_rate_threshold: float = 0.20


@dataclass(frozen=True)
class QuotaPolicy:
    """EVREN daily 10M token quota tracker resetting at TSİ 03:00 with cached-input weight."""

    daily_token_quota: int = 10_000_000
    cached_input_weight: float = 0.03
    per_item_token_cap: int | None = None
    per_run_token_cap: int | None = None
    used_today_tokens: float = 0.0
    initial_mean_input_tokens: float = 150.0
    quota_state_path: Path | None = None


class RevisionDriftError(RuntimeError):
    """Raised when the upstream model revision changes during a collection run."""


class CollectError(RuntimeError):
    """Raised when an upstream call fails permanently (non-retryable or retries exhausted)."""

    def __init__(
        self,
        message: str,
        *,
        retries: int = 0,
        wait_s: float = 0.0,
        status_code: int = 0,
        capacity_trip: bool = False,
        next_resume_at: str | None = None,
    ) -> None:
        super().__init__(message)
        self.retries = retries
        self.wait_s = wait_s
        self.status_code = status_code
        self.capacity_trip = capacity_trip
        self.next_resume_at = next_resume_at


class CollectResult(BaseModel):
    """Aggregate outcome of a collection run."""

    revisions: dict[str, str]
    written: int = 0
    skipped: int = 0
    failed: int = 0
    retries: int = 0
    retry_wait_s: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    cached_tokens_in: int = 0
    effective_quota_tokens: float = 0.0
    credits_charged: float = 0.0
    stopped_for_quota: bool = False
    skipped_for_quota: int = 0
    quota_stop_reason: str | None = None
    next_quota_reset_at: str | None = None
    stopped_for_capacity: bool = False
    skipped_for_capacity: int = 0
    capacity_stop_reason: str | None = None
    next_resume_at: str | None = None
    fingerprints: dict[str, dict[str, int]] = Field(default_factory=dict)
    failures: list[str] = Field(default_factory=list)


def evren_quota_window_start(now_utc: datetime) -> datetime:
    """Return the start of the active TSİ 03:00 daily EVREN quota window."""
    now_tsi = now_utc.astimezone(TSI_TZ)
    day_anchor = now_tsi.date() if now_tsi.hour >= 3 else now_tsi.date() - timedelta(days=1)
    return datetime(day_anchor.year, day_anchor.month, day_anchor.day, 3, 0, 0, tzinfo=TSI_TZ)


def next_evren_quota_reset(now_utc: datetime) -> datetime:
    """Return the next TSİ 03:00 EVREN quota reset timestamp."""
    return evren_quota_window_start(now_utc) + timedelta(days=1)


def compute_quota_weighted_tokens(
    tokens_in: int,
    tokens_out: int,
    cached_tokens_in: int = 0,
    cached_input_weight: float = 0.03,
) -> float:
    """Compute effective EVREN daily quota consumption with 3% weight on cached input tokens."""
    uncached_in = max(0, tokens_in - cached_tokens_in)
    return (
        float(uncached_in)
        + cached_input_weight * float(max(0, cached_tokens_in))
        + float(max(0, tokens_out))
    )


def parse_tiers_arg(raw: str | None) -> tuple[str, ...] | None:
    """Parse a comma-separated `--tiers` CLI flag into a deduplicated tuple of tier names."""
    if raw is None:
        return None
    if not raw.strip():
        msg = "Invalid --tiers value: expected non-empty comma-separated tier names"
        raise ValueError(msg)
    parts = [token.strip() for token in raw.split(",")]
    if any(not token for token in parts):
        msg = f"Invalid --tiers value {raw!r}: empty tier name between commas"
        raise ValueError(msg)
    return tuple(dict.fromkeys(parts))


def filter_tiers(
    available: Mapping[str, TierPricing],
    selected: Sequence[str] | None,
) -> dict[str, TierPricing]:
    """Return `available` restricted to `selected` tiers in order, validating every name."""
    if selected is None:
        return dict(available)
    if not selected:
        msg = "tiers_filter must contain at least one tier name when provided"
        raise ValueError(msg)
    unknown = [name for name in selected if name not in available]
    if unknown:
        known = ", ".join(available)
        bad = ", ".join(unknown)
        msg = f"Unknown tier(s): {bad}; available: {known}"
        raise ValueError(msg)
    return {name: available[name] for name in dict.fromkeys(selected)}


def resolve_run_token_cap(
    n_items: int,
    *,
    per_item_token_cap: int | None = None,
    per_run_token_cap: int | None = None,
) -> int | None:
    """Scale `per_item_token_cap * n_items` and take `min` if a fixed cap is also given."""
    scaled = per_item_token_cap * max(0, n_items) if per_item_token_cap is not None else None
    if scaled is not None and per_run_token_cap is not None:
        return min(scaled, per_run_token_cap)
    return scaled if scaled is not None else per_run_token_cap


def compute_daily_quota_buffer(
    concurrency: int,
    max_tokens: int,
    mean_input_tokens: float,
    safety_factor: float = 1.2,
) -> float:
    """Return remaining daily quota reserve needed to cover in-flight concurrent calls."""
    return (
        float(max(1, concurrency))
        * (float(max(1, max_tokens)) + float(max(0.0, mean_input_tokens)))
        * safety_factor
    )


def _max_configured_tokens(
    sampling_params: dict[str, Any],
    tier_sampling_params: dict[str, dict[str, Any]] | None,
) -> int:
    """Return the highest `max_tokens` configured across base and tier sampling parameters."""
    values: list[int] = []
    if sampling_params.get("max_tokens") is not None:
        values.append(int(sampling_params["max_tokens"]))
    for override in (tier_sampling_params or {}).values():
        if override.get("max_tokens") is not None:
            values.append(int(override["max_tokens"]))
    return max(values, default=256)


def _evren_usage(body: dict[str, Any]) -> dict[str, Any]:
    usage = body.get("usage")
    evren = usage.get("evren") if isinstance(usage, dict) else None
    return evren if isinstance(evren, dict) else {}


def _fingerprint(body: dict[str, Any]) -> str | None:
    value = body.get("system_fingerprint")
    return value if isinstance(value, str) and value else None


def _pinned_revision(model_name: str, body: dict[str, Any]) -> str:
    """Stable revision id: routed source model if reported, else system fingerprint."""
    routed = _evren_usage(body).get("routed_model")
    if isinstance(routed, str) and routed:
        return f"{model_name}@{routed}"
    fingerprint = _fingerprint(body)
    if fingerprint is None:
        msg = f"Upstream reported neither routed_model nor system_fingerprint for {model_name!r}."
        raise CollectError(msg)
    return f"{model_name}@{fingerprint}"


def _credits(body: dict[str, Any]) -> float:
    try:
        return float(_evren_usage(body).get("credits_charged_cr", 0.0))
    except (TypeError, ValueError):
        return 0.0


def _parse_reset_value(raw: Any, now_utc: datetime) -> float | None:
    """Parse an ISO-8601 timestamp, Unix epoch, or numeric delay into wait seconds."""
    if isinstance(raw, (int, float)):
        val = float(raw)
        if val > 1_000_000_000.0:
            return max(0.0, val - now_utc.timestamp())
        return max(0.0, val)
    if isinstance(raw, str) and raw.strip():
        text = raw.strip()
        try:
            return _parse_reset_value(float(text), now_utc)
        except ValueError:
            pass
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                dt = parsedate_to_datetime(text)
            except (TypeError, ValueError):
                return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return max(0.0, (dt.astimezone(UTC) - now_utc).total_seconds())
    return None


def _parse_retry_hint(
    response: httpx.Response, now_utc: datetime
) -> tuple[float | None, str | None]:
    """Extract wait duration (s) and optional ISO resume hint from `Retry-After` / `resets_at`."""
    candidates: list[tuple[float, str]] = []
    retry_after = response.headers.get("retry-after")
    if retry_after is not None:
        parsed_hdr = _parse_reset_value(retry_after, now_utc)
        if parsed_hdr is not None:
            resume_iso = (now_utc + timedelta(seconds=parsed_hdr)).isoformat()
            candidates.append((parsed_hdr, resume_iso))
    try:
        body = response.json()
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        body = None
    if isinstance(body, dict):
        raw_reset = body.get("resets_at")
        if raw_reset is None and isinstance(body.get("error"), dict):
            raw_reset = body["error"].get("resets_at")
        if raw_reset is not None:
            parsed_reset = _parse_reset_value(raw_reset, now_utc)
            if parsed_reset is not None:
                resume_iso = (
                    raw_reset.strip()
                    if isinstance(raw_reset, str) and "T" in raw_reset
                    else (now_utc + timedelta(seconds=parsed_reset)).isoformat()
                )
                candidates.append((parsed_reset, resume_iso))
    if not candidates:
        return None, None
    return max(candidates, key=lambda pair: pair[0])


class _CapacityCircuitBreaker:
    """Halt launching new requests when upstream signals long wait or >20% recent failures."""

    def __init__(self, *, window_size: int = 50, failure_rate_threshold: float = 0.20) -> None:
        self.window_size = max(1, window_size)
        self.threshold = failure_rate_threshold
        self.window: deque[bool] = deque(maxlen=self.window_size)
        self.tripped = False
        self.reason: str | None = None
        self.next_resume_at: str | None = None

    def trip_immediate(self, reason: str, next_resume_at: str | None) -> None:
        """Trip the breaker immediately (e.g. `resets_at` exceeds `max_total_wait_s`)."""
        self.tripped = True
        self.reason = reason
        if self.next_resume_at is None or next_resume_at is not None:
            self.next_resume_at = next_resume_at

    def record_outcome(
        self,
        is_capacity_failure: bool,
        *,
        now_utc: datetime,
        resume_hint: str | None,
        fallback_delay_s: float,
    ) -> None:
        """Update sliding failure window and trip if failure rate exceeds `threshold`."""
        self.window.append(is_capacity_failure)
        if not self.tripped and len(self.window) >= self.window_size:
            rate = sum(1 for item in self.window if item) / len(self.window)
            if rate > self.threshold:
                self.tripped = True
                self.reason = "capacity_failure_rate_exceeded"
                self.next_resume_at = (
                    resume_hint or (now_utc + timedelta(seconds=fallback_delay_s)).isoformat()
                )


def _acquire_lockfile(lock_path: Path, *, timeout_s: float, stale_lock_s: float) -> None:
    """Create `lock_path` via `O_EXCL`, breaking locks older than `stale_lock_s`."""
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except (FileExistsError, PermissionError):
            try:
                age_s = time.time() - lock_path.stat().st_mtime
                if age_s > stale_lock_s:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                msg = f"Timed out waiting for quota state lock {lock_path}"
                raise TimeoutError(msg) from None
            time.sleep(0.005)
        else:
            try:
                os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            finally:
                os.close(fd)
            return


@contextmanager
def _quota_file_lock(
    quota_path: Path, *, timeout_s: float = 30.0, stale_lock_s: float = 60.0
) -> Iterator[None]:
    """Acquire an inter-process lockfile next to `quota_path`."""
    quota_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = quota_path.with_name(f"{quota_path.name}.lock")
    _acquire_lockfile(lock_path, timeout_s=timeout_s, stale_lock_s=stale_lock_s)
    try:
        yield
    finally:
        for _ in range(5):
            try:
                lock_path.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.005)


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Atomically write JSON to `path` via sibling temp file + `os.replace`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    encoded = json.dumps(payload, indent=2) + "\n"
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(encoded)
            handle.flush()
        for attempt in range(5):
            try:
                os.replace(tmp_path, path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.005)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def update_quota_state_file(
    path: Path,
    *,
    window_start: datetime,
    add_tokens: float = 0.0,
    floor_tokens: float = 0.0,
) -> float:
    """Safely read-modify-write `evren-quota.json` across processes and return `used_today`."""
    window_iso = window_start.isoformat()
    with _quota_file_lock(path):
        disk_used = 0.0
        if path.exists():
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                if saved.get("window_start") == window_iso:
                    disk_used = max(0.0, float(saved.get("used_today_tokens", 0.0)))
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                logger.warning("Ignoring malformed quota state file %s", path)
        new_used = max(disk_used, float(floor_tokens)) + float(add_tokens)
        _atomic_write_json(
            path,
            {
                "window_start": window_iso,
                "used_today_tokens": new_used,
            },
        )
        return new_used


class _QuotaTracker:
    """Track daily EVREN token budget across TSİ 03:00 windows with in-flight stop reserve."""

    def __init__(
        self,
        policy: QuotaPolicy,
        now_utc: datetime,
        *,
        n_items: int,
        concurrency: int,
        max_tokens: int,
    ) -> None:
        self.policy = policy
        self.concurrency = concurrency
        self.max_tokens = max_tokens
        self.effective_run_cap = resolve_run_token_cap(
            n_items,
            per_item_token_cap=policy.per_item_token_cap,
            per_run_token_cap=policy.per_run_token_cap,
        )
        self.window_start = evren_quota_window_start(now_utc)
        self.used_today = float(policy.used_today_tokens)
        self.run_used = 0.0
        self.observed_prompt_tokens = 0
        self.observed_calls = 0
        self.stopped_reason: str | None = None
        if policy.quota_state_path is not None:
            self.used_today = update_quota_state_file(
                policy.quota_state_path,
                window_start=self.window_start,
                add_tokens=0.0,
                floor_tokens=self.used_today,
            )

    def refresh_window(self, now_utc: datetime) -> None:
        """Reset daily counters automatically once clock crosses TSİ 03:00."""
        current_start = evren_quota_window_start(now_utc)
        if current_start > self.window_start:
            self.window_start = current_start
            self.run_used = 0.0
            self.stopped_reason = None
            if self.policy.quota_state_path is not None:
                self.used_today = update_quota_state_file(
                    self.policy.quota_state_path,
                    window_start=self.window_start,
                    add_tokens=0.0,
                    floor_tokens=0.0,
                )
            else:
                self.used_today = 0.0

    def remaining_daily(self) -> float:
        """Return remaining EVREN daily token budget."""
        return float(self.policy.daily_token_quota) - self.used_today

    def mean_input_tokens(self) -> float:
        """Return observed mean prompt tokens per call, falling back to configured estimate."""
        if self.observed_calls > 0:
            return float(self.observed_prompt_tokens) / float(self.observed_calls)
        return float(self.policy.initial_mean_input_tokens)

    def can_start_call(self, now_utc: datetime) -> str | None:
        """Return stop reason if in-flight daily buffer or scaled run cap is exhausted."""
        self.refresh_window(now_utc)
        if self.policy.quota_state_path is not None:
            self.used_today = update_quota_state_file(
                self.policy.quota_state_path,
                window_start=self.window_start,
                add_tokens=0.0,
                floor_tokens=0.0,
            )
        if self.stopped_reason is not None:
            return self.stopped_reason
        remaining = self.remaining_daily()
        buffer = compute_daily_quota_buffer(
            self.concurrency, self.max_tokens, self.mean_input_tokens()
        )
        if remaining <= 0.0 or remaining < buffer:
            self.stopped_reason = "remaining_daily_quota_below_inflight_buffer"
            return self.stopped_reason
        if self.effective_run_cap is not None and self.run_used >= float(self.effective_run_cap):
            self.stopped_reason = "per_run_token_cap_reached"
            return self.stopped_reason
        return None

    def record_usage(self, prompt_tokens: int, effective_tokens: float, now_utc: datetime) -> None:
        """Record prompt size and weighted token usage against the current daily window."""
        self.refresh_window(now_utc)
        self.observed_prompt_tokens += max(0, prompt_tokens)
        self.observed_calls += 1
        self.run_used += effective_tokens
        if self.policy.quota_state_path is not None:
            self.used_today = update_quota_state_file(
                self.policy.quota_state_path,
                window_start=self.window_start,
                add_tokens=effective_tokens,
            )
        else:
            self.used_today += effective_tokens


async def _post_with_retry(
    client: httpx.AsyncClient,
    payload: dict[str, Any],
    *,
    retry_policy: RetryPolicy,
    sleep: Callable[[float], Awaitable[None]],
    now: Callable[[], datetime],
    jitter_fn: Callable[[float], float],
    result: CollectResult,
) -> tuple[dict[str, Any], float, int, float]:
    """POST a chat completion with bounded backoff+jitter honoring 429/503 retry hints."""
    attempt = 0
    call_retries = 0
    call_wait_s = 0.0
    while True:
        started = time.perf_counter()
        response: httpx.Response | None = None
        try:
            response = await client.post("/chat/completions", json=payload)
            status = response.status_code
        except httpx.TransportError as exc:
            status = 0
            detail = str(exc)
        latency_ms = (time.perf_counter() - started) * 1000.0
        retryable_malformed = False
        if status == 200 and response is not None:
            try:
                parsed: Any = response.json()
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
                retryable_malformed = True
                detail = f"Malformed JSON in HTTP 200 response: {exc}"
            else:
                if isinstance(parsed, dict):
                    return parsed, latency_ms, call_retries, call_wait_s
                retryable_malformed = True
                detail = "Upstream returned non-object JSON."
        if status != 0 and not retryable_malformed and response is not None:
            detail = response.text[:200]
        server_wait, resume_at_iso = (
            _parse_retry_hint(response, now())
            if response is not None and status in (429, 503)
            else (None, None)
        )
        if (
            status in (429, 503)
            and server_wait is not None
            and server_wait > retry_policy.max_total_wait_s
        ):
            msg = (
                f"HTTP {status} capacity wait {server_wait:.2f}s exceeds "
                f"max_total_wait_s={retry_policy.max_total_wait_s:.2f}s: {detail}"
            )
            raise CollectError(
                msg,
                retries=call_retries,
                wait_s=call_wait_s,
                status_code=status,
                capacity_trip=True,
                next_resume_at=resume_at_iso,
            )
        if (
            status in RETRYABLE_STATUS or status == 0 or retryable_malformed
        ) and attempt < retry_policy.max_retries:
            attempt += 1
            base_exp = retry_policy.base_delay_s * (2.0 ** (attempt - 1))
            capped_exp = min(retry_policy.max_delay_s, base_exp)
            unit = max(0.0, min(1.0, jitter_fn(float(attempt))))
            backoff = capped_exp * (1.0 + retry_policy.jitter_ratio * unit)
            delay = max(backoff, server_wait or 0.0)
            if call_wait_s + delay > retry_policy.max_total_wait_s:
                msg = (
                    f"HTTP {status} after {call_retries} retries "
                    f"(next wait {delay:.2f}s exceeds max_total_wait_s="
                    f"{retry_policy.max_total_wait_s:.2f}s): {detail}"
                )
                raise CollectError(
                    msg,
                    retries=call_retries,
                    wait_s=call_wait_s,
                    status_code=status,
                    next_resume_at=resume_at_iso,
                )
            call_retries += 1
            call_wait_s += delay
            result.retries += 1
            result.retry_wait_s += delay
            await sleep(delay)
            continue
        msg = f"HTTP {status} after {call_retries} retries: {detail}"
        raise CollectError(
            msg,
            retries=call_retries,
            wait_s=call_wait_s,
            status_code=status,
            next_resume_at=resume_at_iso,
        )


async def collect_outputs(
    items: list[RouteItem],
    tiers: dict[str, TierPricing],
    store: ImmutableParquetStore,
    *,
    client: httpx.AsyncClient,
    sampling_params: dict[str, Any],
    tier_sampling_params: dict[str, dict[str, Any]] | None = None,
    repeats: int = 3,
    base_seed: int = 42,
    concurrency: int = 8,
    max_retries: int = 6,
    retry_policy: RetryPolicy | None = None,
    quota_policy: QuotaPolicy | None = None,
    telemetry_writer: JsonlTelemetryWriter | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    jitter_fn: Callable[[float], float] | None = None,
    default_body: Mapping[str, Any] | None = None,
    key_version: KeyVersion = "v1",
    request_logprobs: bool = True,
    top_logprobs: int = 5,
) -> CollectResult:
    """Query every tier `repeats` times per item and write each output once to `store`.

    Per-tier overrides (e.g. thinking for one tier) are part of the store key. Only the final
    answer (`message.content`) is stored; reasoning text is not. When a daily/per-run quota
    policy trips before all items finish, remaining calls stop cleanly and can resume after TSİ
    03:00 without overwriting completed outputs.
    """
    ensure_store_compatible_with_key_version(store, key_version)
    result = CollectResult(revisions={})
    per_tier = tier_sampling_params or {}
    active_retry = retry_policy or RetryPolicy(max_retries=max_retries)
    active_tier_sampling = {k: v for k, v in per_tier.items() if k in tiers}
    max_tokens_cfg = _max_configured_tokens(sampling_params, active_tier_sampling)
    active_quota = (
        _QuotaTracker(
            quota_policy,
            now(),
            n_items=len(items),
            concurrency=concurrency,
            max_tokens=max_tokens_cfg,
        )
        if quota_policy is not None
        else None
    )
    breaker = _CapacityCircuitBreaker(
        window_size=active_retry.capacity_window_size,
        failure_rate_threshold=active_retry.capacity_failure_rate_threshold,
    )
    rng = random.Random(base_seed)
    resolve_jitter = jitter_fn or (lambda _step: rng.random())

    async def _emit_call_telemetry(
        *,
        tier_name: str,
        revision: str,
        prompt: str,
        tokens_in: int = 0,
        tokens_out: int = 0,
        cached_tokens_in: int = 0,
        latency_ms: float = 0.0,
        retry_count: int = 0,
        retry_wait_s: float = 0.0,
        credits: float = 0.0,
        error: str | None = None,
    ) -> None:
        if telemetry_writer is None:
            return
        record = TelemetryRecord(
            request_id=f"col-{uuid.uuid4().hex[:12]}",
            ts=now(),
            tenant="oracle-collector",
            route_decision="oracle-collect",
            tier=tier_name,
            model_revision=revision,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cached_tokens_in=cached_tokens_in,
            retry_count=retry_count,
            retry_wait_ms=retry_wait_s * 1000.0,
            stage_ms=StageTimings(upstream=latency_ms, total=latency_ms),
            cost=CostRecord(usd=credits),
            error=error,
            redacted=True,
            prompt_sha256=hash_text(prompt),
        )
        await telemetry_writer.write(record)

    def _record_usage(body: dict[str, Any]) -> tuple[int, int, int, float, float]:
        usage = body.get("usage") or {}
        t_in = int(usage.get("prompt_tokens", 0))
        t_out = int(usage.get("completion_tokens", 0))
        c_in = extract_cached_input_tokens(usage)
        weight = quota_policy.cached_input_weight if quota_policy is not None else 0.03
        weighted = compute_quota_weighted_tokens(
            t_in, t_out, cached_tokens_in=c_in, cached_input_weight=weight
        )
        credits = _credits(body)
        result.tokens_in += t_in
        result.tokens_out += t_out
        result.cached_tokens_in += c_in
        result.effective_quota_tokens += weighted
        result.credits_charged += credits
        if active_quota is not None:
            active_quota.record_usage(t_in, weighted, now())
        return t_in, t_out, c_in, weighted, credits

    for tier_name, tier in tiers.items():
        if active_quota is not None:
            stop_reason = active_quota.can_start_call(now())
            if stop_reason is not None:
                result.stopped_for_quota = True
                result.quota_stop_reason = stop_reason
                result.next_quota_reset_at = next_evren_quota_reset(now()).isoformat()
                result.skipped_for_quota = len(tiers) * len(items) * repeats
                return result
        probe = {
            "model": tier.name,
            "messages": [{"role": "user", "content": "Merhaba"}],
            "max_tokens": 1,
            "temperature": 0,
        }
        try:
            body, probe_ms, probe_retries, probe_wait_s = await _post_with_retry(
                client,
                probe,
                retry_policy=active_retry,
                sleep=sleep,
                now=now,
                jitter_fn=resolve_jitter,
                result=result,
            )
        except CollectError as exc:
            await _emit_call_telemetry(
                tier_name=tier_name,
                revision=tier.name,
                prompt="Merhaba",
                retry_count=exc.retries,
                retry_wait_s=exc.wait_s,
                error=str(exc),
            )
            raise
        result.revisions[tier_name] = _pinned_revision(tier.name, body)
        if "@" in tier.revision and result.revisions[tier_name] != tier.revision:
            msg = (
                f"Probe revision for {tier_name} is {result.revisions[tier_name]}, registered "
                f"{tier.revision} (configs/models.yaml); open a new experiment (Hard Gate 8)."
            )
            raise RevisionDriftError(msg)
        result.fingerprints[tier_name] = {}
        t_in, t_out, c_in, _w, credits = _record_usage(body)
        await _emit_call_telemetry(
            tier_name=tier_name,
            revision=result.revisions[tier_name],
            prompt="Merhaba",
            tokens_in=t_in,
            tokens_out=t_out,
            cached_tokens_in=c_in,
            latency_ms=probe_ms,
            retry_count=probe_retries,
            retry_wait_s=probe_wait_s,
            credits=credits,
        )
        logger.info("Pinned %s revision %s", tier_name, result.revisions[tier_name])

    semaphore = asyncio.Semaphore(concurrency)

    async def run_one(tier_name: str, tier: TierPricing, item: RouteItem, repeat_idx: int) -> None:
        revision = result.revisions[tier_name]
        tier_overrides = per_tier.get(tier_name)
        if key_version == "v1":
            # Single source of truth: build the outgoing request body once and hash it for v1.
            payload = build_effective_request_body(
                item=item,
                tier=tier,
                sampling_params=sampling_params,
                tier_sampling_params=tier_overrides,
                default_body=default_body,
                seed=repeat_seed(base_seed, repeat_idx),
                request_logprobs=request_logprobs,
                top_logprobs=top_logprobs,
                include_tools=True,
            )
            key = compute_output_key_v1(
                request_body=payload,
                model_revision=revision,
                repeat_idx=repeat_idx,
            )
            stored_params_json = json.dumps(
                {k: v for k, v in payload.items() if k not in ("model", "messages")},
                sort_keys=True,
                ensure_ascii=False,
            )
        else:
            params = effective_sampling_params(sampling_params, item, tier_overrides)
            key = compute_output_key_v0(
                prompt=item.prompt,
                model_revision=revision,
                sampling_params=params,
                repeat_idx=repeat_idx,
            )
            payload = {
                "model": tier.name,
                "messages": [{"role": "user", "content": item.prompt}],
                **params,
                "seed": repeat_seed(base_seed, repeat_idx),
            }
            stored_params_json = json.dumps(
                {**params, "seed": payload["seed"]}, sort_keys=True, ensure_ascii=False
            )
        if store.exists(key):
            result.skipped += 1
            return
        async with semaphore:
            if breaker.tripped:
                result.skipped_for_capacity += 1
                return
            if active_quota is not None:
                stop_reason = active_quota.can_start_call(now())
                if stop_reason is not None:
                    result.stopped_for_quota = True
                    result.quota_stop_reason = stop_reason
                    result.next_quota_reset_at = next_evren_quota_reset(now()).isoformat()
                    result.skipped_for_quota += 1
                    return
            try:
                body, latency_ms, call_retries, call_wait_s = await _post_with_retry(
                    client,
                    payload,
                    retry_policy=active_retry,
                    sleep=sleep,
                    now=now,
                    jitter_fn=resolve_jitter,
                    result=result,
                )
            except CollectError as exc:
                result.failed += 1
                result.failures.append(f"{tier_name}/{item.item_id}/r{repeat_idx}: {exc}")
                if exc.capacity_trip:
                    breaker.trip_immediate(
                        "capacity_wait_exceeded_max_total_wait", exc.next_resume_at
                    )
                else:
                    breaker.record_outcome(
                        exc.status_code in (429, 503),
                        now_utc=now(),
                        resume_hint=exc.next_resume_at,
                        fallback_delay_s=active_retry.max_delay_s,
                    )
                if breaker.tripped:
                    result.stopped_for_capacity = True
                    result.capacity_stop_reason = breaker.reason
                    result.next_resume_at = breaker.next_resume_at
                await _emit_call_telemetry(
                    tier_name=tier_name,
                    revision=revision,
                    prompt=item.prompt,
                    retry_count=exc.retries,
                    retry_wait_s=exc.wait_s,
                    error=str(exc),
                )
                logger.warning(
                    "Collect failed %s/%s r%d: %s", tier_name, item.item_id, repeat_idx, exc
                )
                return
            breaker.record_outcome(
                False,
                now_utc=now(),
                resume_hint=None,
                fallback_delay_s=active_retry.max_delay_s,
            )
            if breaker.tripped:
                result.stopped_for_capacity = True
                result.capacity_stop_reason = breaker.reason
                result.next_resume_at = breaker.next_resume_at
        observed = _pinned_revision(tier.name, body)
        if observed != revision:
            msg = f"Revision drift for {tier_name}: pinned {revision}, observed {observed}"
            raise RevisionDriftError(msg)

        fingerprint = _fingerprint(body)
        counts = result.fingerprints[tier_name]
        fp_key = fingerprint or "unknown"
        counts[fp_key] = counts.get(fp_key, 0) + 1
        choices = body.get("choices") or [{}]
        first_choice = choices[0] if isinstance(choices[0], Mapping) else {}
        raw_message = first_choice.get("message")
        message = raw_message if isinstance(raw_message, Mapping) else {}
        raw_logprobs = first_choice.get("logprobs")
        logprobs_json = (
            json.dumps(raw_logprobs, ensure_ascii=False)
            if isinstance(raw_logprobs, (Mapping, list))
            else None
        )
        raw_tool_calls = message.get("tool_calls")
        tool_calls_json = (
            json.dumps(raw_tool_calls, ensure_ascii=False)
            if isinstance(raw_tool_calls, list) and raw_tool_calls
            else None
        )
        raw_finish = first_choice.get("finish_reason")
        finish_reason = str(raw_finish) if raw_finish is not None else None
        t_in, t_out, c_in, _w, credits = _record_usage(body)
        store.put(
            OutputRecord(
                content_hash=key,
                item_id=item.item_id,
                tier=tier_name,
                model_name=tier.name,
                model_revision=revision,
                sampling_params_json=stored_params_json,
                repeat_idx=repeat_idx,
                response_text=str(message.get("content") or ""),
                tokens_in=t_in,
                tokens_out=t_out,
                latency_ms=latency_ms,
                upstream_fingerprint=fingerprint,
                schema_version=2,
                logprobs_json=logprobs_json,
                tool_calls_json=tool_calls_json,
                cached_tokens_in=c_in,
                finish_reason=finish_reason,
            )
        )
        result.written += 1
        await _emit_call_telemetry(
            tier_name=tier_name,
            revision=revision,
            prompt=item.prompt,
            tokens_in=t_in,
            tokens_out=t_out,
            cached_tokens_in=c_in,
            latency_ms=latency_ms,
            retry_count=call_retries,
            retry_wait_s=call_wait_s,
            credits=credits,
        )

    tasks = [
        asyncio.create_task(run_one(tier_name, tier, item, repeat_idx))
        for tier_name, tier in tiers.items()
        for item in items
        for repeat_idx in range(repeats)
    ]
    try:
        await asyncio.gather(*tasks)
    except RevisionDriftError:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    return result


def run_collection_from_config(
    config_path: Path,
    *,
    env_file: Path = Path(".env"),
    transport: httpx.AsyncBaseTransport | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    quota_used_today: int | None = None,
    tiers_filter: Sequence[str] | None = None,
) -> Path:
    """Collect oracle outputs for an experiment config through the in-process gateway.

    Upstream URL and key come from the process environment, falling back to `env_file`.
    The key is never written to the manifest, logs or telemetry.
    """
    cfg = load_yaml_config(config_path)
    env = {**load_env_file(env_file), **os.environ}
    base_url = env.get("SAYZEK_UPSTREAM_BASE_URL", "")
    api_key = env.get("SAYZEK_UPSTREAM_API_KEY", "")
    if not base_url or not api_key:
        msg = "SAYZEK_UPSTREAM_BASE_URL and SAYZEK_UPSTREAM_API_KEY must be set (env or .env)."
        raise ValueError(msg)

    data_path = Path(str(cfg["data_path"]))
    models_path = Path(str(cfg["models_config"]))
    key_version = parse_key_version(cfg.get("key_version", "v1"))
    store = ImmutableParquetStore(Path(str(cfg.get("output_store_dir", DEFAULT_V1_STORE_DIR))))
    ensure_store_compatible_with_key_version(store, key_version)
    runs_dir = Path(str(cfg.get("runs_dir", "runs")))
    seed = int(cfg.get("seed", 42))
    sampling_params, tier_sampling_params = load_sampling_config(cfg, config_path)
    raw_collect = cfg.get("collect") or {}
    collect_cfg = raw_collect if isinstance(raw_collect, dict) else {}
    repeats = int(collect_cfg.get("repeats", 3))
    concurrency = int(collect_cfg.get("concurrency", 8))
    max_retries = int(collect_cfg.get("max_retries", 8))
    timeout_s = float(collect_cfg.get("timeout_s", 300.0))
    request_logprobs = bool(collect_cfg.get("request_logprobs", True))
    top_logprobs = int(collect_cfg.get("top_logprobs", 5))

    retry_policy = RetryPolicy(
        max_retries=max_retries,
        base_delay_s=float(collect_cfg.get("retry_base_delay_s", 2.0)),
        max_delay_s=float(collect_cfg.get("retry_max_delay_s", 60.0)),
        max_total_wait_s=float(collect_cfg.get("max_total_wait_s", 300.0)),
        jitter_ratio=float(collect_cfg.get("retry_jitter_ratio", 0.25)),
        capacity_window_size=int(collect_cfg.get("capacity_window_size", 50)),
        capacity_failure_rate_threshold=float(
            collect_cfg.get("capacity_failure_rate_threshold", 0.20)
        ),
    )
    raw_item_cap = collect_cfg.get("per_item_token_cap")
    raw_cap = collect_cfg.get("per_run_token_cap")
    raw_state = collect_cfg.get("quota_state_path")
    used_today_val = max(
        float(collect_cfg.get("used_today_tokens", 0.0)), float(quota_used_today or 0)
    )
    quota_policy = QuotaPolicy(
        daily_token_quota=int(collect_cfg.get("daily_token_quota", 10_000_000)),
        cached_input_weight=float(collect_cfg.get("cached_input_weight", 0.03)),
        per_item_token_cap=int(raw_item_cap) if raw_item_cap is not None else None,
        per_run_token_cap=int(raw_cap) if raw_cap is not None else None,
        used_today_tokens=used_today_val,
        initial_mean_input_tokens=float(collect_cfg.get("initial_mean_input_tokens", 150.0)),
        quota_state_path=Path(str(raw_state)) if raw_state else runs_dir / "evren-quota.json",
    )

    items = load_route_items(data_path)
    effective_run_cap = resolve_run_token_cap(
        len(items),
        per_item_token_cap=quota_policy.per_item_token_cap,
        per_run_token_cap=quota_policy.per_run_token_cap,
    )
    tiers = filter_tiers(load_tier_pricing(models_path), tiers_filter)
    started_at = now()
    run_dir = runs_dir / f"collect-{build_run_id(started_at, sha256_file(config_path))}"
    run_dir.mkdir(parents=True, exist_ok=True)
    telemetry_writer = JsonlTelemetryWriter(run_dir / "collect-telemetry.jsonl")

    internal_key = f"sk-collector-{secrets.token_urlsafe(16)}"
    gateway_cfg = load_runtime_config(
        gateway_yaml=run_dir / "no-gateway.yaml", models_yaml=models_path
    ).model_copy(
        update={
            "telemetry_path": run_dir / "gateway-telemetry.jsonl",
            "api_keys": [
                ApiKeyPolicy(
                    key=internal_key,
                    tenant="oracle-collector",
                    rpm_limit=1_000_000,
                    daily_budget_usd=1e12,
                )
            ],
        }
    )
    upstream = UpstreamClient(
        base_url=base_url, api_key=api_key, timeout_s=timeout_s, transport=transport
    )
    app = create_app(config=gateway_cfg, upstream_client=upstream)

    async def _run() -> CollectResult:
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://gateway/v1",
                headers={"Authorization": f"Bearer {internal_key}"},
                timeout=timeout_s + 30.0,
            ) as client:
                return await collect_outputs(
                    items,
                    tiers,
                    store,
                    client=client,
                    sampling_params=sampling_params,
                    tier_sampling_params=tier_sampling_params,
                    repeats=repeats,
                    base_seed=seed,
                    concurrency=concurrency,
                    retry_policy=retry_policy,
                    quota_policy=quota_policy,
                    telemetry_writer=telemetry_writer,
                    sleep=sleep,
                    now=now,
                    default_body=gateway_cfg.default_body,
                    key_version=key_version,
                    request_logprobs=request_logprobs,
                    top_logprobs=top_logprobs,
                )
        finally:
            await upstream.aclose()

    result = asyncio.run(_run())

    (run_dir / "collect_result.json").write_text(
        result.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    manifest = create_manifest(
        config_path=config_path,
        models_yaml_sha256=sha256_file(models_path),
        data_version=str(cfg.get("data_version", "unknown")),
        data_path=data_path,
        key_version=key_version,
        store_path=store.root_dir.as_posix(),
        models=[
            ModelEntry(
                tier=name,
                name=tier.name,
                revision=result.revisions.get(name, tier.revision),
                quantization=tier.quantization,
                server=tier.server,
                price_per_1m_in_usd=tier.price_per_1m_in_usd,
                price_per_1m_out_usd=tier.price_per_1m_out_usd,
                currency="CR",
            )
            for name, tier in tiers.items()
        ],
        prompt_version=str(cfg.get("prompt_version", "v0.1")),
        scorer_version=str(cfg.get("scorer_version", SCORER_VERSION)),
        seed=seed,
        server_settings={
            "upstream_base_url": base_url,
            "selected_tiers": list(tiers),
            "sampling_params": sampling_params,
            "tier_sampling_params": tier_sampling_params,
            "default_body": gateway_cfg.default_body,
            "tier_extra_body": {name: tier.extra_body for name, tier in tiers.items()},
            "request_logprobs": request_logprobs,
            "top_logprobs": top_logprobs,
            "repeats": repeats,
            "concurrency": concurrency,
            "max_retries": retry_policy.max_retries,
            "retry_base_delay_s": retry_policy.base_delay_s,
            "retry_max_delay_s": retry_policy.max_delay_s,
            "max_total_wait_s": retry_policy.max_total_wait_s,
            "retry_jitter_ratio": retry_policy.jitter_ratio,
            "capacity_window_size": retry_policy.capacity_window_size,
            "capacity_failure_rate_threshold": retry_policy.capacity_failure_rate_threshold,
            "daily_token_quota": quota_policy.daily_token_quota,
            "cached_input_weight": quota_policy.cached_input_weight,
            "per_item_token_cap": quota_policy.per_item_token_cap,
            "per_run_token_cap": effective_run_cap,
            "quota_used_today_input": quota_used_today,
            "cost_currency": "CR (EVREN credits) stored in cost.usd",
        },
        cost=CostSummary(
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            usd=result.credits_charged,
        ),
        outputs=[
            str(store.root_dir),
            "collect_result.json",
            "collect-telemetry.jsonl",
            "gateway-telemetry.jsonl",
        ],
        created_at=started_at,
    )
    write_manifest(manifest, run_dir / "manifest.json")
    logger.info(
        "Collected %d outputs (%d skipped, %d failed, quota=%d, capacity=%d) into %s",
        result.written,
        result.skipped,
        result.failed,
        result.skipped_for_quota,
        result.skipped_for_capacity,
        run_dir,
    )
    return run_dir
