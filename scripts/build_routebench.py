"""CLI runner for Faz 1.2 TR-RouteBench v1 draft generation, backup, and datasheet."""

from __future__ import annotations

import argparse
import asyncio
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import get_args

from sayzek.sim.routebench import (
    DEFAULT_MODEL,
    DEFAULT_SEED,
    GenerationConfig,
    PackageName,
    generate_routebench_draft,
    resolve_evren_credentials,
)

logger = logging.getLogger(__name__)

_ALL_PACKAGES: tuple[PackageName, ...] = get_args(PackageName)


def _parse_packages(raw: Sequence[str] | None) -> tuple[PackageName, ...] | None:
    if not raw:
        return None
    valid = set(_ALL_PACKAGES)
    selected: list[PackageName] = []
    for name in raw:
        if name not in valid:
            msg = f"Unknown package {name!r}; expected one of {sorted(valid)}"
            raise argparse.ArgumentTypeError(msg)
        for candidate in _ALL_PACKAGES:
            if candidate == name and candidate not in selected:
                selected.append(candidate)
    return tuple(selected)


def main(argv: Sequence[str] | None = None) -> int:
    """Build or resume TR-RouteBench v1 draft via EVREN and exit non-zero on failure."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__ or "Build TR-RouteBench v1 draft.")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=Path("data/routebench/v1_draft.jsonl"))
    parser.add_argument(
        "--numeric-specs",
        type=Path,
        default=Path("data/routebench/numeric_specs_v1.jsonl"),
    )
    parser.add_argument(
        "--checkpoint-dir",
        type=Path,
        default=Path("runs/routebench-v1-checkpoints"),
    )
    parser.add_argument("--backup-root", type=Path, default=Path("runs/backups/routebench"))
    parser.add_argument(
        "--datasheet",
        type=Path,
        default=Path("data/routebench/DATASHEET.md"),
    )
    parser.add_argument("--limit-per-package", type=int, default=None)
    parser.add_argument("--packages", nargs="+", default=None)
    parser.add_argument("--base-dataset", type=Path, default=None)
    parser.add_argument("--regen-packages", nargs="+", default=None)
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--temperature", type=float, default=0.65)
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args(argv)

    if (args.base_dataset is None) != (args.regen_packages is None):
        parser.error("--base-dataset and --regen-packages must be provided together")

    base_url, api_key = resolve_evren_credentials(args.env_file)
    packages = _parse_packages(args.packages)
    regen_packages = _parse_packages(args.regen_packages)
    cfg = GenerationConfig(
        base_url=base_url,
        api_key=api_key,
        model=args.model,
        seed=args.seed,
        out_path=args.out,
        numeric_specs_path=args.numeric_specs,
        checkpoint_dir=args.checkpoint_dir,
        backup_root=args.backup_root,
        datasheet_path=args.datasheet,
        limit_per_package=args.limit_per_package,
        packages=packages,
        base_dataset_path=args.base_dataset,
        regen_packages=regen_packages,
        concurrency=args.concurrency,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
    )
    result = asyncio.run(generate_routebench_draft(cfg))
    logger.info("routebench_generation_summary %s", result.model_dump_json())
    if result.stopped_for_capacity or result.failed_components > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
