"""Compare every tier with thinking off and thinking on (stage 04).

The protocol in `docs/superpowers/specs/2026-12-23-thinking-modes-design.md` was fixed before the
new answers were collected. Only train and validation questions are used.

`prepare` writes the questions in collection order: scorable ones only, validation first, each
split shuffled, so that a run that stops early still leaves a random sample.
"""

from __future__ import annotations

import argparse
import logging
import random
import sys
from collections.abc import Sequence
from pathlib import Path

from sayzek.sim.b0_b1 import RouteItem, load_route_items

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.faz1_val_analysis import read_jsonl  # noqa: E402

logger = logging.getLogger(__name__)

SEED = 42
DEFAULT_DATA = Path("data/routebench/train_val_1750_v1_draft4_numfix2.jsonl")


def collection_order(items: Sequence[RouteItem], release_items_dir: Path) -> list[RouteItem]:
    """Return the scorable items, validation first, each split in a fixed random order."""
    ordered: list[RouteItem] = []
    remaining = {it.item_id: it for it in items}
    for name in ("validation", "train"):
        ids = {str(row["item_id"]) for row in read_jsonl(release_items_dir / f"{name}.jsonl")}
        split = [remaining.pop(item_id) for item_id in sorted(ids & set(remaining))]
        random.Random(SEED).shuffle(split)
        ordered += split
    if remaining:
        msg = f"Items outside the train/validation release: {sorted(remaining)[:5]}"
        raise ValueError(msg)
    return [it for it in ordered if it.scorer_type != "rubric"]


def cmd_prepare(args: argparse.Namespace) -> None:
    """Write the questions in collection order to a new file."""
    ordered = collection_order(load_route_items(args.data), args.release_items_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.writelines(it.model_dump_json() + "\n" for it in ordered)
    logger.info("Wrote %d questions to %s", len(ordered), args.out)


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    prepare = commands.add_parser("prepare", help="Write the questions in collection order.")
    prepare.add_argument("--data", type=Path, default=DEFAULT_DATA)
    prepare.add_argument("--release-items-dir", type=Path, required=True)
    prepare.add_argument("--out", type=Path, required=True)
    prepare.set_defaults(run=cmd_prepare)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    args.run(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
