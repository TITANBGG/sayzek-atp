"""Capacity-resilient collection wrapper around `run_collection_from_config` (Kart E)."""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from sayzek.config import load_yaml_config
from sayzek.sim import CollectError, CollectResult, RevisionDriftError, parse_tiers_arg
from sayzek.sim.collect import next_evren_quota_reset, run_collection_from_config

logger = logging.getLogger(__name__)

# Transient upstream throttling: 503 (model at capacity) and 429 (rate limit, EVREN
# `fair_share_limit_exceeded`, surfaced by the gateway as `upstream_rate_limited`). Both are
# worth a wrapper-level sleep and resume; persistent throttling is bounded by
# `wrapper_max_stall_s`.
_CAPACITY_STATUS_CODES: frozenset[int] = frozenset({429, 503})
_CAPACITY_MARKERS: tuple[str, ...] = (
    "capacity_wait_exceeded_max_total_wait",
    "HTTP 503",
    "HTTP 429",
    "model_capacity_exhausted",
    "upstream_overloaded",
    "upstream_rate_limited",
    "fair_share_limit_exceeded",
)

DEFAULT_WRAPPER_WAIT_S = 300.0
DEFAULT_WRAPPER_MAX_WAIT_S = 1800.0
DEFAULT_WRAPPER_MAX_STALL_S = 21600.0  # 6 hours

StopReason = Literal[
    "complete",
    "revision_drift",
    "capacity_stall_exceeded",
    "quota",
    "error",
]


class CollectionRunner(Protocol):
    """Callable matching `run_collection_from_config` for resilient retries."""

    def __call__(
        self,
        config_path: Path,
        *,
        env_file: Path = Path(".env"),
        quota_used_today: int | None = None,
        tiers_filter: Sequence[str] | None = None,
    ) -> Path: ...


@dataclass(frozen=True)
class WrapperConfig:
    """Restart policy read from `collect.wrapper_*` fields in the experiment YAML."""

    wait_s: float = DEFAULT_WRAPPER_WAIT_S
    max_wait_s: float = DEFAULT_WRAPPER_MAX_WAIT_S
    max_stall_s: float = DEFAULT_WRAPPER_MAX_STALL_S


class ResilientRunSummary(BaseModel):
    """Aggregate result returned by `run_resilient_collection`."""

    attempts: int
    run_dirs: list[Path] = Field(default_factory=list)
    stop_reason: StopReason
    detail: str | None = None
    exit_code: int


def load_wrapper_config(config_path: Path) -> WrapperConfig:
    """Read and validate exponential backoff and stall settings from `config_path`."""
    cfg = load_yaml_config(config_path)
    raw_collect = cfg.get("collect")
    collect_cfg = raw_collect if isinstance(raw_collect, Mapping) else {}
    wait_s = float(collect_cfg.get("wrapper_wait_s", DEFAULT_WRAPPER_WAIT_S))
    raw_max_wait = collect_cfg.get("wrapper_max_wait_s")
    max_wait_s = (
        float(raw_max_wait) if raw_max_wait is not None else max(wait_s, DEFAULT_WRAPPER_MAX_WAIT_S)
    )
    max_stall_s = float(collect_cfg.get("wrapper_max_stall_s", DEFAULT_WRAPPER_MAX_STALL_S))
    if wait_s < 0.0:
        msg = f"collect.wrapper_wait_s must be >= 0, got {wait_s}"
        raise ValueError(msg)
    if max_wait_s < wait_s:
        msg = f"collect.wrapper_max_wait_s ({max_wait_s}) must be >= wrapper_wait_s ({wait_s})"
        raise ValueError(msg)
    if max_stall_s < 0.0:
        msg = f"collect.wrapper_max_stall_s must be >= 0, got {max_stall_s}"
        raise ValueError(msg)
    return WrapperConfig(wait_s=wait_s, max_wait_s=max_wait_s, max_stall_s=max_stall_s)


def compute_backoff_wait(wait_s: float, max_wait_s: float, consecutive_no_progress: int) -> float:
    """Compute bounded exponential sleep duration `min(wait_s * 2^k, max_wait_s)`."""
    if consecutive_no_progress <= 0:
        return min(wait_s, max_wait_s)
    scaled = wait_s * (2.0**consecutive_no_progress)
    return min(scaled, max_wait_s)


def is_capacity_collect_error(exc: CollectError) -> bool:
    """Return True when a raised `CollectError` is transient upstream throttling (429/503)."""
    if exc.capacity_trip or exc.status_code in _CAPACITY_STATUS_CODES:
        return True
    text = str(exc)
    return any(marker in text for marker in _CAPACITY_MARKERS)


def classify_collect_result(result: CollectResult) -> tuple[str, str | None]:
    """Classify a `CollectResult` into `complete`, `capacity`, `quota`, or `error`."""
    if result.stopped_for_capacity:
        return ("capacity", result.capacity_stop_reason or "stopped_for_capacity")
    if result.failed > 0:
        if result.failures and all(
            any(marker in entry for marker in _CAPACITY_MARKERS) for entry in result.failures
        ):
            return ("capacity", "all_failures_capacity_429_503")
        return ("error", f"{result.failed} non-capacity failure(s)")
    if result.stopped_for_quota:
        return ("quota", result.quota_stop_reason or "stopped_for_quota")
    return ("complete", None)


def _invoke_runner(
    runner: CollectionRunner,
    config_path: Path,
    *,
    env_file: Path,
    quota_used_today: int | None,
    tiers_filter: Sequence[str] | None,
) -> Path:
    if tiers_filter is None:
        return runner(config_path, env_file=env_file, quota_used_today=quota_used_today)
    return runner(
        config_path,
        env_file=env_file,
        quota_used_today=quota_used_today,
        tiers_filter=tiers_filter,
    )


def _parse_reset_datetime(raw_iso: str | None, now_utc: datetime) -> datetime:
    if raw_iso:
        try:
            dt = datetime.fromisoformat(raw_iso.replace("Z", "+00:00"))
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
        except ValueError:
            logger.warning("Invalid next_quota_reset_at %r; using TSİ 03:00 schedule", raw_iso)
    return next_evren_quota_reset(now_utc)


def run_resilient_collection(
    config_path: Path,
    *,
    env_file: Path = Path(".env"),
    quota_used_today: int | None = None,
    tiers_filter: Sequence[str] | None = None,
    wait_for_quota_reset: bool = False,
    runner: CollectionRunner | None = None,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    monotonic: Callable[[], float] = time.monotonic,
) -> ResilientRunSummary:
    """Restart collection on capacity stops with progress reset, backoff, and stall timeout."""
    wrapper_cfg = load_wrapper_config(config_path)
    active_runner: CollectionRunner = runner or run_collection_from_config
    run_dirs: list[Path] = []
    attempts = 0
    consecutive_no_progress = 0
    last_progress_mono = monotonic()
    slept_since_progress_s = 0.0
    active_quota_used = quota_used_today

    def handle_capacity_retry(*, reason: str, made_progress: bool) -> ResilientRunSummary | None:
        nonlocal consecutive_no_progress, last_progress_mono, slept_since_progress_s
        if made_progress:
            consecutive_no_progress = 0
            last_progress_mono = monotonic()
            slept_since_progress_s = 0.0

        delay = compute_backoff_wait(
            wrapper_cfg.wait_s, wrapper_cfg.max_wait_s, consecutive_no_progress
        )
        stalled_s = max(max(0.0, monotonic() - last_progress_mono), slept_since_progress_s)
        exceeds_stall = stalled_s >= wrapper_cfg.max_stall_s or (
            stalled_s + delay > wrapper_cfg.max_stall_s
        )
        if exceeds_stall and (
            not made_progress or wrapper_cfg.max_stall_s == 0.0 or delay > wrapper_cfg.max_stall_s
        ):
            logger.error(
                "Aborting resilient collection after %.1fs without progress "
                "(max_stall_s=%.1fs): %s",
                stalled_s,
                wrapper_cfg.max_stall_s,
                reason,
            )
            return ResilientRunSummary(
                attempts=attempts,
                run_dirs=run_dirs,
                stop_reason="capacity_stall_exceeded",
                detail=reason,
                exit_code=2,
            )

        logger.warning(
            "Attempt %d stopped for capacity (%s, progress=%s, k=%d); sleeping %.1fs before resume",
            attempts,
            reason,
            made_progress,
            consecutive_no_progress,
            delay,
        )
        sleep(delay)
        slept_since_progress_s += delay
        consecutive_no_progress += 1
        return None

    while True:
        attempts += 1
        try:
            run_dir = _invoke_runner(
                active_runner,
                config_path,
                env_file=env_file,
                quota_used_today=active_quota_used,
                tiers_filter=tiers_filter,
            )
        except RevisionDriftError as exc:
            logger.error(
                "Aborting resilient collection on revision drift (Hard Gate 8) at attempt %d: %s",
                attempts,
                exc,
            )
            return ResilientRunSummary(
                attempts=attempts,
                run_dirs=run_dirs,
                stop_reason="revision_drift",
                detail=str(exc),
                exit_code=3,
            )
        except CollectError as exc:
            if is_capacity_collect_error(exc):
                halt = handle_capacity_retry(reason=str(exc), made_progress=False)
                if halt is not None:
                    return halt
                continue
            logger.error(
                "Aborting resilient collection on non-capacity error at attempt %d: %s",
                attempts,
                exc,
            )
            return ResilientRunSummary(
                attempts=attempts,
                run_dirs=run_dirs,
                stop_reason="error",
                detail=str(exc),
                exit_code=1,
            )
        except (FileNotFoundError, KeyError, ValueError, OSError) as exc:
            logger.error("Aborting resilient collection at attempt %d: %s", attempts, exc)
            return ResilientRunSummary(
                attempts=attempts,
                run_dirs=run_dirs,
                stop_reason="error",
                detail=str(exc),
                exit_code=1,
            )

        run_dirs.append(run_dir)
        result = CollectResult.model_validate_json(
            (run_dir / "collect_result.json").read_text(encoding="utf-8")
        )
        outcome, reason = classify_collect_result(result)
        if outcome == "complete":
            logger.info(
                "Resilient collection completed on attempt %d (written=%d, skipped=%d)",
                attempts,
                result.written,
                result.skipped,
            )
            return ResilientRunSummary(
                attempts=attempts,
                run_dirs=run_dirs,
                stop_reason="complete",
                detail=None,
                exit_code=0,
            )
        if outcome == "capacity":
            halt = handle_capacity_retry(
                reason=reason or "stopped_for_capacity",
                made_progress=result.written > 0,
            )
            if halt is not None:
                return halt
            continue
        if outcome == "quota":
            if not wait_for_quota_reset:
                logger.warning(
                    "Resilient collection stopped for quota (%s); next reset at %s",
                    reason,
                    result.next_quota_reset_at,
                )
                return ResilientRunSummary(
                    attempts=attempts,
                    run_dirs=run_dirs,
                    stop_reason="quota",
                    detail=reason,
                    exit_code=4,
                )
            current_utc = now()
            reset_dt = _parse_reset_datetime(result.next_quota_reset_at, current_utc)
            wait_seconds = max(0.0, (reset_dt - current_utc).total_seconds())
            logger.warning(
                "Quota reached (%s); sleeping %.1fs until %s before resume",
                reason,
                wait_seconds,
                reset_dt.isoformat(),
            )
            sleep(wait_seconds)
            consecutive_no_progress = 0
            last_progress_mono = monotonic()
            slept_since_progress_s = 0.0
            active_quota_used = None
            continue

        logger.error("Aborting resilient collection on non-capacity failure: %s", reason)
        return ResilientRunSummary(
            attempts=attempts,
            run_dirs=run_dirs,
            stop_reason="error",
            detail=reason,
            exit_code=1,
        )


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for the capacity-resilient collection wrapper."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path, help="Experiment YAML config path.")
    parser.add_argument("--env-file", type=Path, default=Path(".env"), help="Dotenv file path.")
    parser.add_argument(
        "--quota-used-today",
        type=int,
        default=None,
        help="Weighted EVREN tokens already consumed today.",
    )
    parser.add_argument(
        "--tiers",
        type=str,
        default=None,
        help="Optional comma-separated tier names to collect (e.g. small,medium).",
    )
    parser.add_argument(
        "--wait-for-quota-reset",
        action="store_true",
        help="Sleep until `next_quota_reset_at` (TSİ 03:00) and resume when daily quota is hit.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint running `run_resilient_collection`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    if args.quota_used_today is not None and args.quota_used_today < 0:
        logger.error("--quota-used-today must be >= 0 (got %s)", args.quota_used_today)
        return 1
    try:
        selected_tiers = parse_tiers_arg(args.tiers)
        summary = run_resilient_collection(
            args.config,
            env_file=args.env_file,
            quota_used_today=args.quota_used_today,
            tiers_filter=selected_tiers,
            wait_for_quota_reset=args.wait_for_quota_reset,
        )
    except (FileNotFoundError, KeyError, ValueError) as exc:
        logger.error("Resilient collection failed before start: %s", exc)
        return 1
    return summary.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
