"""Command-line entrypoint for SAYZEK-ATP (`sayzek eval run <config.yaml>`)."""

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path

from sayzek import __version__
from sayzek.sim import CollectError, RevisionDriftError, run_experiment_from_config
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
            run_dir = run_collection_from_config(
                args.config,
                env_file=args.env_file,
                quota_used_today=args.quota_used_today,
            )
        except (FileNotFoundError, KeyError, ValueError, CollectError, RevisionDriftError) as exc:
            logger.error("Collection failed for %s: %s", args.config, exc)
            return 1
        logger.info("Collection outputs written to %s", run_dir)
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
