"""Oracle labels of the train and validation questions, straight from the answer store (Faz 1.3).

`label_oracle.py` checks the split against the full question file, which also holds the test
questions. This script checks it against the train/val release, so the test split stays unread.
The labelling rule itself is the same function: the cheapest tier with two right answers of three.

Another definition of the tiers only needs another experiment and model registry: the store finds
an answer by the request that produced it, not by the name of the tier.
"""

from __future__ import annotations

import argparse
import logging
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path

from scripts.faz1_val_analysis import build_store_context
from scripts.label_oracle import _load_score_overrides
from scripts.thinking_modes import CHUNK, DEFAULT_DATA, WORKERS, split_items

from sayzek.config import load_yaml_config
from sayzek.sim.b0_b1 import RouteItem, load_route_items
from sayzek.sim.baselines import ScoreOverrides
from sayzek.sim.oracle_pipeline import OracleItemLabel, build_oracle_labels

logger = logging.getLogger(__name__)


def label_items(
    source: tuple[Path, Path, Path], items: Sequence[RouteItem], judged: ScoreOverrides | None
) -> list[OracleItemLabel]:
    """Label questions from the stored repeats of an experiment, model registry and store.

    A comparison question without judge scores waits; its answers are not looked up.
    """
    ctx = build_store_context(*source)
    scored = {item_id for item_id, _, _ in judged or {}}
    waiting = {it.item_id for it in items if it.scorer_type == "rubric"} - scored
    labels, _ = build_oracle_labels(
        [it for it in items if it.item_id not in waiting],
        ctx.store,
        ctx.tiers,
        score_overrides=judged,
        verify_overwrite_guard=False,  # the store is only read
        **ctx.lookup_kwargs(),
    )
    deferred = [
        OracleItemLabel(
            item_id=it.item_id,
            package=it.package,
            scorer_type=it.scorer_type,
            status="deferred",
            defer_reason="rubric_scorer_pending",
        )
        for it in items
        if it.item_id in waiting
    ]
    return [*labels, *deferred]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--config", type=Path, required=True, help="Experiment of the answers")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--release-items-dir", type=Path, required=True)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument(
        "--score-overrides", type=Path, help="Judge scores; without them comparison is deferred"
    )
    parser.add_argument("--out-dir", type=Path, required=True, help="New folder")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Write `oracle_labels.jsonl` into a new folder."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    if args.out_dir.exists():
        raise FileExistsError(args.out_dir)
    items = load_route_items(args.data)
    split_items(items, args.release_items_dir)  # rejects any other question
    source = (args.config, Path(load_yaml_config(args.config)["models_config"]), args.store)
    judged = _load_score_overrides(args.score_overrides)

    chunks = [items[start : start + CHUNK] for start in range(0, len(items), CHUNK)]
    with ProcessPoolExecutor(max_workers=min(WORKERS, len(chunks))) as pool:
        parts = pool.map(label_items, repeat(source), chunks, repeat(judged))
        labels = [label for part in parts for label in part]

    args.out_dir.mkdir(parents=True)
    with (args.out_dir / "oracle_labels.jsonl").open("x", encoding="utf-8", newline="\n") as out:
        out.writelines(label.model_dump_json() + "\n" for label in labels)
    counts = Counter(label.oracle_label or label.status for label in labels)
    logger.info("%d questions: %s", len(labels), dict(counts.most_common()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
