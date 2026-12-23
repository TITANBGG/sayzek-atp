"""Compare every tier with thinking off and thinking on (stage 04).

The protocol in `docs/superpowers/specs/2026-12-23-thinking-modes-design.md` was fixed before the
new answers were collected. Only train and validation questions are used.

`prepare` writes the questions in collection order: scorable ones only, validation first, each
split shuffled, so that a run that stops early still leaves a random sample. With `--comparison`
it writes the questions that wait for a judge instead.

`analyze` compares the stored answers. An arm is a tier with one thinking mode, for example
`small/on`. All arms are compared on the questions that every arm answered.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import random
import re
import sys
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean
from typing import Any

import numpy as np

from sayzek.normalize import normalize_turkish
from sayzek.scoring import SCORER_VERSION
from sayzek.scoring.metrics import numeric_tolerance_score
from sayzek.sim.b0_b1 import (
    RouteItem,
    TierPricing,
    load_route_items,
    load_tier_pricing,
    score_item,
)
from sayzek.sim.splits import connected_component_ids
from sayzek.stats.tests import paired_bootstrap_ci
from sayzek.store import OutputRecord

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.faz1_val_analysis import build_store_context, read_jsonl  # noqa: E402
from scripts.t02_analysis import macro_factors, record_cost, record_score  # noqa: E402

logger = logging.getLogger(__name__)

type Obj = dict[str, Any]

SEED = 42
N_RESAMPLES = 10_000
WORKERS = 8
CHUNK = 100  # questions read by one worker at a time
DEFAULT_DATA = Path("data/routebench/train_val_1750_v1_draft4_numfix2.jsonl")
CONFIG_DIR = Path("configs/experiments")

# The thinking mode every tier has today (PREREG section 2, K4); the flipped run has the other.
CURRENT_MODE = {"small": "off", "medium": "off", "large": "on"}
FLIPPED = {"off": "on", "on": "off"}
CURRENT_REPEATS = (0, 1, 2)
PRIMARY = ("small/on", "large/on")
CONTRASTS = (
    PRIMARY,
    ("small/on", "small/off"),
    ("medium/on", "medium/off"),
    ("large/on", "large/off"),
    ("large/off", "small/off"),
    ("large/off", "medium/off"),
    ("large/on", "medium/on"),
)
MARGIN = 3.0  # points, from the PREREG quality margin
MAX_COST_RATIO = 0.6  # from the PREREG target of at least 40% lower cost
_NUMBER = re.compile(r"[+-]?\d+(?:[.,]\d+)*")


def split_items(items: Sequence[RouteItem], release_items_dir: Path) -> dict[str, list[RouteItem]]:
    """Return the validation and train items in id order; reject any other item."""
    splits: dict[str, list[RouteItem]] = {}
    remaining = {it.item_id: it for it in items}
    for split, name in (("val", "validation"), ("train", "train")):
        ids = {str(row["item_id"]) for row in read_jsonl(release_items_dir / f"{name}.jsonl")}
        splits[split] = [remaining.pop(item_id) for item_id in sorted(ids & set(remaining))]
    if remaining:
        msg = f"Items outside the train/validation release: {sorted(remaining)[:5]}"
        raise ValueError(msg)
    return splits


def collection_order(
    items: Sequence[RouteItem], release_items_dir: Path, *, comparison: bool = False
) -> list[RouteItem]:
    """Return one kind of item, validation first, each split in a fixed random order."""
    ordered: list[RouteItem] = []
    for split in split_items(items, release_items_dir).values():
        random.Random(SEED).shuffle(split)
        ordered += split
    return [it for it in ordered if (it.scorer_type == "rubric") == comparison]


def cmd_prepare(args: argparse.Namespace) -> None:
    """Write the questions in collection order to a new file."""
    ordered = collection_order(
        load_route_items(args.data), args.release_items_dir, comparison=args.comparison
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.writelines(it.model_dump_json() + "\n" for it in ordered)
    logger.info("Wrote %d questions to %s", len(ordered), args.out)


def stored_answers(
    source: tuple[Path, Path, Path], items: Sequence[RouteItem], tier: str, repeats: Sequence[int]
) -> dict[str, list[OutputRecord]]:
    """Return the stored repeats, without logprobs, of every item that has all of them."""
    ctx = build_store_context(*source)
    answers: dict[str, list[OutputRecord]] = {}
    for item in items:
        try:
            records = [ctx.record(item, tier, repeat) for repeat in repeats]
        except KeyError:
            continue
        answers[item.item_id] = [r.model_copy(update={"logprobs_json": None}) for r in records]
    return answers


def format_upper_bound(item: RouteItem, text: str) -> float:
    """Return 100 if the right number or label stands anywhere in the answer, else 0."""
    if score_item(item, text) == 100.0:
        return 100.0
    if item.scorer_type == "numeric":
        found = any(
            numeric_tolerance_score(number, item.gold_answer) == 100.0
            for number in _NUMBER.findall(text)
        )
    else:
        label = re.escape(normalize_turkish(item.gold_answer))
        found = re.search(rf"(?<!\w){label}(?!\w)", normalize_turkish(text)) is not None
    return 100.0 if found else 0.0


def reading(ci_low: float, ci_high: float, cost_ratio: float) -> str:
    """Apply the reading rules of the protocol to the primary contrast."""
    if ci_low >= -MARGIN:
        cheaper = cost_ratio <= MAX_COST_RATIO
        return f"small_on_within_margin_{'and' if cheaper else 'not'}_cheaper"
    return "large_better_beyond_thinking" if ci_high < -MARGIN else "inconclusive"


def answer_scores(
    items: Sequence[RouteItem],
    answers: Mapping[str, Sequence[OutputRecord]],
    *,
    untruncated: bool = False,
) -> dict[str, float]:
    """Mean score of the repeats of every item, on request without those cut off at the limit.

    An item without any answer left gets no score.
    """
    scores = {}
    for it in items:
        used = [r for r in answers[it.item_id] if not (untruncated and r.finish_reason == "length")]
        if used:
            scores[it.item_id] = fmean(record_score(it, record) for record in used)
    return scores


def _macro(items: Sequence[RouteItem], values: Mapping[str, float]) -> float:
    factors = macro_factors(items)
    return fmean(factors[it.item_id] * values[it.item_id] for it in items)


def _package_means(items: Sequence[RouteItem], values: Mapping[str, float]) -> dict[str, float]:
    packages = sorted({it.package for it in items})
    return {p: fmean(values[it.item_id] for it in items if it.package == p) for p in packages}


def _arm_row(
    items: Sequence[RouteItem],
    answers: Mapping[str, Sequence[OutputRecord]],
    scores: Mapping[str, float],
    price: TierPricing,
) -> Obj:
    records = [record for it in items for record in answers[it.item_id]]
    latencies = [record.latency_ms for record in records]
    costs = {it.item_id: fmean(record_cost(r, price) for r in answers[it.item_id]) for it in items}
    short = [it for it in items if it.scorer_type in ("numeric", "label")]
    bounds = {
        it.item_id: fmean(format_upper_bound(it, r.response_text) for r in answers[it.item_id])
        for it in short
    }
    return {
        "score": _macro(items, scores),
        "packages": _package_means(items, scores),
        "format_upper_bound": _package_means(short, bounds),
        "cost_cr": _macro(items, costs),
        "tokens_out_mean": fmean(record.tokens_out for record in records),
        "latency_ms": {f"p{q}": float(np.percentile(latencies, q)) for q in (50, 95)},
        "n_answers": len(records),
        "empty": sum(not r.response_text.strip() and not r.tool_calls_json for r in records),
        "truncated": sum(record.finish_reason == "length" for record in records),
    }


def _contrast_row(
    items: Sequence[RouteItem],
    first: Mapping[str, float],
    second: Mapping[str, float],
    components: Mapping[str, int],
) -> Obj:
    items = [it for it in items if it.item_id in first and it.item_id in second]
    factors = macro_factors(items)
    ci = paired_bootstrap_ci(
        [factors[it.item_id] * first[it.item_id] for it in items],
        [factors[it.item_id] * second[it.item_id] for it in items],
        n_resamples=N_RESAMPLES,
        seed=SEED,
        cluster_ids=[str(components[it.item_id]) for it in items],
    )
    differences = {it.item_id: first[it.item_id] - second[it.item_id] for it in items}
    return {
        "diff": ci.mean_diff,
        "ci_low": ci.ci_low,
        "ci_high": ci.ci_high,
        "n_clusters": ci.n_clusters,
        "n_questions": len(items),
        "packages": _package_means(items, differences),
    }


def cmd_analyze(args: argparse.Namespace) -> None:
    """Compare the stored arms on common questions and write one JSON report."""
    tiers = args.tiers.split(",")
    if not {"small", "large"} <= set(tiers) <= set(CURRENT_MODE):
        msg = f"--tiers must hold small and large, and may hold medium: {tiers}"
        raise ValueError(msg)
    data = load_route_items(args.data)
    components = connected_component_ids(data)
    scorable = [it for it in data if it.scorer_type != "rubric"]
    prices = load_tier_pricing(args.models)
    new_repeats = tuple(range(args.flip_repeats))
    runs = (
        ((args.config, args.models, args.store), CURRENT_REPEATS, CURRENT_MODE),
        (
            (args.flip_config, args.models, args.flip_store),
            new_repeats,
            {tier: FLIPPED[mode] for tier, mode in CURRENT_MODE.items()},
        ),
    )
    chunks = [scorable[i : i + CHUNK] for i in range(0, len(scorable), CHUNK)]
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        reads = {
            f"{tier}/{modes[tier]}": [
                pool.submit(stored_answers, source, chunk, tier, repeats) for chunk in chunks
            ]
            for tier in tiers
            for source, repeats, modes in runs
        }
        answers = {
            arm: {item_id: found for read in parts for item_id, found in read.result().items()}
            for arm, parts in reads.items()
        }
        common = [it for it in scorable if all(it.item_id in found for found in answers.values())]
        groups = {"pooled": common, **split_items(common, args.release_items_dir)}
        scores, whole = (
            {arm: answer_scores(common, found, untruncated=cut) for arm, found in answers.items()}
            for cut in (False, True)
        )
        futures = [
            {
                f"{first} - {second}": {
                    group: pool.submit(_contrast_row, items, used[first], used[second], components)
                    for group, items in groups.items()
                }
                for first, second in CONTRASTS
                if first in answers and second in answers
            }
            for used in (scores, whole)
        ]
        contrasts, untruncated = (
            {
                name: {g: row.result() for g, row in by_group.items()}
                for name, by_group in rows.items()
            }
            for rows in futures
        )
    arms = {
        arm: {
            group: _arm_row(items, found, scores[arm], prices[arm.split("/")[0]])
            for group, items in groups.items()
        }
        for arm, found in answers.items()
    }
    name = " - ".join(PRIMARY)
    main_row = contrasts[name]["pooled"]
    cost_ratio = arms[PRIMARY[0]]["pooled"]["cost_cr"] / arms[PRIMARY[1]]["pooled"]["cost_cr"]
    report: Obj = {
        "protocol": "docs/superpowers/specs/2026-12-23-thinking-modes-design.md",
        "data_sha256": hashlib.sha256(args.data.read_bytes()).hexdigest(),
        "scorer_version": SCORER_VERSION,
        "agent_scoring": "first_step",
        "repeats": {"current": list(CURRENT_REPEATS), "flipped": list(new_repeats)},
        "bootstrap": {"n_resamples": N_RESAMPLES, "seed": SEED, "confidence": 0.95},
        "n_questions": {group: len(items) for group, items in groups.items()},
        "missing": {arm: len(scorable) - len(found) for arm, found in answers.items()},
        "primary": {
            "contrast": name,
            "cost_ratio": cost_ratio,
            "reading": reading(main_row["ci_low"], main_row["ci_high"], cost_ratio),
        },
        "arms": arms,
        "contrasts": contrasts,
        "untruncated_contrasts": untruncated,
    }
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    logger.info(
        "%s: %+.2f [%.2f; %.2f], cost ratio %.3f -> %s",
        name,
        main_row["diff"],
        main_row["ci_low"],
        main_row["ci_high"],
        cost_ratio,
        report["primary"]["reading"],
    )


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    prepare = commands.add_parser("prepare", help="Write the questions in collection order.")
    prepare.add_argument("--data", type=Path, default=DEFAULT_DATA)
    prepare.add_argument("--release-items-dir", type=Path, required=True)
    prepare.add_argument(
        "--comparison", action="store_true", help="The questions that wait for a judge instead."
    )
    prepare.add_argument("--out", type=Path, required=True)
    prepare.set_defaults(run=cmd_prepare)
    analyze = commands.add_parser("analyze", help="Compare the stored answers of all arms.")
    analyze.add_argument("--data", type=Path, default=DEFAULT_DATA)
    analyze.add_argument("--release-items-dir", type=Path, required=True)
    analyze.add_argument("--models", type=Path, default=Path("configs/models.yaml"))
    analyze.add_argument(
        "--config", type=Path, default=CONFIG_DIR / "routebench-v1-draft4-trainval-think.yaml"
    )
    analyze.add_argument("--store", type=Path, required=True)
    analyze.add_argument(
        "--flip-config",
        type=Path,
        default=CONFIG_DIR / "routebench-v1-draft4-numfix2-thinking-flip.yaml",
    )
    analyze.add_argument("--flip-store", type=Path, required=True)
    analyze.add_argument("--flip-repeats", type=int, choices=(1, 3), default=1)
    analyze.add_argument("--tiers", default="small,medium,large")
    analyze.add_argument("--out", type=Path, required=True)
    analyze.set_defaults(run=cmd_analyze)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    args.run(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
