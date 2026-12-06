"""Capacity-resilient collection wrapper around `run_collection_from_config` (Kart A)."""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from sayzek.config import load_yaml_config
from sayzek.sim import CollectError, CollectResult, RevisionDriftError, parse_tiers_arg
from sayzek.sim.collect import run_collection_from_config

logger = logging.getLogger(__name__)

_CAPACITY_MARKERS: tuple[str, ...] = (
    "capacity_wait_exceeded_max_total_wait",
    "HTTP 503",
    "model_capacity_exhausted",
    "upstream_overloaded",
)

StopReason = Literal[
    "complete",
    "revision_drift",
    "capacity_retries_exhausted",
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

    max_attempts: int = 5
    wait_s: float = 300.0


class ResilientRunSummary(BaseModel):
    """Aggregate result returned by `run_resilient_collection`."""

    attempts: int
    run_dirs: list[Path] = Field(default_factory=list)
    stop_reason: StopReason
    detail: str | None = None
    exit_code: int


def load_wrapper_config(config_path: Path) -> WrapperConfig:
    """Read and validate wrapper retry/wait parameters from `collect` in `config_path`."""
    cfg = load_yaml_config(config_path)
    raw_collect = cfg.get("collect")
    collect_cfg = raw_collect if isinstance(raw_collect, Mapping) else {}
    max_attempts = int(collect_cfg.get("wrapper_max_attempts", 5))
    wait_s = float(collect_cfg.get("wrapper_wait_s", 300.0))
    if max_attempts < 1:
        msg = f"collect.wrapper_max_attempts must be >= 1, got {max_attempts}"
        raise ValueError(msg)
    if wait_s < 0.0:
        msg = f"collect.wrapper_wait_s must be >= 0, got {wait_s}"
        raise ValueError(msg)
    return WrapperConfig(max_attempts=max_attempts, wait_s=wait_s)


def is_capacity_collect_error(exc: CollectError) -> bool:
    """Return True when a raised `CollectError` represents upstream capacity exhaustion (503)."""
    if exc.capacity_trip or exc.status_code == 503:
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
            return ("capacity", "all_failures_capacity_503")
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


def run_resilient_collection(
    config_path: Path,
    *,
    env_file: Path = Path(".env"),
    quota_used_today: int | None = None,
    tiers_filter: Sequence[str] | None = None,
    runner: CollectionRunner | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> ResilientRunSummary:
    """Restart collection on capacity stops while immediately halting on drift or fatal errors."""
    wrapper_cfg = load_wrapper_config(config_path)
    active_runner: CollectionRunner = runner or run_collection_from_config
    run_dirs: list[Path] = []

    for attempt in range(1, wrapper_cfg.max_attempts + 1):
        try:
            run_dir = _invoke_runner(
                active_runner,
                config_path,
                env_file=env_file,
                quota_used_today=quota_used_today,
                tiers_filter=tiers_filter,
            )
        except RevisionDriftError as exc:
            logger.error(
                "Aborting resilient collection on revision drift (Hard Gate 8) at attempt %d: %s",
                attempt,
                exc,
            )
            return ResilientRunSummary(
                attempts=attempt,
                run_dirs=run_dirs,
                stop_reason="revision_drift",
                detail=str(exc),
                exit_code=3,
            )
        except CollectError as exc:
            if is_capacity_collect_error(exc):
                if attempt < wrapper_cfg.max_attempts:
                    logger.warning(
                        "Attempt %d/%d stopped on capacity error (%s); sleeping %.1fs before retry",
                        attempt,
                        wrapper_cfg.max_attempts,
                        exc,
                        wrapper_cfg.wait_s,
                    )
                    sleep(wrapper_cfg.wait_s)
                    continue
                logger.error(
                    "Capacity retries exhausted after %d attempt(s): %s",
                    attempt,
                    exc,
                )
                return ResilientRunSummary(
                    attempts=attempt,
                    run_dirs=run_dirs,
                    stop_reason="capacity_retries_exhausted",
                    detail=str(exc),
                    exit_code=2,
                )
            logger.error(
                "Aborting resilient collection on non-capacity error at attempt %d: %s",
                attempt,
                exc,
            )
            return ResilientRunSummary(
                attempts=attempt,
                run_dirs=run_dirs,
                stop_reason="error",
                detail=str(exc),
                exit_code=1,
            )
        except (FileNotFoundError, KeyError, ValueError, OSError) as exc:
            logger.error("Aborting resilient collection at attempt %d: %s", attempt, exc)
            return ResilientRunSummary(
                attempts=attempt,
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
                "Resilient collection completed on attempt %d/%d (written=%d, skipped=%d)",
                attempt,
                wrapper_cfg.max_attempts,
                result.written,
                result.skipped,
            )
            return ResilientRunSummary(
                attempts=attempt,
                run_dirs=run_dirs,
                stop_reason="complete",
                detail=None,
                exit_code=0,
            )
        if outcome == "capacity":
            if attempt < wrapper_cfg.max_attempts:
                logger.warning(
                    "Attempt %d/%d stopped for capacity (%s); sleeping %.1fs before resume",
                    attempt,
                    wrapper_cfg.max_attempts,
                    reason,
                    wrapper_cfg.wait_s,
                )
                sleep(wrapper_cfg.wait_s)
                continue
            logger.error(
                "Capacity retries exhausted after %d attempt(s): %s",
                attempt,
                reason,
            )
            return ResilientRunSummary(
                attempts=attempt,
                run_dirs=run_dirs,
                stop_reason="capacity_retries_exhausted",
                detail=reason,
                exit_code=2,
            )
        if outcome == "quota":
            logger.warning(
                "Resilient collection stopped for quota (%s); next reset at %s",
                reason,
                result.next_quota_reset_at,
            )
            return ResilientRunSummary(
                attempts=attempt,
                run_dirs=run_dirs,
                stop_reason="quota",
                detail=reason,
                exit_code=4,
            )
        logger.error("Aborting resilient collection on non-capacity failure: %s", reason)
        return ResilientRunSummary(
            attempts=attempt,
            run_dirs=run_dirs,
            stop_reason="error",
            detail=reason,
            exit_code=1,
        )

    return ResilientRunSummary(  # pragma: no cover
        attempts=wrapper_cfg.max_attempts,
        run_dirs=run_dirs,
        stop_reason="capacity_retries_exhausted",
        detail="max_attempts reached",
        exit_code=2,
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
        )
    except (FileNotFoundError, KeyError, ValueError) as exc:
        logger.error("Resilient collection failed before start: %s", exc)
        return 1
    return summary.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
