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
from collections.abc import Awaitable, Callable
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
from sayzek.sim.b0_b1 import (
    RouteItem,
    TierPricing,
    effective_sampling_params,
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
)
from sayzek.store import ImmutableParquetStore, OutputRecord, compute_output_key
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


@dataclass(frozen=True)
class QuotaPolicy:
    """EVREN daily 10M token quota tracker resetting at TSİ 03:00 with cached-input weight."""

    daily_token_quota: int = 10_000_000
    cached_input_weight: float = 0.03
    per_run_token_cap: int | None = None
    used_today_tokens: float = 0.0
    quota_state_path: Path | None = None


class RevisionDriftError(RuntimeError):
    """Raised when the upstream model revision changes during a collection run."""


class CollectError(RuntimeError):
    """Raised when an upstream call fails permanently (non-retryable or retries exhausted)."""

    def __init__(self, message: str, *, retries: int = 0, wait_s: float = 0.0) -> None:
        super().__init__(message)
        self.retries = retries
        self.wait_s = wait_s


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
    fingerprints: dict[str, dict[str, int]] = Field(default_factory=dict)
    failures: list[str] = Field(default_factory=list)


def repeat_seed(base_seed: int, repeat_idx: int) -> int:
    """Deterministic per-repeat sampling seed."""
    return base_seed * 1000 + repeat_idx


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


def _parse_retry_wait_seconds(response: httpx.Response, now_utc: datetime) -> float | None:
    """Extract wait duration in seconds from HTTP `Retry-After` or JSON `resets_at`."""
    candidates: list[float] = []
    retry_after = response.headers.get("retry-after")
    if retry_after is not None:
        parsed_hdr = _parse_reset_value(retry_after, now_utc)
        if parsed_hdr is not None:
            candidates.append(parsed_hdr)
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
                candidates.append(parsed_reset)
    return max(candidates) if candidates else None


class _QuotaTracker:
    """Track daily EVREN token budget across TSİ 03:00 windows with atomic pre-call checks."""

    def __init__(self, policy: QuotaPolicy, now_utc: datetime) -> None:
        self.policy = policy
        self.window_start = evren_quota_window_start(now_utc)
        self.used_today = float(policy.used_today_tokens)
        self.run_used = 0.0
        self.stopped_reason: str | None = None
        if policy.quota_state_path is not None and policy.quota_state_path.exists():
            try:
                saved = json.loads(policy.quota_state_path.read_text(encoding="utf-8"))
                saved_window = saved.get("window_start")
                if saved_window == self.window_start.isoformat():
                    self.used_today = max(
                        self.used_today, float(saved.get("used_today_tokens", 0.0))
                    )
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                logger.warning("Ignoring malformed quota state file %s", policy.quota_state_path)
        self._save()

    def _save(self) -> None:
        path = self.policy.quota_state_path
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "window_start": self.window_start.isoformat(),
                    "used_today_tokens": self.used_today,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    def refresh_window(self, now_utc: datetime) -> None:
        """Reset daily counters automatically once clock crosses TSİ 03:00."""
        current_start = evren_quota_window_start(now_utc)
        if current_start > self.window_start:
            self.window_start = current_start
            self.used_today = 0.0
            self.run_used = 0.0
            self.stopped_reason = None
            self._save()

    def remaining_daily(self) -> float:
        """Return remaining EVREN daily token budget."""
        return float(self.policy.daily_token_quota) - self.used_today

    def can_start_call(self, now_utc: datetime) -> str | None:
        """Return stop reason if quota cap prevents starting a new upstream call."""
        self.refresh_window(now_utc)
        if self.stopped_reason is not None:
            return self.stopped_reason
        remaining = self.remaining_daily()
        if remaining <= 0.0:
            self.stopped_reason = "daily_quota_exhausted"
            return self.stopped_reason
        cap = self.policy.per_run_token_cap
        if cap is not None:
            if remaining < float(cap):
                self.stopped_reason = "remaining_daily_quota_below_per_run_cap"
                return self.stopped_reason
            if self.run_used >= float(cap):
                self.stopped_reason = "per_run_token_cap_reached"
                return self.stopped_reason
        return None

    def record_usage(self, effective_tokens: float, now_utc: datetime) -> None:
        """Record weighted token usage against the current daily window."""
        self.refresh_window(now_utc)
        self.used_today += effective_tokens
        self.run_used += effective_tokens
        self._save()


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
        if status == 200 and response is not None:
            parsed: Any = response.json()
            if not isinstance(parsed, dict):
                msg = "Upstream returned non-object JSON."
                raise CollectError(msg, retries=call_retries, wait_s=call_wait_s)
            return parsed, latency_ms, call_retries, call_wait_s
        if status != 0 and response is not None:
            detail = response.text[:200]
        if (status in RETRYABLE_STATUS or status == 0) and attempt < retry_policy.max_retries:
            attempt += 1
            base_exp = retry_policy.base_delay_s * (2.0 ** (attempt - 1))
            capped_exp = min(retry_policy.max_delay_s, base_exp)
            unit = max(0.0, min(1.0, jitter_fn(float(attempt))))
            backoff = capped_exp * (1.0 + retry_policy.jitter_ratio * unit)
            server_wait = (
                _parse_retry_wait_seconds(response, now())
                if response is not None and status in (429, 503)
                else None
            )
            delay = max(backoff, server_wait or 0.0)
            if call_wait_s + delay > retry_policy.max_total_wait_s:
                msg = (
                    f"HTTP {status} after {call_retries} retries "
                    f"(next wait {delay:.2f}s exceeds max_total_wait_s="
                    f"{retry_policy.max_total_wait_s:.2f}s): {detail}"
                )
                raise CollectError(msg, retries=call_retries, wait_s=call_wait_s)
            call_retries += 1
            call_wait_s += delay
            result.retries += 1
            result.retry_wait_s += delay
            await sleep(delay)
            continue
        msg = f"HTTP {status} after {call_retries} retries: {detail}"
        raise CollectError(msg, retries=call_retries, wait_s=call_wait_s)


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
) -> CollectResult:
    """Query every tier `repeats` times per item and write each output once to `store`.

    Per-tier overrides (e.g. thinking for one tier) are part of the store key. Only the final
    answer (`message.content`) is stored; reasoning text is not. When a daily/per-run quota
    policy trips before all items finish, remaining calls stop cleanly and can resume after TSİ
    03:00 without overwriting completed outputs.
    """
    result = CollectResult(revisions={})
    per_tier = tier_sampling_params or {}
    active_retry = retry_policy or RetryPolicy(max_retries=max_retries)
    active_quota = _QuotaTracker(quota_policy, now()) if quota_policy is not None else None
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
            active_quota.record_usage(weighted, now())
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
        params = effective_sampling_params(sampling_params, item, per_tier.get(tier_name))
        revision = result.revisions[tier_name]
        key = compute_output_key(
            prompt=item.prompt,
            model_revision=revision,
            sampling_params=params,
            repeat_idx=repeat_idx,
        )
        if store.exists(key):
            result.skipped += 1
            return
        payload = {
            "model": tier.name,
            "messages": [{"role": "user", "content": item.prompt}],
            **params,
            "seed": repeat_seed(base_seed, repeat_idx),
        }
        async with semaphore:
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
        observed = _pinned_revision(tier.name, body)
        if observed != revision:
            msg = f"Revision drift for {tier_name}: pinned {revision}, observed {observed}"
            raise RevisionDriftError(msg)

        fingerprint = _fingerprint(body)
        counts = result.fingerprints[tier_name]
        fp_key = fingerprint or "unknown"
        counts[fp_key] = counts.get(fp_key, 0) + 1
        choices = body.get("choices") or [{}]
        message = choices[0].get("message") or {}
        t_in, t_out, c_in, _w, credits = _record_usage(body)
        store.put(
            OutputRecord(
                content_hash=key,
                item_id=item.item_id,
                tier=tier_name,
                model_name=tier.name,
                model_revision=revision,
                sampling_params_json=json.dumps(
                    {**params, "seed": payload["seed"]}, sort_keys=True, ensure_ascii=False
                ),
                repeat_idx=repeat_idx,
                response_text=str(message.get("content") or ""),
                tokens_in=t_in,
                tokens_out=t_out,
                latency_ms=latency_ms,
                upstream_fingerprint=fingerprint,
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
    store = ImmutableParquetStore(Path(str(cfg["output_store_dir"])))
    runs_dir = Path(str(cfg.get("runs_dir", "runs")))
    seed = int(cfg.get("seed", 42))
    sampling_params, tier_sampling_params = load_sampling_config(cfg, config_path)
    raw_collect = cfg.get("collect") or {}
    collect_cfg = raw_collect if isinstance(raw_collect, dict) else {}
    repeats = int(collect_cfg.get("repeats", 3))
    concurrency = int(collect_cfg.get("concurrency", 8))
    max_retries = int(collect_cfg.get("max_retries", 8))
    timeout_s = float(collect_cfg.get("timeout_s", 300.0))

    retry_policy = RetryPolicy(
        max_retries=max_retries,
        base_delay_s=float(collect_cfg.get("retry_base_delay_s", 2.0)),
        max_delay_s=float(collect_cfg.get("retry_max_delay_s", 60.0)),
        max_total_wait_s=float(collect_cfg.get("max_total_wait_s", 300.0)),
        jitter_ratio=float(collect_cfg.get("retry_jitter_ratio", 0.25)),
    )
    raw_cap = collect_cfg.get("per_run_token_cap")
    raw_state = collect_cfg.get("quota_state_path")
    quota_policy = QuotaPolicy(
        daily_token_quota=int(collect_cfg.get("daily_token_quota", 10_000_000)),
        cached_input_weight=float(collect_cfg.get("cached_input_weight", 0.03)),
        per_run_token_cap=int(raw_cap) if raw_cap is not None else None,
        used_today_tokens=float(collect_cfg.get("used_today_tokens", 0.0)),
        quota_state_path=Path(str(raw_state)) if raw_state else runs_dir / "evren-quota.json",
    )

    items = load_route_items(data_path)
    tiers = load_tier_pricing(models_path)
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
                )
        finally:
            await upstream.aclose()

    result = asyncio.run(_run())

    (run_dir / "collect_result.json").write_text(
        result.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    manifest = create_manifest(
        config_path=config_path,
        data_version=str(cfg.get("data_version", "unknown")),
        data_path=data_path,
        models=[
            ModelEntry(
                tier=name,
                name=tier.name,
                revision=result.revisions.get(name, tier.revision),
                quantization=tier.quantization,
                server=tier.server,
            )
            for name, tier in tiers.items()
        ],
        prompt_version=str(cfg.get("prompt_version", "v0.1")),
        scorer_version=str(cfg.get("scorer_version", "v0.1")),
        seed=seed,
        server_settings={
            "upstream_base_url": base_url,
            "sampling_params": sampling_params,
            "tier_sampling_params": tier_sampling_params,
            "default_body": gateway_cfg.default_body,
            "repeats": repeats,
            "concurrency": concurrency,
            "max_retries": retry_policy.max_retries,
            "retry_base_delay_s": retry_policy.base_delay_s,
            "retry_max_delay_s": retry_policy.max_delay_s,
            "max_total_wait_s": retry_policy.max_total_wait_s,
            "retry_jitter_ratio": retry_policy.jitter_ratio,
            "daily_token_quota": quota_policy.daily_token_quota,
            "cached_input_weight": quota_policy.cached_input_weight,
            "per_run_token_cap": quota_policy.per_run_token_cap,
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
        "Collected %d outputs (%d skipped, %d failed, %d quota_skipped) into %s",
        result.written,
        result.skipped,
        result.failed,
        result.skipped_for_quota,
        run_dir,
    )
    return run_dir
