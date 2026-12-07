"""Command-line entrypoint for SAYZEK-ATP (`sayzek eval run <config.yaml>`)."""

import argparse
import logging
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sayzek import __version__
from sayzek.cache.store import purge_false_hit_in_file
from sayzek.sim import (
    CollectError,
    RevisionDriftError,
    parse_tiers_arg,
    run_experiment_from_config,
)
from sayzek.sim.collect import run_collection_from_config

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(prog="sayzek", description="SAYZEK-ATP experiment CLI.")
    parser.add_argument("--version", action="version", version=f"sayzek-atp {__version__}")

    subparsers = parser.add_subparsers(dest="command")
    eval_parser = subparsers.add_parser("eval", help="Run offline or pilot evaluations.")
    eval_subparsers = eval_parser.add_subparsers(dest="eval_command")

    run_parser = eval_subparsers.add_parser("run", help="Execute an experiment YAML config.")
    run_parser.add_argument("config", type=Path, help="Path to the experiment YAML config.")

    collect_parser = eval_subparsers.add_parser(
        "collect", help="Collect oracle outputs from the upstream into the immutable store."
    )
    collect_parser.add_argument("config", type=Path, help="Path to the experiment YAML config.")
    collect_parser.add_argument(
        "--env-file", type=Path, default=Path(".env"), help="Dotenv file with upstream settings."
    )
    collect_parser.add_argument(
        "--quota-used-today",
        type=int,
        default=None,
        help="Weighted EVREN tokens already consumed today (read from EVREN dashboard before run).",
    )
    collect_parser.add_argument(
        "--tiers",
        type=str,
        default=None,
        help="Optional comma-separated tier names to collect (e.g. small,medium).",
    )

    cache_parser = subparsers.add_parser("cache", help="Semantic cache maintenance (ADR-006).")
    cache_subparsers = cache_parser.add_subparsers(dest="cache_command")
    false_hit = cache_subparsers.add_parser(
        "purge-false-hit",
        help="L7: delete a false-hit entry and its siblings from the same source request.",
    )
    false_hit.add_argument("--db", type=Path, required=True, help="Cache SQLite file.")
    false_hit.add_argument(
        "--entry-id", type=int, required=True, help="Entry id from telemetry `entry:<id>`."
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint running offline experiments or displaying help."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "eval" and args.eval_command == "run":
        try:
            run_dir = run_experiment_from_config(args.config)
        except (FileNotFoundError, KeyError, ValueError) as exc:
            logger.error("Experiment run failed for %s: %s", args.config, exc)
            return 1
        logger.info("Experiment outputs written to %s", run_dir)
        return 0

    if args.command == "eval" and args.eval_command == "collect":
        if args.quota_used_today is not None and args.quota_used_today < 0:
            logger.error("--quota-used-today must be >= 0 (got %s)", args.quota_used_today)
            return 1
        try:
            selected_tiers = parse_tiers_arg(args.tiers)
            collect_kwargs: dict[str, Any] = {
                "env_file": args.env_file,
                "quota_used_today": args.quota_used_today,
            }
            if selected_tiers is not None:
                collect_kwargs["tiers_filter"] = selected_tiers
            run_dir = run_collection_from_config(args.config, **collect_kwargs)
        except (FileNotFoundError, KeyError, ValueError, CollectError, RevisionDriftError) as exc:
            logger.error("Collection failed for %s: %s", args.config, exc)
            return 1
        logger.info("Collection outputs written to %s", run_dir)
        return 0

    if args.command == "cache" and args.cache_command == "purge-false-hit":
        try:
            removed = purge_false_hit_in_file(args.db, args.entry_id)
        except (FileNotFoundError, sqlite3.Error) as exc:
            logger.error("False-hit purge failed: %s", exc)
            return 1
        if removed == 0:
            logger.error("No cache entry %s in %s", args.entry_id, args.db)
            return 1
        logger.info("Purged %d cache entries (entry %s and siblings)", removed, args.entry_id)
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
