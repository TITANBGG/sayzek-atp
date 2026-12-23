"""Check or export the inputs of `make reproduce` that are not in the repository.

`check-store` reads the stored answers of every scored train/val question, for all tiers and the
repeats of every experiment in the plan, and compares their joint hash with the plan. `export`
copies the listed inputs under `runs/` and exactly those answers into a new folder with the same
layout, so a clean checkout only needs that folder. Answers of other questions are neither read
nor copied.
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import yaml
from scripts.faz1_val_analysis import build_store_context, is_scored, judged_scores

from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.sim.b0_b1 import load_route_items
from sayzek.store import OutputRecord, compute_record_sha256

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Experiment:
    """Answers that the plan takes from one experiment; the plan may give only the repeats."""

    repeats: int
    tiers: Sequence[str] = DEFAULT_TIER_ORDER
    packages: Sequence[str] | None = None  # `None`: all
    data: str | None = None  # `None`: the question file of the store section


def _experiment(name: str, entry: int | Mapping[str, Any]) -> Experiment:
    if isinstance(entry, int):
        return Experiment(entry)
    if unknown := set(entry) - {field.name for field in fields(Experiment)}:
        msg = f"Unknown options of {name}: {sorted(unknown)}"
        raise ValueError(msg)
    return Experiment(**entry)


def scored_answers(plan: Mapping[str, Any], root: Path) -> list[OutputRecord]:
    """Stored answers that the plan needs; a missing one raises `KeyError` with its name."""
    store = plan["store"]
    judged = judged_scores(root / store["labels"])
    answers: list[OutputRecord] = []
    for config, entry in store["experiments"].items():
        experiment = _experiment(config, entry)
        ctx = build_store_context(Path(config), Path(store["models"]), root / store["root"])
        answers += [
            ctx.record(item, tier, repeat)
            for item in load_route_items(Path(experiment.data or store["data"]))
            if is_scored(item, judged)
            and (experiment.packages is None or item.package in experiment.packages)
            for tier in experiment.tiers
            for repeat in range(experiment.repeats)
        ]
    return answers


def answers_sha256(answers: Sequence[OutputRecord]) -> str:
    """Joint hash of the answers, independent of their order."""
    lines = sorted(f"{row.content_hash} {compute_record_sha256(row)}" for row in answers)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def check_store(plan: Mapping[str, Any], root: Path) -> int:
    """Compare the stored answers with the plan."""
    try:
        answers = scored_answers(plan, root)
    except KeyError as exc:
        logger.error("%s", exc.args[0])
        return 1
    digest = answers_sha256(answers)
    logger.info("%d answers, sha256 %s", len(answers), digest)
    expected = plan["store"]
    if len(answers) != expected["records"] or digest != expected["sha256"]:
        logger.error("The plan expects %d answers, %s", expected["records"], expected["sha256"])
        return 1
    return 0


def export(plan: Mapping[str, Any], root: Path, out_dir: Path) -> int:
    """Copy the inputs that a clean checkout does not have."""
    if out_dir.exists():
        msg = f"Refusing to reuse existing output directory: {out_dir}"
        raise SystemExit(msg)
    store = Path(plan["store"]["root"])
    paths = [Path(path) for path in plan["inputs"] if path.startswith("runs/")]
    paths += [
        store / row.content_hash[:2] / f"{row.content_hash}.parquet"
        for row in scored_answers(plan, root)
    ]
    for path in paths:
        (out_dir / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / path, out_dir / path)
    logger.info("Copied %d files to %s", len(paths), out_dir)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("check-store", "export"):
        command = commands.add_parser(name)
        command.add_argument("--plan", type=Path, required=True)
        command.add_argument(
            "--root", type=Path, default=Path("."), help="Folder that holds `runs/`"
        )
        if name == "export":
            command.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    plan = yaml.safe_load(args.plan.read_text(encoding="utf-8"))
    if args.command == "check-store":
        return check_store(plan, args.root)
    return export(plan, args.root, args.out_dir)


if __name__ == "__main__":
    raise SystemExit(main())
