"""Task-type routing baseline and policy-aware test sizing on TR-RouteBench train/val.

Offline only: reads oracle scores, saved router decisions and the immutable output store.
It never calls a model and never reads the test split.

The baseline maps each task package to one tier: the cheapest tier whose mean `train` score is
within `MARGIN_POINTS` of the large tier. It knows the package label, which a deployed router
does not, so it shows how much of a router's gain task type alone explains.

The sizing table applies the PREREG section 4c formula to each policy versus always-large.
Section 4c itself uses small versus large; the other rows are a sensitivity analysis and do not
change the preregistered rule.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from scripts.faz1_val_analysis import (
    MARGIN_POINTS,
    StoreContext,
    _add_common,
    _create_out_dirs,
    _write_json,
    build_store_context,
    load_trainval_items,
    read_jsonl,
)

from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.baselines import _record_cost_usd, binary_auroc
from sayzek.sim.cost import PREREG_TRAFFIC_WEIGHTS, restrict_weights
from sayzek.sim.sizing import FinalTestSizeDecision, final_test_size_from_val
from sayzek.sim.splits import connected_component_ids
from sayzek.stats.tests import paired_bootstrap_ci

logger = logging.getLogger(__name__)

# item_id -> tier -> score per repeat
RepeatScores = Mapping[str, Mapping[str, Sequence[float]]]
# policy name -> item_id -> tier
Policies = Mapping[str, Mapping[str, str]]
B1 = "B1_large"
RULE = "B3_package_rule"
ROUTER = "B3c_two_stage"
FIRST_REPEAT = 0


def select_package_rule(items: Sequence[RouteItem], scores: RepeatScores) -> dict[str, str]:
    """Pick, per package, the cheapest tier within the margin of the large tier's mean score."""
    rule: dict[str, str] = {}
    for package in sorted({it.package for it in items}):
        means = {}
        for tier in DEFAULT_TIER_ORDER:
            values = [s for it in items if it.package == package for s in scores[it.item_id][tier]]
            means[tier] = sum(values) / len(values)
        floor = means["large"] - MARGIN_POINTS
        rule[package] = next(tier for tier in DEFAULT_TIER_ORDER if means[tier] >= floor)
    return rule


def task_type_probability(
    train: Sequence[RouteItem], small_is_enough: Mapping[str, bool], items: Sequence[RouteItem]
) -> dict[str, float]:
    """Score questions only by how often `small` was enough for their package on train."""
    outcomes: dict[str, list[bool]] = defaultdict(list)
    for it in train:
        outcomes[it.package].append(small_is_enough[it.item_id])
    return {it.item_id: sum(outcomes[it.package]) / len(outcomes[it.package]) for it in items}


def macro_scale(items: Sequence[RouteItem]) -> list[float]:
    """Per-item factors that turn a plain mean into the PREREG traffic-weighted macro mean."""
    counts = Counter(it.package for it in items)
    weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, counts)
    return [len(items) * weights[it.package] / counts[it.package] for it in items]


def compare_policies(
    items: Sequence[RouteItem],
    scores: RepeatScores,
    costs: Mapping[tuple[str, str], float],
    policies: Policies,
    *,
    n_resamples: int = 10_000,
) -> dict[str, dict[str, Any]]:
    """Score each policy on the first repeat and compare it with B1 by component bootstrap."""
    scale = macro_scale(items)
    components = connected_component_ids(items)
    cluster_ids = [str(components[it.item_id]) for it in items]

    def values(policy: str) -> list[float]:
        return [
            f * scores[it.item_id][policies[policy][it.item_id]][FIRST_REPEAT]
            for f, it in zip(scale, items, strict=True)
        ]

    def difference(a: str, b: str) -> dict[str, float]:
        ci = paired_bootstrap_ci(
            values(a), values(b), n_resamples=n_resamples, cluster_ids=cluster_ids
        )
        return {"mean": ci.mean_diff, "ci95_lower": ci.ci_low, "ci95_upper": ci.ci_high}

    def total_cost(policy: str) -> float:
        return sum(costs[it.item_id, policies[policy][it.item_id]] for it in items)

    b1_cost = total_cost(B1)
    rows: dict[str, dict[str, Any]] = {}
    for name, choices in policies.items():
        cost = total_cost(name)
        rows[name] = {
            "macro": sum(values(name)) / len(items),
            "response_cost_cr": cost,
            "cost_saving_vs_b1_pct": 100.0 * (1.0 - cost / b1_cost),
            "tier_counts": dict(sorted(Counter(choices[it.item_id] for it in items).items())),
            "b1_minus_policy": difference(B1, name),
        }
        if ROUTER in policies and name == RULE:
            rows[name]["router_minus_rule"] = difference(ROUTER, RULE)
    return rows


def size_by_policy(
    items: Sequence[RouteItem], scores: RepeatScores, policies: Policies
) -> dict[str, FinalTestSizeDecision]:
    """Apply the section 4c sizing formula to every policy versus the large tier."""
    large = [scores[it.item_id]["large"][FIRST_REPEAT] for it in items]
    return {
        name: final_test_size_from_val(
            items, [scores[it.item_id][choices[it.item_id]][FIRST_REPEAT] for it in items], large
        )
        for name, choices in policies.items()
        if name != B1
    }


def _tier_costs(
    items: Sequence[RouteItem], ctx: StoreContext, repeat_idx: int = FIRST_REPEAT
) -> dict[tuple[str, str], float]:
    return {
        (it.item_id, tier): _record_cost_usd(ctx.record(it, tier, repeat_idx), ctx.tiers[tier])
        for it in items
        for tier in DEFAULT_TIER_ORDER
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Fit the package rule on train, then report train and val comparisons."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    _add_common(parser)
    parser.add_argument(
        "--labels",
        type=Path,
        default=Path("runs/oracle-labels-v1draft4-scorer14-20261210/oracle_labels.jsonl"),
    )
    parser.add_argument(
        "--finalist", type=Path, default=Path("runs/auroc-finalist-20261217/finalist.json")
    )
    args = parser.parse_args(argv)

    train, val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    labeled = [row for row in read_jsonl(args.labels) if row["status"] == "labeled"]
    scores = {row["item_id"]: row["repeat_scores_by_tier"] for row in labeled}
    small_is_enough = {row["item_id"]: row["oracle_label"] == "small" for row in labeled}
    decisions = json.loads(args.finalist.read_text(encoding="utf-8"))["decisions"]
    ctx = build_store_context(args.config, args.models, args.store)
    splits = {
        name: [it for it in items if it.item_id in scores]
        for name, items in (("train", train), ("val", val))
    }
    if {it.item_id for it in splits["val"]} != set(decisions):
        raise SystemExit("Router decisions do not match the scored validation items")
    rule = select_package_rule(splits["train"], scores)

    _create_out_dirs(args.out_dir, ("",))
    payload: dict[str, Any] = {
        "package_rule": rule,
        "rule_fitted_on": "train, mean of three repeats, cheapest tier within 3 points of large",
        "test_split_read": False,
        "api_calls": 0,
        "comparison_items": "deferred (ADR-010)",
    }
    for name, items in splits.items():
        policies: dict[str, dict[str, str]] = {
            "B0_small": {it.item_id: "small" for it in items},
            B1: {it.item_id: "large" for it in items},
            RULE: {it.item_id: rule[it.package] for it in items},
        }
        if name == "val":
            policies[ROUTER] = {item_id: row[0] for item_id, row in decisions.items()}
        payload[name] = {
            "n_items": len(items),
            "policies": compare_policies(items, scores, _tier_costs(items, ctx), policies),
        }
        if name == "val":
            truth = [small_is_enough[it.item_id] for it in items]
            by_type = task_type_probability(splits["train"], small_is_enough, items)
            payload["val_small_is_enough_auroc"] = {
                "router": binary_auroc(truth, [decisions[it.item_id][1] for it in items]),
                "task_type_only": binary_auroc(truth, [by_type[it.item_id] for it in items]),
            }
            payload["val_test_size_vs_large"] = {
                k: asdict(v) for k, v in size_by_policy(items, scores, policies).items()
            }
    _write_json(args.out_dir / "package_baseline.json", payload)
    logger.info("package-baseline done: rule=%s", rule)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
