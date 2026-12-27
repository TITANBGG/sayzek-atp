"""RQ1 comparison table: every policy against B1 and against random routing.

All policies are scored on the same questions, first answers and traffic weights. A router is only
useful if it beats dealing out the same tiers at random, so every policy gets its own random
baselines, as expected values rather than one draw:

- same rate: the tier shares of the policy are spread over all questions;
- same rate per package: the shares are kept inside every package, so the task type is already used.

Offline: reads saved step outputs, labels and the output store. The policies are evaluated on the
validation questions, or on the opened test questions that `frozen_test.py` puts in their place.
Rules: docs/superpowers/specs/2026-12-23-baselines-reproduce-design.md
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import math
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from pathlib import Path
from statistics import fmean
from typing import Any

import numpy as np
from scripts.faz1_package_baseline import (
    _tier_costs,
    macro_scale,
    select_package_rule,
    task_type_probability,
)
from scripts.faz1_router_auroc import GRID
from scripts.faz1_val_analysis import (
    MARGIN_POINTS,
    REPEATS,
    StoreContext,
    _create_out_dirs,
    _write_json,
    add_routing_inputs,
    build_store_context,
    evaluates_test,
    load_embedding_cache,
    load_trainval_items,
    mean_prompt_tokens,
    read_jsonl,
)
from scripts.power_simulation import Sample, t_interval
from scripts.t02_analysis import record_cost, record_score

from sayzek.router import BaseRouter, EmbeddingLogisticRouter
from sayzek.router.types import DEFAULT_TIER_ORDER, TierCapabilities, load_tier_capabilities
from sayzek.scoring.oracle import UNSOLVABLE
from sayzek.sim.b0_b1 import RouteItem, TierPricing
from sayzek.sim.baselines import (
    ORACLE_REFERENCE_NAME,
    OfflineEvalResult,
    binary_auroc,
    pareto_frontier,
    quality_cost_auc,
)
from sayzek.sim.calibration import _routing_context_for_item
from sayzek.sim.cost import PREREG_TRAFFIC_WEIGHTS, restrict_weights
from sayzek.sim.splits import connected_component_ids
from sayzek.stats.tests import paired_bootstrap_ci
from sayzek.store import OutputRecord

logger = logging.getLogger(__name__)

# (item_id, tier) -> first-answer score, or response cost in CR
type ByTier = Mapping[tuple[str, str], float]
# item_id -> tiers tried in order; the last one gave the answer
type Paths = Mapping[str, Sequence[str]]
# (item_id, tier) -> first answer with its tokens, response time and server signature
type Answers = Mapping[tuple[str, str], OutputRecord]

B1 = "B1_large"
CASCADE = "B4_cascade"
B1_OFF = "B1_large_thinking_off"  # second reference of PREREG section 2 (K4)
SMALL_ON = "B0_small_thinking_on"  # if this is good enough, no router is needed
# Every tier alone in the thinking mode it does not have today; arms named as in `thinking_modes`.
FLIPPED_ARMS = {
    "small": (SMALL_ON, "small/on"),
    "medium": ("always_medium_thinking_on", "medium/on"),
    "large": (B1_OFF, "large/off"),
}
RULE = "task_type_rule"
PREDICTED = "task_type_rule_predicted"
RULE_WITH_MODES = "task_type_rule_with_modes"
PACKAGES = ("extraction", "numeric", "classification", "agent")
COMPARISON = "comparison"  # has a column only when a judge scored its answers
ORDER = (
    "B0_small",
    SMALL_ON,
    "always_medium",
    "always_medium_thinking_on",
    B1,
    B1_OFF,
    "B3a_routellm_bert",
    "B3b_knn_embedding",
    "B3c_rule_router",
    "B3c_embedding_lr",
    "B3c_two_stage",
    RULE,
    PREDICTED,
    RULE_WITH_MODES,
    CASCADE,
    "B6_oracle",
)
# These policies embed every prompt before they choose a tier. EVREN price list, 2026-12-23,
# off-peak: CR per million tokens of `qwen3-embedding-8b`.
USES_EMBEDDING = ("B3b_knn_embedding", "B3c_embedding_lr", "B3c_two_stage", PREDICTED)
EMBEDDING_PRICE = 0.037
CURVE_POLICIES = ("B0_small", "B3c_two_stage", CASCADE, "B6_oracle")
SAVING_TARGET = 0.40  # of the cost of B1, PREREG section 1
# Cost of an input token as a share of an output token of the same model. Only the written tokens
# take time in a single request; the EVREN price list says 0.3; the last one is the worst case.
INPUT_SHARES = {"output_only": 0.0, "price_list": 0.3, "equal": 1.0}


# --- Policies ----------------------------------------------------------------------


def thinking_small(tiers: Mapping[str, TierPricing]) -> str:
    """The policy that sends every question to the small model with thinking.

    A router is only useful if it beats this one. It is a row of its own, or the middle tier if
    that tier is the same model.
    """
    return "always_medium" if tiers["medium"].name == tiers["small"].name else SMALL_ON


def cheapest_arms(
    items: Sequence[RouteItem], scores: ByTier, costs: ByTier, arms: Sequence[str]
) -> dict[str, str]:
    """The task-type rule over tiers and thinking modes: the cheapest arm close to large."""
    rule = {}
    for package in sorted({it.package for it in items}):
        keys = [it.item_id for it in items if it.package == package]
        means = {arm: fmean(scores[key, arm] for key in keys) for arm in arms}
        prices = {
            arm: fmean(costs[key, arm] for key in keys)
            for arm in arms
            if means[arm] >= means["large"] - MARGIN_POINTS
        }
        rule[package] = min(prices, key=prices.__getitem__)
    return rule


def fit_rule(
    train: Sequence[RouteItem],
    vectors: Mapping[str, Sequence[float]],
    rule: Mapping[str, str],
    tiers: Mapping[str, TierCapabilities],
) -> EmbeddingLogisticRouter:
    """The task-type rule without the package label: learn its tier from the embedding."""
    return EmbeddingLogisticRouter(tiers, name=PREDICTED).fit(
        [vectors[it.item_id] for it in train], [rule[it.package] for it in train]
    )


def follow(
    router: BaseRouter, items: Sequence[RouteItem], vectors: Mapping[str, Sequence[float]]
) -> tuple[dict[str, str], dict[str, float]]:
    """The tier that a router chooses for every question and its score for the small one."""
    choices, small = {}, {}
    for it in items:
        context = _routing_context_for_item(it).model_copy(
            update={"embedding": list(vectors[it.item_id])}
        )
        decision = router.score(it.prompt, context)
        choices[it.item_id] = decision.selected_tier
        small[it.item_id] = decision.small_sufficiency_score
    return choices, small


def load_win_rates(paths: Sequence[Path], items: Sequence[RouteItem]) -> dict[str, float]:
    """RouteLLM's chance that the large model is needed, checked against the prompts."""
    rows = {str(row["item_id"]): row for path in paths for row in read_jsonl(path)}
    missing = [it.item_id for it in items if it.item_id not in rows]
    if missing:
        msg = f"{len(missing)} questions without a RouteLLM score: {missing[:5]}"
        raise ValueError(msg)
    for it in items:
        if rows[it.item_id]["prompt_sha256"] != hashlib.sha256(it.prompt.encode()).hexdigest():
            msg = f"The RouteLLM score of {it.item_id} belongs to another prompt"
            raise ValueError(msg)
    return {it.item_id: float(rows[it.item_id]["win_rate"]) for it in items}


def cheapest_threshold(
    items: Sequence[RouteItem],
    win_rates: Mapping[str, float],
    scores: ByTier,
    costs: ByTier,
) -> float:
    """Threshold with the lowest cost whose macro loss against large stays within the margin.

    Questions with a win rate at or above the threshold go to large, the others to small.
    """
    scale = dict(zip((it.item_id for it in items), macro_scale(items), strict=True))
    ordered = sorted((it.item_id for it in items), key=lambda key: win_rates[key])
    loss = 0.0
    cost = sum(costs[key, "large"] for key in ordered)
    best = (cost, win_rates[ordered[0]])
    for position, key in enumerate(ordered):
        loss += scale[key] * (scores[key, "large"] - scores[key, "small"]) / len(items)
        cost += costs[key, "small"] - costs[key, "large"]
        last = position + 1 == len(ordered)
        threshold = float("inf") if last else win_rates[ordered[position + 1]]
        if threshold > win_rates[key] and loss <= MARGIN_POINTS and cost < best[0]:
            best = (cost, threshold)
    return best[1]


# --- Baselines and intervals -------------------------------------------------------


def expected_random(
    items: Sequence[RouteItem],
    scores: ByTier,
    choices: Mapping[str, str],
    *,
    per_package: bool,
) -> list[float]:
    """Expected score of every question when the policy's tiers are dealt out at random."""
    dealt: dict[str, Counter[str]] = defaultdict(Counter)
    for it in items:
        dealt[it.package if per_package else ""][choices[it.item_id]] += 1
    result = []
    for it in items:
        shares = dealt[it.package if per_package else ""]
        result.append(
            sum(n * scores[it.item_id, tier] for tier, n in shares.items()) / shares.total()
        )
    return result


def _t_bounds(
    items: Sequence[RouteItem], values: Sequence[float], components: Mapping[str, int]
) -> tuple[float | None, float | None]:
    """The t interval of the test design study (M2); undefined for a single component."""
    sums: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for it, value in zip(items, values, strict=True):
        sums[it.package][components[it.item_id]].append(value)
    if any(len(rows) < 2 for rows in sums.values()):
        return None, None
    weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, sums)
    low, high = t_interval(
        [
            Sample(
                weight=weights[package],
                sums=np.array([[sum(row) for row in rows.values()]]),
                sizes=np.array([[float(len(row)) for row in rows.values()]]),
            )
            for package, rows in sums.items()
        ]
    )
    return float(low[0]), float(high[0])


def difference(
    items: Sequence[RouteItem],
    a: Sequence[float],
    b: Sequence[float],
    *,
    n_resamples: int = 10_000,
) -> dict[str, float | None]:
    """Traffic-weighted mean of `a - b` with the registered interval and the t interval."""
    scale = macro_scale(items)
    components = connected_component_ids(items)
    ci = paired_bootstrap_ci(
        [f * value for f, value in zip(scale, a, strict=True)],
        [f * value for f, value in zip(scale, b, strict=True)],
        n_resamples=n_resamples,
        cluster_ids=[str(components[it.item_id]) for it in items],
    )
    t_low, t_high = _t_bounds(items, [x - y for x, y in zip(a, b, strict=True)], components)
    return {
        "mean": ci.mean_diff,
        "ci_low": ci.ci_low,
        "ci_high": ci.ci_high,
        "t_low": t_low,
        "t_high": t_high,
    }


def summarise(
    items: Sequence[RouteItem], paths: Paths, scores: ByTier, costs: ByTier
) -> dict[str, Any]:
    """Macro score, package means, response cost and tier shares of one policy."""
    by_package: dict[str, list[float]] = defaultdict(list)
    for it in items:
        by_package[it.package].append(scores[it.item_id, paths[it.item_id][-1]])
    packages = {package: sum(rows) / len(rows) for package, rows in sorted(by_package.items())}
    weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, packages)
    answered = Counter(paths[it.item_id][-1].partition("/")[0] for it in items)
    return {
        "macro": sum(weights[package] * mean for package, mean in packages.items()),
        "packages": packages,
        "cost_cr": sum(costs[it.item_id, tier] for it in items for tier in paths[it.item_id]),
        "tier_pct": {tier: 100.0 * answered[tier] / len(items) for tier in DEFAULT_TIER_ORDER},
    }


def embedding_cost(name: str, questions: int, manifest: Mapping[str, Any]) -> float:
    """CR of the embedding calls of a policy; the registered cost includes helper models."""
    if name not in USES_EMBEDDING:
        return 0.0
    return questions * mean_prompt_tokens(manifest) * EMBEDDING_PRICE / 1e6


def frontier(
    rows: Mapping[str, Mapping[str, Any]], costs: Mapping[str, float]
) -> tuple[list[str], float]:
    """Policies that no cheaper one matches, and the quality-cost area up to the cost of B1.

    The oracle knows the scores, so it belongs to neither.
    """
    points = [
        OfflineEvalResult.model_construct(
            name=name, macro_mean_score=row["macro"], total_cost_usd=costs[name]
        )
        for name, row in rows.items()
    ]
    references = (ORACLE_REFERENCE_NAME,)
    names = [point.name for point in pareto_frontier(points, exclude=references)]
    return names, quality_cost_auc(points, exclude=references, max_cost_reference=costs[B1])


def replica_gpus(signature: str | None) -> int | None:
    """GPUs behind an answer: vLLM writes the parallelism of the replica into its signature."""
    if signature is None:
        return None
    return math.prod(int(degree) for degree in re.findall(r"-(?:tp|pp)(\d+)", signature))


def gpu_seconds(paths: Paths, answers: Answers) -> float | None:
    """GPU-seconds that the calls of a policy occupied: response time times GPUs of the replica.

    The time in the queue of the shared server is included, so this is an upper estimate.
    """
    total = 0.0
    for item_id, path in paths.items():
        for tier in path:
            answer = answers[item_id, tier]
            gpus = replica_gpus(answer.upstream_fingerprint)
            if gpus is None:
                return None
            total += gpus * answer.latency_ms / 1000.0
    return total


def needed_ratio(
    paths: Paths, answers: Answers, input_share: float, helper_tokens: float = 0.0
) -> tuple[float | None, float]:
    """How many times dearer than `small` a token of `large` must be for the policy to save 40%.

    It holds for every cost that grows with the tokens, prices and GPU-seconds alike. What is
    unknown counts against the policy: a third model is as dear as `large`, the embedding model as
    dear as `small`. The second value is the saving in percent that no ratio can exceed.
    """

    def units(item_id: str, tier: str) -> float:
        answer = answers[item_id, tier]
        return input_share * answer.tokens_in + answer.tokens_out

    cheap, dear = input_share * helper_tokens, 0.0
    for item_id, path in paths.items():
        small_model = answers[item_id, "small"].model_revision
        for tier in path:
            if answers[item_id, tier].model_revision == small_model:
                cheap += units(item_id, tier)
            else:
                dear += units(item_id, tier)
    reference = sum(units(item_id, "large") for item_id in paths)
    room = (1.0 - SAVING_TARGET) * reference - dear
    return cheap / room if room > 0.0 else None, 100.0 * (1.0 - dear / reference)


def cost_views(
    rows: Mapping[str, Mapping[str, Any]],
    policies: Mapping[str, Paths],
    answers: Answers,
    helper_tokens: Mapping[str, float],
) -> tuple[list[dict[str, Any]], float | None]:
    """The GPU-second view of every policy and the ratio it needs, with the quality-GPU area."""
    occupied = {name: gpu_seconds(paths, answers) for name, paths in policies.items()}
    known = {name: value for name, value in occupied.items() if value is not None}
    names, area = frontier(rows, known) if len(known) == len(policies) else ([], None)
    views = []
    for name, paths in policies.items():
        own, reference = occupied[name], occupied[B1]
        needed = {
            share: needed_ratio(paths, answers, value, helper_tokens.get(name, 0.0))
            for share, value in INPUT_SHARES.items()
        }
        views.append(
            {
                "policy": name,
                "gpu_s_per_question": None if own is None else own / len(paths),
                "gpu_saving_vs_b1_pct": (
                    None if own is None or reference is None else 100.0 * (1.0 - own / reference)
                ),
                "on_gpu_frontier": (
                    None if area is None or name == ORACLE_REFERENCE_NAME else name in names
                ),
                **{f"needed_ratio_{share}": ratio for share, (ratio, _) in needed.items()},
                "max_saving_pct": needed["price_list"][1],
            }
        )
    return views, area


def package_rows(
    items: Sequence[RouteItem], labels: Mapping[str, str]
) -> list[dict[str, str | int]]:
    """Questions, components and oracle labels of every package and of all of them together."""
    components = connected_component_ids(items)
    groups = {p: [it for it in items if it.package == p] for p in (*PACKAGES, COMPARISON)}
    rows: list[dict[str, str | int]] = []
    for name, members in {**groups, "all": list(items)}.items():
        if not members:
            continue
        counts = Counter(labels[it.item_id] for it in members)
        rows.append(
            {
                "package": name,
                "questions": len(members),
                "components": len({components[it.item_id] for it in members}),
                **{label: counts[label] for label in (*DEFAULT_TIER_ORDER, UNSOLVABLE)},
            }
        )
    return rows


def compare(
    items: Sequence[RouteItem],
    policies: Mapping[str, Paths],
    scores: ByTier,
    truncated: AbstractSet[tuple[str, str]],
    small_on: str = SMALL_ON,
) -> Any:
    """Differences of every policy from the references, random routing and the task-type rule.

    The difference from B1 is given once more without the questions where the answer of B1 or of
    the policy stopped at the token limit. `holds` applies the quality margin to the references
    and asks for a gain everywhere else.
    """

    def values(name: str) -> list[float]:
        return [scores[it.item_id, policies[name][it.item_id][-1]] for it in items]

    large, rule = values(B1), values(RULE)
    large_off = values(B1_OFF) if B1_OFF in policies else None
    cheap = values(small_on) if small_on in policies else None
    result: dict[str, dict[str, dict[str, Any]]] = {}
    for name, paths in policies.items():
        own = values(name)
        rows: dict[str, dict[str, Any]] = {}
        if name != B1:
            rows["b1_minus_policy"] = difference(items, large, own)
            whole = [
                (it, reference, value)
                for it, reference, value in zip(items, large, own, strict=True)
                if not {(it.item_id, "large"), (it.item_id, paths[it.item_id][-1])} & truncated
            ]
            rows["b1_minus_policy_untruncated"] = difference(*zip(*whole, strict=True))
        if large_off is not None and name not in (B1, B1_OFF):
            rows["b1_off_minus_policy"] = difference(items, large_off, own)
        choices = {key: path[-1] for key, path in paths.items()}
        if len(set(choices.values())) > 1:
            for key, per_package in (("random", False), ("package_random", True)):
                dealt = expected_random(items, scores, choices, per_package=per_package)
                rows[f"policy_minus_{key}"] = difference(items, own, dealt)
        if name != RULE:
            rows["policy_minus_task_type_rule"] = difference(items, own, rule)
        if cheap is not None and name != small_on:
            rows["policy_minus_small_on"] = difference(items, own, cheap)
        for key, row in rows.items():
            against_reference = key.startswith("b1_")
            row["holds"] = (
                row["ci_high"] <= MARGIN_POINTS if against_reference else row["ci_low"] > 0.0
            )
        result[name] = rows
    return result


def three_answer_view(
    items: Sequence[RouteItem],
    policies: Mapping[str, Paths],
    repeats: Mapping[str, Mapping[str, Sequence[float]]],
    ctx: StoreContext,
) -> tuple[dict[str, dict[str, Any]], Any]:
    """Policy rows and differences with the mean score and cost of the three stored answers.

    Not the registered rule, which scores the first answer. Policies are left out if their path
    depends on the text of the first answer (the cascade) or if they use an arm without three
    labelled answers. A question counts as cut off if any of its three answers was.
    """
    kept = {
        name: paths
        for name, paths in policies.items()
        if name != CASCADE and all(set(path) <= set(DEFAULT_TIER_ORDER) for path in paths.values())
    }
    keys = [(it.item_id, tier) for it in items for tier in DEFAULT_TIER_ORDER]
    scores = {(item_id, tier): fmean(repeats[item_id][tier]) for item_id, tier in keys}
    by_repeat = [_tier_costs(items, ctx, repeat) for repeat in REPEATS]
    costs = {key: fmean(cost[key] for cost in by_repeat) for key in keys}
    truncated = {
        (it.item_id, tier)
        for it in items
        for tier in DEFAULT_TIER_ORDER
        if any(ctx.record(it, tier, repeat).finish_reason == "length" for repeat in REPEATS)
    }
    rows = {name: summarise(items, paths, scores, costs) for name, paths in kept.items()}
    return rows, compare(items, kept, scores, truncated, thinking_small(ctx.tiers))


# --- Tables ------------------------------------------------------------------------


def _number(value: float | None, digits: int = 2) -> str:
    """Fixed decimals without a negative zero; empty when there is no value."""
    if value is None:
        return ""
    text = f"{value:.{digits}f}"
    return text.lstrip("-") if float(text) == 0.0 else text


def _cell(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    return _number(value) if value is None or isinstance(value, float) else str(value)


def write_csv(path: Path, header: Sequence[str], rows: Sequence[Sequence[Any]]) -> None:
    """Write a table whose bytes depend only on its values."""
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows([[_cell(value) for value in row] for row in rows])


def search_rows(cv: Mapping[str, Any]) -> list[list[str]]:
    """Settings and out-of-fold training results of every router candidate."""
    results = cv["results"]
    if len(results) != len(GRID):
        msg = f"Expected {len(GRID)} candidates, found {len(results)}"
        raise ValueError(msg)
    return [
        [
            str(row["id"]),
            _cell(config.soft),
            config.preprocessing,
            f"{config.penalty:g}",
            str(config.dimensions or ""),
            str(config.k or ""),
            f"{config.temperature:g}" if config.k else "",
            _number(row["auroc"], 4),
            _number(row["mean"], 4),
            _number(row["sd"], 4),
            _number(row["macro"]),
            _number(row["cr"], 3),
        ]
        for config, row in zip(GRID, results, strict=True)
    ]


def thinking_rows(
    report: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Arms and contrasts of the thinking-mode comparison, one row per question group."""
    arms = [
        {
            "arm": arm,
            "group": group,
            "questions": report["n_questions"][group],
            "score": row["score"],
            **{package: row["packages"].get(package) for package in PACKAGES},
            "numeric_upper_bound": row["format_upper_bound"].get("numeric"),
            "classification_upper_bound": row["format_upper_bound"].get("classification"),
            "cr_per_1000_requests": 1000.0 * row["cost_cr"],
            "tokens_out": row["tokens_out_mean"],
            "latency_p50_s": row["latency_ms"]["p50"] / 1000.0,
            "latency_p95_s": row["latency_ms"]["p95"] / 1000.0,
            "answers": row["n_answers"],
            "empty": row["empty"],
            "truncated": row["truncated"],
        }
        for arm, groups in report["arms"].items()
        for group, row in groups.items()
    ]
    contrasts = [
        {
            "contrast": name,
            "answers": answers,
            "group": group,
            "questions": row["n_questions"],
            "difference": row["diff"],
            "ci_low": row["ci_low"],
            "ci_high": row["ci_high"],
            "components": row["n_clusters"],
            **{package: row["packages"].get(package) for package in PACKAGES},
        }
        for answers, found in (
            ("all", report["contrasts"]),
            ("untruncated", report["untruncated_contrasts"]),
        )
        for name, groups in found.items()
        for group, row in groups.items()
    ]
    return arms, contrasts


def _write_differences(path: Path, found: Mapping[str, Mapping[str, Mapping[str, Any]]]) -> None:
    bounds = ("mean", "ci_low", "ci_high", "t_low", "t_high", "holds")
    write_csv(
        path,
        ["policy", "comparison", *bounds],
        [
            [name, key, *(diff[bound] for bound in bounds)]
            for name, comparisons in found.items()
            for key, diff in comparisons.items()
        ],
    )


def _write_three_answer_tables(
    out_dir: Path, rows: Mapping[str, Mapping[str, Any]], differences: Any
) -> None:
    packages = list(rows[B1]["packages"])
    write_csv(
        out_dir / "policies_three_answers.csv",
        ["policy", "macro", *packages, "cost_cr", "embedding_cr", "saving_vs_b1_pct"],
        [
            [
                name,
                row["macro"],
                *(row["packages"][package] for package in packages),
                _number(row["cost_cr"], 4),
                _number(row["embedding_cr"], 4),
                100.0 * (1.0 - (row["cost_cr"] + row["embedding_cr"]) / rows[B1]["cost_cr"]),
            ]
            for name, row in rows.items()
        ],
    )
    _write_differences(out_dir / "differences_three_answers.csv", differences)


def _write_policy_tables(out_dir: Path, table: Mapping[str, Any]) -> None:
    rows = []
    references = [table["policies"].get(name) for name in (B1, B1_OFF)]
    judged = COMPARISON in table["policies"][B1]["packages"]
    packages = (*PACKAGES, COMPARISON) if judged else PACKAGES
    for name, row in table["policies"].items():
        cost = row["cost_cr"] + row["embedding_cr"]
        rows.append(
            [
                name,
                row["macro"],
                *(row["packages"].get(package) for package in packages),
                _number(row["cost_cr"], 4),
                _number(row["embedding_cr"], 4),
                *(100.0 * (1.0 - cost / ref["cost_cr"]) if ref else None for ref in references),
                *(_number(row["tier_pct"][tier], 1) for tier in DEFAULT_TIER_ORDER),
                _number(row["truncated_pct"], 1),
                _number(row["auroc"], 4),
                None if name == ORACLE_REFERENCE_NAME else name in table["frontier"],
            ]
        )
    write_csv(
        out_dir / "policies.csv",
        ["policy", "macro", *packages, "cost_cr", "embedding_cr"]
        + ["saving_vs_b1_pct", "saving_vs_b1_off_pct"]
        + [f"{tier}_pct" for tier in DEFAULT_TIER_ORDER]
        + ["truncated_pct", "auroc", "on_frontier"],
        rows,
    )
    counts = table["packages"]
    for name, found in (("packages", counts), ("cost_views", table["cost_views"])):
        write_csv(out_dir / f"{name}.csv", list(found[0]), [list(row.values()) for row in found])
    write_csv(
        out_dir / "summary.csv",
        ["quantity", "value"],
        [
            ["questions", counts[-1]["questions"]],
            ["components", counts[-1]["components"]],
            ["quality_cost_auc", table["quality_cost_auc"]],
            ["quality_gpu_auc", table["quality_gpu_auc"]],
            ["predicted_rule_agreement_pct", table["predicted_rule_agreement_pct"]["val"]],
        ],
    )
    _write_differences(out_dir / "differences.csv", table["differences"])


def _write_step_tables(args: argparse.Namespace) -> None:
    """Tables that only reshape the output of one earlier step."""

    def read(path: Path) -> Any:
        return json.loads(path.read_text(encoding="utf-8"))

    calibration = read(args.routing_dir / "calibration" / "calibration_report.json")
    write_csv(
        args.out_dir / "cascade.csv",
        ["tier", "temperature", "ece_before", "ece_after", "threshold"],
        [
            [
                tier,
                row["selected_temperature"],
                _number(row["ece_before"], 4),
                _number(row["ece_after"], 4),
                calibration["cascade_threshold_selection"]["selected_threshold"],
            ]
            for tier, row in calibration["temperature_calibrations"].items()
        ],
    )
    curves = read(args.routing_dir / "cost" / "cost_report.json")["price_ratio_curves"]
    write_csv(
        args.out_dir / "price_ratio.csv",
        ["policy", "large_to_small_price", "saving_vs_b1_pct"],
        [
            [name, f"{point['ratio']:g}", point["cost_reduction_pct"]]
            for name in CURVE_POLICIES
            for point in curves[name]
        ],
    )
    if args.search_dir is not None:
        write_csv(
            args.out_dir / "router_search.csv",
            ["candidate", "soft_targets", "preprocessing", "l2", "pca_dimensions", "neighbours"]
            + ["neighbour_temperature", "auroc", "fold_auroc_mean", "fold_auroc_sd"]
            + ["macro", "cost_cr"],
            search_rows(read(args.search_dir / "cv.json")),
        )
    if args.thinking_report is not None:
        arms, contrasts = thinking_rows(read(args.thinking_report))
        for row in arms:
            row["cr_per_1000_requests"] = _number(row["cr_per_1000_requests"], 3)
        for name, rows in (("thinking_arms", arms), ("thinking_contrasts", contrasts)):
            write_csv(
                args.out_dir / f"{name}.csv", list(rows[0]), [list(row.values()) for row in rows]
            )
    if args.size_dir is not None:
        decision = read(args.size_dir / "sizing_report.json")["decision"]
        keys = ["n_val", "n_components", "icc_val", "icc_used", "design_effect"]
        keys += ["discordance_rate", "paired_sd_points", "required_test_size", "total_dataset_size"]
        write_csv(
            args.out_dir / "test_size.csv",
            ["quantity", "value"],
            [
                [key, _number(value, 4) if isinstance(value, float) else str(value)]
                for key, value in ((key, decision[key]) for key in keys)
            ],
        )
    if args.t02_dir is not None:
        online = read(args.t02_dir / "t02_analysis.json")["policies"]
        write_csv(
            args.out_dir / "t02_online.csv",
            ["policy", "answered", "questions", "online_minus_offline", "ci_low", "ci_high"]
            + ["status"],
            [
                [
                    name,
                    str(row["n_success"]),
                    str(row["n_target"]),
                    *(row["primary"][key] for key in ("mean_diff", "ci_low", "ci_high")),
                    row["primary"]["status"],
                ]
                for name, row in online.items()
            ],
        )


def _check_against_router_report(
    rows: Mapping[str, Mapping[str, Any]], report: Mapping[str, Any]
) -> None:
    """The table must repeat the score and cost that the routing step reported."""
    for saved in report["scenarios"][0]["results"]:
        row = rows.get(saved["name"])
        if row is None:
            continue
        same_score = abs(row["macro"] - saved["macro_mean_score"]) < 1e-9
        if not same_score or abs(row["cost_cr"] - saved["total_cost_usd"]) > 1e-9:
            msg = f"{saved['name']} differs from the router report"
            raise ValueError(msg)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    add_routing_inputs(parser)
    parser.add_argument(
        "--routing-dir", type=Path, required=True, help="Output of `faz1_val_analysis routing`"
    )
    parser.add_argument("--search-dir", type=Path, help="Output of the router search")
    parser.add_argument("--size-dir", type=Path, help="Output of the test size rule")
    parser.add_argument("--t02-dir", type=Path, help="Output of the online/offline comparison")
    parser.add_argument(
        "--routellm-scores", type=Path, nargs="+", help="Win rates of B3a from Kaggle"
    )
    parser.add_argument(
        "--flip-config", type=Path, help="Experiment that stored tiers in the other thinking mode"
    )
    parser.add_argument(
        "--flip-comparison-config",
        type=Path,
        help="Experiment with its comparison answers, if they were collected with another limit",
    )
    parser.add_argument(
        "--flip-tiers", default="large", help="Tiers of that experiment that get a row"
    )
    parser.add_argument(
        "--flip-scores", type=Path, help="Judge scores of that experiment (`rubric_scores`)"
    )
    parser.add_argument("--thinking-report", type=Path, help="Output of `thinking_modes analyze`")
    parser.add_argument(
        "--three-answers",
        action="store_true",
        help="Also write tables with the mean of the three answers (the main result, PREREG §8)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Write the RQ1 tables as CSV and their full-precision source as JSON."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    train_all, val_all = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    labeled = {r["item_id"]: r for r in read_jsonl(args.labels) if r["status"] == "labeled"}
    train = [it for it in train_all if it.item_id in labeled]
    val = [it for it in val_all if it.item_id in labeled]
    repeats = {key: row["repeat_scores_by_tier"] for key, row in labeled.items()}
    scores = {(key, tier): rows[tier][0] for key, rows in repeats.items() for tier in rows}
    small_is_enough = {key: row["oracle_label"] == "small" for key, row in labeled.items()}
    vectors, embedding_manifest = load_embedding_cache(
        args.embeddings, args.embedding_manifest, [*train_all, *val_all]
    )
    tiers = load_tier_capabilities(args.models)
    ctx = build_store_context(args.config, args.models, args.store)
    costs = _tier_costs(val, ctx)
    answers = {
        (it.item_id, tier): ctx.record(it, tier, 0) for it in val for tier in DEFAULT_TIER_ORDER
    }

    router_dir = args.routing_dir / "router"
    saved = json.loads((router_dir / "val_decisions.json").read_text(encoding="utf-8"))
    report = json.loads((router_dir / "router_val_metrics.json").read_text(encoding="utf-8"))
    rule = select_package_rule(train, repeats)
    found: dict[str, Paths] = {
        **{name: paths for name, paths in saved.items() if name in ORDER},
        "always_medium": {it.item_id: ["medium"] for it in val},
        RULE: {it.item_id: [rule[it.package]] for it in val},
    }
    small_probability = {RULE: task_type_probability(train, small_is_enough, val)}
    predicted, small_probability[PREDICTED] = follow(
        fit_rule(train, vectors, rule, tiers), [*train, *val], vectors
    )
    found[PREDICTED] = {it.item_id: [predicted[it.item_id]] for it in val}
    agreement = {
        split: 100.0 * sum(predicted[it.item_id] == rule[it.package] for it in items) / len(items)
        for split, items in (("train", train), ("val", val))
    }

    table: dict[str, Any] = {
        "test_split_read": evaluates_test(args.split_manifest),
        "n_items": len(val),
        "task_type_rule": rule,
        "predicted_rule_agreement_pct": agreement,
        "routellm_threshold": None,
    }
    if args.routellm_scores is not None:
        win_rates = load_win_rates(args.routellm_scores, [*train, *val])
        threshold = cheapest_threshold(train, win_rates, scores, _tier_costs(train, ctx))
        table["routellm_threshold"] = threshold if threshold < float("inf") else "always small"
        found["B3a_routellm_bert"] = {
            it.item_id: ["large" if win_rates[it.item_id] >= threshold else "small"] for it in val
        }
        small_probability["B3a_routellm_bert"] = {k: 1.0 - v for k, v in win_rates.items()}

    if args.flip_config is not None:
        flipped = build_store_context(args.flip_config, args.models, args.store)
        comparison = args.flip_comparison_config or args.flip_config
        flipped_comparison = build_store_context(comparison, args.models, args.store)
        judged = {
            (row["item_id"], row["tier"]): float(row["score"])
            for row in (json.loads(args.flip_scores.read_text("utf-8")) if args.flip_scores else [])
            if row["repeat_idx"] == 0
        }
        shown = args.flip_tiers.split(",")
        every_tier = set(shown) == set(DEFAULT_TIER_ORDER)
        for tier in shown:
            name, arm = FLIPPED_ARMS[tier]
            for it in [*val, *(train if every_tier else [])]:
                score = judged.get((it.item_id, tier))
                if it.scorer_type == "rubric" and score is None:
                    msg = f"The {arm} answer of {it.item_id} has no judge score"
                    raise ValueError(msg)
                run = flipped_comparison if it.scorer_type == "rubric" else flipped
                answer = run.record(it, tier, 0)
                scores[it.item_id, arm] = record_score(it, answer) if score is None else score
                costs[it.item_id, arm] = record_cost(answer, flipped.tiers[tier])
                answers[it.item_id, arm] = answer
            found[name] = {it.item_id: [arm] for it in val}
        if every_tier:
            arms = (*DEFAULT_TIER_ORDER, *(arm for _, arm in FLIPPED_ARMS.values()))
            means = {
                (it.item_id, tier): fmean(repeats[it.item_id][tier])
                for it in train
                for tier in DEFAULT_TIER_ORDER
            }
            by_package = cheapest_arms(train, scores | means, costs | _tier_costs(train, ctx), arms)
            table[RULE_WITH_MODES] = by_package
            found[RULE_WITH_MODES] = {it.item_id: [by_package[it.package]] for it in val}

    policies = {name: found[name] for name in ORDER if name in found}
    rows = {name: summarise(val, paths, scores, costs) for name, paths in policies.items()}
    _check_against_router_report(rows, report)
    reported = {r["name"]: r["auroc_small_sufficient"] for r in report["scenarios"][0]["results"]}
    truth = [small_is_enough[it.item_id] for it in val]
    truncated = {key for key, answer in answers.items() if answer.finish_reason == "length"}
    for name, row in rows.items():
        final = [(item_id, path[-1]) for item_id, path in policies[name].items()]
        row["truncated_pct"] = 100.0 * fmean(answer in truncated for answer in final)
        row["embedding_cr"] = embedding_cost(name, len(val), embedding_manifest)
        by_item = small_probability.get(name)
        row["auroc"] = (
            reported.get(name)
            if by_item is None
            else binary_auroc(truth, [by_item[it.item_id] for it in val])
        )
    table["policies"] = rows
    table["frontier"], table["quality_cost_auc"] = frontier(
        rows, {name: row["cost_cr"] + row["embedding_cr"] for name, row in rows.items()}
    )
    prompt_tokens = len(val) * mean_prompt_tokens(embedding_manifest)
    table["cost_views"], table["quality_gpu_auc"] = cost_views(
        rows, policies, answers, dict.fromkeys(USES_EMBEDDING, prompt_tokens)
    )
    table["packages"] = package_rows(
        val, {key: str(row["oracle_label"]) for key, row in labeled.items()}
    )
    table["differences"] = compare(val, policies, scores, truncated, thinking_small(ctx.tiers))

    three = three_answer_view(val, policies, repeats, ctx) if args.three_answers else None
    if three is not None:
        for name, row in three[0].items():
            row["embedding_cr"] = embedding_cost(name, len(val), embedding_manifest)
        table["three_answers"] = {"policies": three[0], "differences": three[1]}

    _create_out_dirs(args.out_dir, ("",))
    _write_json(args.out_dir / "rq1_table.json", table)
    _write_policy_tables(args.out_dir, table)
    if three is not None:
        _write_three_answer_tables(args.out_dir, *three)
    _write_step_tables(args)
    logger.info(
        "RQ1 table done: %d policies on %d questions, rule=%s, predicted rule agrees on %.1f%%",
        len(policies),
        len(val),
        rule,
        agreement["val"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
