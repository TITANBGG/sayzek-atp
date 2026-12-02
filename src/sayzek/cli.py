"""Command-line entrypoint for SAYZEK-ATP (`sayzek eval run <config.yaml>`)."""

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path

from sayzek import __version__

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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint; experiment execution is implemented in Phase 0 Task C.5."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "eval" and args.eval_command == "run":
        logger.info("Experiment runner skeleton invoked with config=%s", args.config)
        logger.error("`sayzek eval run` execution is not implemented yet (scheduled in Task C.5).")
        return 2

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
