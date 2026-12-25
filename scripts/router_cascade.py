"""Ablation C: start at the tier of the task-type rule, then escalate on low confidence.

Offline and on training questions only: the rule, the temperatures and the threshold of every fold
are learned on the other folds. The validation questions are loaded to prove that none of them is
in the training set; their answers and scores are not used.
Rules: docs/superpowers/specs/2026-12-25-router-cascade-design.md
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from typing import Any

from scripts.faz1_package_baseline import _tier_costs, select_package_rule
from scripts.faz1_router_improvement import build_grouped_folds
from scripts.faz1_val_analysis import (
    MARGIN_POINTS,
    StoreContext,
    _create_out_dirs,
    _write_json,
    add_routing_inputs,
    build_store_context,
    evaluates_test,
    first_step_overrides,
    load_trainval_items,
    read_jsonl,
)
from scripts.rq1_table import B1, RULE, ByTier, Paths, difference, summarise, write_csv

from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.baselines import logprob_confidence_from_record
from sayzek.sim.calibration import calibrate_non_large_temperatures

logger = logging.getLogger(__name__)

THRESHOLDS = tuple(step / 100 for step in range(50, 100, 5))  # the candidates of B4
SEED = 42
B4 = "B4_cascade"
ABLATION = "C_rule_cascade"


def cascade_paths(
    starts: Mapping[str, str], confidence: ByTier, threshold: float
) -> dict[str, list[str]]:
    """The tiers that every question tries, from its start until an answer is confident enough."""
    paths = {}
    for item_id, start in starts.items():
        path = [start]
        for tier in DEFAULT_TIER_ORDER[DEFAULT_TIER_ORDER.index(start) + 1 :]:
            if confidence[item_id, path[-1]] >= threshold:
                break
            path.append(tier)
        paths[item_id] = path
    return paths


def cheapest_threshold(
    items: Sequence[RouteItem],
    starts: Mapping[str, str],
    confidence: ByTier,
    scores: ByTier,
    costs: ByTier,
) -> float:
    """The registered choice of B4: the cheapest threshold close to large, else the best score."""
    large = summarise(items, {it.item_id: ["large"] for it in items}, scores, costs)["macro"]
    points = []
    for threshold in THRESHOLDS:
        row = summarise(items, cascade_paths(starts, confidence, threshold), scores, costs)
        points.append((threshold, row["macro"], row["cost_cr"]))
    close = [point for point in points if point[1] >= large - MARGIN_POINTS]
    if close:
        return min(close, key=lambda point: (point[2], -point[1], point[0]))[0]
    return max(points, key=lambda point: (point[1], -point[2], point[0]))[0]


def fold_confidence(
    learn: Sequence[RouteItem],
    items: Sequence[RouteItem],
    ctx: StoreContext,
    overrides: Mapping[tuple[str, str, int], float],
) -> tuple[dict[tuple[str, str], float], dict[str, float]]:
    """Confidence of the first answers with temperatures from `learn`, and those temperatures."""
    held_out: AbstractSet[str] = {it.item_id for it in items} - {it.item_id for it in learn}
    reports = calibrate_non_large_temperatures(
        learn,
        ctx.store,
        ctx.tiers,
        score_overrides=overrides,
        test_items=[it for it in items if it.item_id in held_out],
        **ctx.lookup_kwargs(),
    )
    temperatures = {tier: report.selected_temperature for tier, report in reports.items()}
    confidence = {
        (it.item_id, tier): logprob_confidence_from_record(
            it, tier, ctx.record(it, tier, 0), temperature=temperature
        )
        for it in items
        for tier, temperature in temperatures.items()
    }
    return confidence, temperatures


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    add_routing_inputs(parser)
    parser.add_argument("--folds", type=int, default=5)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Cross-validate the ablation and write its report and threshold curve."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    if evaluates_test(args.split_manifest):
        raise ValueError("The ablation is chosen on train; the test split must stay closed")
    train_all, _ = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    ids = {it.item_id for it in train_all}
    repeats = {
        row["item_id"]: row["repeat_scores_by_tier"]
        for row in read_jsonl(args.labels)
        if row["status"] == "labeled" and row["item_id"] in ids
    }
    items = [it for it in train_all if it.item_id in repeats]
    ctx = build_store_context(args.config, args.models, args.store)
    scores = {
        (it.item_id, tier): float(repeats[it.item_id][tier][0])
        for it in items
        for tier in DEFAULT_TIER_ORDER
    }
    costs = _tier_costs(items, ctx)
    judged = {
        (it.item_id, tier, repeat): float(score)
        for it in items
        if it.scorer_type == "rubric"
        for tier in DEFAULT_TIER_ORDER
        for repeat, score in enumerate(repeats[it.item_id][tier])
    }
    overrides = {**first_step_overrides(items, ctx), **judged}

    found: dict[str, dict[str, list[str]]] = {name: {} for name in (RULE, B4, ABLATION)}
    curve: dict[float, dict[str, list[str]]] = {threshold: {} for threshold in THRESHOLDS}
    folds = []
    for fold in build_grouped_folds(items, args.folds, SEED):
        learn = [items[i] for i in fold.train_indices]
        held = [items[i] for i in fold.validation_indices]
        confidence, temperatures = fold_confidence(learn, items, ctx, overrides)
        rule = select_package_rule(learn, repeats)
        # A package that the other folds do not know goes to large, the safe choice.
        by_rule = {it.item_id: rule.get(it.package, "large") for it in items}
        thresholds = {}
        for name, starts in ((B4, dict.fromkeys(by_rule, "small")), (ABLATION, by_rule)):
            thresholds[name] = cheapest_threshold(learn, starts, confidence, scores, costs)
            own = {it.item_id: starts[it.item_id] for it in held}
            found[name] |= cascade_paths(own, confidence, thresholds[name])
        held_starts = {it.item_id: by_rule[it.item_id] for it in held}
        found[RULE] |= {item_id: [tier] for item_id, tier in held_starts.items()}
        for threshold, paths in curve.items():
            paths |= cascade_paths(held_starts, confidence, threshold)
        folds.append(
            {
                "questions": len(held),
                "rule": rule,
                "temperatures": temperatures,
                "thresholds": thresholds,
            }
        )

    policies: dict[str, Paths] = {
        B1: {it.item_id: ["large"] for it in items},
        "always_medium": {it.item_id: ["medium"] for it in items},
        **found,
    }
    rows = {name: summarise(items, paths, scores, costs) for name, paths in policies.items()}

    def values(paths: Paths) -> list[float]:
        return [scores[it.item_id, paths[it.item_id][-1]] for it in items]

    def versus(paths: Paths, name: str) -> dict[str, float | None]:
        return difference(items, values(paths), values(policies[name]))

    differences = {
        f"C_minus_{name}": versus(policies[ABLATION], name) for name in policies if name != ABLATION
    }
    gain = differences[f"C_minus_{RULE}"]["ci_low"]
    useful = (
        gain is not None
        and gain > 0.0
        and rows[ABLATION]["cost_cr"] < rows["always_medium"]["cost_cr"]
    )
    curve_rows = []
    for threshold, paths in curve.items():
        row, diff = summarise(items, paths, scores, costs), versus(paths, RULE)
        escalated = sum(len(path) > 1 for path in paths.values())
        curve_rows.append(
            [
                threshold,
                row["macro"],
                f"{row['cost_cr']:.4f}",
                100.0 * escalated / len(items),
                *(diff[key] for key in ("mean", "ci_low", "ci_high")),
            ]
        )

    _create_out_dirs(args.out_dir, ("",))
    report: dict[str, Any] = {
        "split": "train",
        "questions": len(items),
        "folds": folds,
        "policies": rows,
        "differences": differences,
        "useful": useful,
    }
    _write_json(args.out_dir / "router_cascade.json", report)
    write_csv(
        args.out_dir / "policies.csv",
        ["policy", "macro", *rows[B1]["packages"], "cost_cr", "saving_vs_b1_pct"],
        [
            [
                name,
                row["macro"],
                *row["packages"].values(),
                f"{row['cost_cr']:.4f}",
                100.0 * (1.0 - row["cost_cr"] / rows[B1]["cost_cr"]),
            ]
            for name, row in rows.items()
        ],
    )
    write_csv(
        args.out_dir / "curve.csv",
        ["threshold", "macro", "cost_cr", "escalated_pct", "minus_rule", "ci_low", "ci_high"],
        curve_rows,
    )
    logger.info("Ablation C on %d training questions: useful=%s", len(items), useful)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
