"""Offline B0–B4 & B6 simulator, AUROC, and Pareto frontier metrics (Faz 1.4)."""

from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel, Field

from sayzek.cascade.confidence import extract_logprob_confidence
from sayzek.router.routers import KnnEmbeddingRouter
from sayzek.router.types import DEFAULT_TIER_ORDER, BaseRouter, RoutingContext
from sayzek.scoring.oracle import (
    UNSOLVABLE,
    OracleLabel,
    is_sufficient,
    oracle_label,
    threshold_for_scorer,
)
from sayzek.sim.b0_b1 import (
    RouteItem,
    TierPricing,
    resolve_output_key,
    score_item,
)
from sayzek.sim.cost import PREREG_TRAFFIC_WEIGHTS, CallCost, ItemCost, restrict_weights
from sayzek.store import ImmutableParquetStore, KeyVersion, OutputRecord

ScoreOverrides = Mapping[tuple[str, str, int], float]
ConfidenceFn = Callable[[RouteItem, str, OutputRecord], float]


class OfflineEvalResult(BaseModel):
    """Aggregate quality, cost, tier mix, and AUROC metrics for one baseline policy."""

    name: str
    n_items: int
    mean_score: float
    macro_mean_score: float | None = None
    per_package_scores: dict[str, float]
    total_tokens_in: int
    total_tokens_out: int
    total_cost_usd: float
    cost_per_1m_tokens_usd: float
    gpu_seconds_isolated: float | None = None
    gpu_seconds_amortized: float | None = None
    tier_counts: dict[str, int]
    escalation_rate: float = 0.0
    auroc_small_sufficient: float | None = None
    quality_delta_vs_b1: float | None = None
    cost_reduction_pct_vs_b1: float | None = None
    item_costs: list[ItemCost] = Field(default_factory=list, exclude=True, repr=False)
    """Per-item call lists for the cost model (Faz 1.6); a cascade item lists every hop.

    Excluded from serialization so report JSON keeps its shape.
    """


class BaselineComparisonReport(BaseModel):
    """Full comparison across B0–B4, B6, Pareto frontier, and oracle diagnostics."""

    results: list[OfflineEvalResult]
    pareto_frontier: list[OfflineEvalResult]
    pareto_auc: float
    oracle_reference: OfflineEvalResult | None = None
    oracle_counts: dict[str, int] = Field(default_factory=dict)
    non_monotonic_count: int = 0
    unsolvable_count: int = 0


def binary_auroc(y_true: Sequence[bool], y_score: Sequence[float]) -> float | None:
    """Compute exact Mann-Whitney U AUROC with mid-ranks for ties; None if single-class."""
    if len(y_true) != len(y_score):
        msg = f"Length mismatch in binary_auroc: {len(y_true)} != {len(y_score)}"
        raise ValueError(msg)
    if not y_true:
        return None
    n_pos = sum(1 for y in y_true if y)
    n_neg = len(y_true) - n_pos
    if n_pos == 0 or n_neg == 0:
        return None

    indexed = sorted(zip(y_score, y_true, strict=True), key=lambda pair: float(pair[0]))
    rank_sum_pos = 0.0
    pos = 0
    n = len(indexed)
    while pos < n:
        end = pos + 1
        while end < n and indexed[end][0] == indexed[pos][0]:
            end += 1
        avg_rank = 0.5 * ((pos + 1) + end)
        for j in range(pos, end):
            if indexed[j][1]:
                rank_sum_pos += avg_rank
        pos = end

    u_stat = rank_sum_pos - (n_pos * (n_pos + 1)) / 2.0
    return u_stat / (n_pos * n_neg)


ORACLE_REFERENCE_NAME = "B6_oracle"


def _policy_score(point: OfflineEvalResult) -> float:
    return point.macro_mean_score if point.macro_mean_score is not None else point.mean_score


def pareto_frontier(
    points: Sequence[OfflineEvalResult], *, exclude: Sequence[str] = ()
) -> list[OfflineEvalResult]:
    """Return non-dominated `(total_cost_usd, quality)` points sorted by ascending cost.

    Points named in `exclude` (non-causal references such as the oracle) are left out.
    """
    skip = set(exclude)
    ordered = sorted(
        (p for p in points if p.name not in skip),
        key=lambda p: (p.total_cost_usd, -_policy_score(p), p.name),
    )
    frontier: list[OfflineEvalResult] = []
    best_score = float("-inf")
    for point in ordered:
        score = _policy_score(point)
        if score > best_score:
            frontier.append(point)
            best_score = score
    return frontier


def quality_cost_auc(
    points: Sequence[OfflineEvalResult],
    *,
    exclude: Sequence[str] = (),
    max_cost_reference: float | None = None,
) -> float:
    """Normalized trapezoidal area under the Pareto frontier.

    When `max_cost_reference` (e.g. `B1` cost) is provided, integrates over the fixed
    `[0, max_cost_reference]` cost interval (0 before the cheapest point, linear clipping at
    `max_cost_reference`, flat extension after the last point). Otherwise integrates over the
    frontier's own `[min_cost, max_cost]` range.
    """
    frontier = pareto_frontier(points, exclude=exclude)
    if max_cost_reference is None:
        if len(frontier) < 2:
            return 0.0
        span = frontier[-1].total_cost_usd - frontier[0].total_cost_usd
        if span <= 0.0:
            return 0.0
        area = 0.0
        for left, right in zip(frontier[:-1], frontier[1:], strict=True):
            width = right.total_cost_usd - left.total_cost_usd
            area += 0.5 * (_policy_score(left) + _policy_score(right)) * width
        return area / span

    ref = float(max_cost_reference)
    if ref <= 0.0 or not frontier or frontier[0].total_cost_usd >= ref:
        return 0.0

    area = 0.0
    last_cost = frontier[0].total_cost_usd
    last_score = _policy_score(frontier[0])
    for left, right in zip(frontier[:-1], frontier[1:], strict=True):
        c0 = left.total_cost_usd
        c1 = right.total_cost_usd
        s0 = _policy_score(left)
        s1 = _policy_score(right)
        if c0 >= ref:
            break
        if c1 <= ref:
            area += 0.5 * (s0 + s1) * (c1 - c0)
            last_cost, last_score = c1, s1
        else:
            frac = (ref - c0) / (c1 - c0)
            s_ref = s0 + (s1 - s0) * frac
            area += 0.5 * (s0 + s_ref) * (ref - c0)
            last_cost, last_score = ref, s_ref
            break

    if last_cost < ref:
        area += last_score * (ref - last_cost)
    return area / ref


def stored_completion(record: OutputRecord) -> dict[str, Any]:
    """The stored answer in the shape of the chat completion that the gateway sees."""
    try:
        logprobs = json.loads(record.logprobs_json or "null")
    except ValueError:
        logprobs = None
    message = {
        "content": record.response_text,
        "tool_calls": json.loads(record.tool_calls_json or "null"),
    }
    return {"choices": [{"message": message, "logprobs": logprobs}]}


def logprob_confidence_from_record(
    _item: RouteItem,
    _tier: str,
    record: OutputRecord,
    *,
    temperature: float = 1.0,
    missing_fallback: float = 0.0,
) -> float:
    """Compute B4 cascade confidence from stored Schema v2 `OutputRecord.logprobs_json`."""
    info = extract_logprob_confidence(stored_completion(record), temperature=temperature)
    if info.n_tokens == 0:
        return missing_fallback
    return info.confidence


def _lookup_record(
    item: RouteItem,
    tier_name: str,
    repeat_idx: int,
    *,
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]],
    key_version: KeyVersion = "v0",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
) -> OutputRecord:
    tier_info = tiers.get(tier_name)
    if tier_info is None:
        msg = f"Missing registered tier pricing for {tier_name!r}"
        raise KeyError(msg)
    key = resolve_output_key(
        key_version=key_version,
        item=item,
        tier=tier_info,
        model_revision=tier_info.revision,
        sampling_params=sampling_params,
        repeat_idx=repeat_idx,
        tier_sampling_params=tier_sampling_params.get(tier_name),
        default_body=default_body,
        base_seed=base_seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
    )
    record = store.get(key)
    if record is None:
        msg = (
            f"Missing immutable store entry for item={item.item_id!r}, "
            f"tier={tier_name!r}, repeat={repeat_idx}, revision={tier_info.revision!r}, "
            f"key_version={key_version!r}"
        )
        raise KeyError(msg)
    return record


def _score_for_item(
    item: RouteItem,
    tier_name: str,
    repeat_idx: int,
    record: OutputRecord,
    score_overrides: ScoreOverrides | None,
) -> float:
    if score_overrides is not None:
        key = (item.item_id, tier_name, repeat_idx)
        if key in score_overrides:
            return float(score_overrides[key])
    return score_item(item, record.response_text, tool_calls_json=record.tool_calls_json)


def _call_from_record(tier_name: str, record: OutputRecord) -> CallCost:
    return CallCost(
        component=tier_name,
        tokens_in=record.tokens_in,
        tokens_out=record.tokens_out,
        gpu_seconds_isolated=record.gpu_seconds_isolated,
        gpu_seconds_amortized=record.gpu_seconds_amortized,
    )


def _record_cost_usd(record: OutputRecord, tier_info: TierPricing) -> float:
    return (record.tokens_in / 1_000_000.0) * tier_info.price_per_1m_in_usd + (
        record.tokens_out / 1_000_000.0
    ) * tier_info.price_per_1m_out_usd


def compute_oracle_table(
    items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    *,
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    repeat_indices: Sequence[int] = (0, 1, 2),
    tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
    score_overrides: ScoreOverrides | None = None,
    scorer_thresholds: Mapping[str, float] | None = None,
    key_version: KeyVersion = "v0",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
) -> dict[str, OracleLabel]:
    """Compute per-item 2/3 oracle labels across tiers from immutable store repeats."""
    per_tier = tier_sampling_params or {}
    oracle: dict[str, OracleLabel] = {}
    for item in items:
        thresh = threshold_for_scorer(item.scorer_type, scorer_thresholds)
        sufficient: dict[str, bool] = {}
        for tier_name in tier_order:
            rep_scores: list[float] = []
            for rep in repeat_indices:
                rec = _lookup_record(
                    item,
                    tier_name,
                    rep,
                    store=store,
                    tiers=tiers,
                    sampling_params=sampling_params,
                    tier_sampling_params=per_tier,
                    key_version=key_version,
                    default_body=default_body,
                    base_seed=base_seed,
                    request_logprobs=request_logprobs,
                    top_logprobs=top_logprobs,
                )
                rep_scores.append(_score_for_item(item, tier_name, rep, rec, score_overrides))
            sufficient[tier_name] = is_sufficient(rep_scores, correct_threshold=thresh)
        oracle[item.item_id] = oracle_label(sufficient, tier_order)
    return oracle


def _build_eval_result(
    *,
    name: str,
    scores: Sequence[float],
    pkg_scores: Mapping[str, Sequence[float]],
    total_in: int,
    total_out: int,
    total_usd: float,
    iso_values: Sequence[float],
    amo_values: Sequence[float],
    tier_counts: Counter[str],
    item_costs: Sequence[ItemCost],
    escalation_rate: float = 0.0,
    auroc_small_sufficient: float | None = None,
) -> OfflineEvalResult:
    n_items = len(scores)
    total_tokens = total_in + total_out
    cost_per_1m = (total_usd * 1_000_000.0 / total_tokens) if total_tokens > 0 else 0.0
    per_pkg = {
        pkg: (sum(vals) / len(vals) if vals else 0.0) for pkg, vals in sorted(pkg_scores.items())
    }
    macro_score: float | None = None
    if per_pkg:
        if all(pkg in PREREG_TRAFFIC_WEIGHTS for pkg in per_pkg):
            weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, per_pkg.keys())
            macro_score = sum(weights[pkg] * score for pkg, score in per_pkg.items())
        else:
            macro_score = sum(per_pkg.values()) / len(per_pkg)
    return OfflineEvalResult(
        name=name,
        n_items=n_items,
        mean_score=(sum(scores) / n_items) if n_items > 0 else 0.0,
        macro_mean_score=macro_score,
        per_package_scores=per_pkg,
        total_tokens_in=total_in,
        total_tokens_out=total_out,
        total_cost_usd=total_usd,
        cost_per_1m_tokens_usd=cost_per_1m,
        gpu_seconds_isolated=sum(iso_values) if iso_values else None,
        gpu_seconds_amortized=sum(amo_values) if amo_values else None,
        tier_counts=dict(sorted(tier_counts.items())),
        escalation_rate=escalation_rate,
        auroc_small_sufficient=auroc_small_sufficient,
        item_costs=list(item_costs),
    )


def evaluate_routed_policy(
    *,
    name: str,
    items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    tier_selector: Callable[[RouteItem], str],
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    score_overrides: ScoreOverrides | None = None,
    small_sufficiency_scores: Sequence[float] | None = None,
    oracle_table: Mapping[str, OracleLabel] | None = None,
    small_tier_name: str = "small",
    key_version: KeyVersion = "v0",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
) -> OfflineEvalResult:
    """Evaluate a deterministic single-tier routing policy over the immutable store."""
    per_tier = tier_sampling_params or {}
    scores: list[float] = []
    pkg_scores: dict[str, list[float]] = defaultdict(list)
    total_in = 0
    total_out = 0
    total_usd = 0.0
    iso_values: list[float] = []
    amo_values: list[float] = []
    tier_counts: Counter[str] = Counter()
    item_costs: list[ItemCost] = []

    for item in items:
        tier_name = tier_selector(item)
        tier_counts[tier_name] += 1
        rec = _lookup_record(
            item,
            tier_name,
            item.repeat_idx,
            store=store,
            tiers=tiers,
            sampling_params=sampling_params,
            tier_sampling_params=per_tier,
            key_version=key_version,
            default_body=default_body,
            base_seed=base_seed,
            request_logprobs=request_logprobs,
            top_logprobs=top_logprobs,
        )
        sc = _score_for_item(item, tier_name, item.repeat_idx, rec, score_overrides)
        scores.append(sc)
        pkg_scores[item.package].append(sc)
        item_costs.append(
            ItemCost(
                item_id=item.item_id,
                package=item.package,
                score=sc,
                calls=(_call_from_record(tier_name, rec),),
            )
        )
        total_in += rec.tokens_in
        total_out += rec.tokens_out
        total_usd += _record_cost_usd(rec, tiers[tier_name])
        if rec.gpu_seconds_isolated is not None:
            iso_values.append(rec.gpu_seconds_isolated)
        if rec.gpu_seconds_amortized is not None:
            amo_values.append(rec.gpu_seconds_amortized)

    auroc: float | None = None
    if small_sufficiency_scores is not None and oracle_table is not None:
        y_true = [oracle_table[it.item_id].label == small_tier_name for it in items]
        auroc = binary_auroc(y_true, small_sufficiency_scores)

    return _build_eval_result(
        name=name,
        scores=scores,
        pkg_scores=pkg_scores,
        total_in=total_in,
        total_out=total_out,
        total_usd=total_usd,
        iso_values=iso_values,
        amo_values=amo_values,
        tier_counts=tier_counts,
        item_costs=item_costs,
        auroc_small_sufficient=auroc,
    )


def evaluate_cascade_b4(
    *,
    items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    confidence_fn: ConfidenceFn,
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    threshold: float = 0.70,
    max_escalations: int = 2,
    tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
    score_overrides: ScoreOverrides | None = None,
    name: str | None = None,
    key_version: KeyVersion = "v0",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
) -> OfflineEvalResult:
    """Evaluate FrugalGPT-style cascade, summing token and GPU-second cost across retries."""
    if not tier_order:
        msg = "tier_order must be non-empty"
        raise ValueError(msg)
    if max_escalations < 0:
        msg = f"max_escalations must be >= 0, got {max_escalations}"
        raise ValueError(msg)

    per_tier = tier_sampling_params or {}
    scores: list[float] = []
    pkg_scores: dict[str, list[float]] = defaultdict(list)
    total_in = 0
    total_out = 0
    total_usd = 0.0
    iso_values: list[float] = []
    amo_values: list[float] = []
    tier_counts: Counter[str] = Counter()
    escalated_items = 0
    max_step = min(max_escalations, len(tier_order) - 1)
    item_costs: list[ItemCost] = []

    for item in items:
        final_tier = tier_order[0]
        final_rec: OutputRecord | None = None
        hops: list[CallCost] = []
        for step_idx in range(max_step + 1):
            tier_name = tier_order[step_idx]
            rec = _lookup_record(
                item,
                tier_name,
                item.repeat_idx,
                store=store,
                tiers=tiers,
                sampling_params=sampling_params,
                tier_sampling_params=per_tier,
                key_version=key_version,
                default_body=default_body,
                base_seed=base_seed,
                request_logprobs=request_logprobs,
                top_logprobs=top_logprobs,
            )
            hops.append(_call_from_record(tier_name, rec))
            total_in += rec.tokens_in
            total_out += rec.tokens_out
            total_usd += _record_cost_usd(rec, tiers[tier_name])
            if rec.gpu_seconds_isolated is not None:
                iso_values.append(rec.gpu_seconds_isolated)
            if rec.gpu_seconds_amortized is not None:
                amo_values.append(rec.gpu_seconds_amortized)

            final_tier = tier_name
            final_rec = rec
            if step_idx == max_step or confidence_fn(item, tier_name, rec) >= threshold:
                if step_idx > 0:
                    escalated_items += 1
                break

        assert final_rec is not None
        tier_counts[final_tier] += 1
        sc = _score_for_item(item, final_tier, item.repeat_idx, final_rec, score_overrides)
        scores.append(sc)
        pkg_scores[item.package].append(sc)
        item_costs.append(
            ItemCost(item_id=item.item_id, package=item.package, score=sc, calls=tuple(hops))
        )

    esc_rate = (escalated_items / len(items)) if items else 0.0
    return _build_eval_result(
        name=name or f"B4_cascade@{threshold:.2f}",
        scores=scores,
        pkg_scores=pkg_scores,
        total_in=total_in,
        total_out=total_out,
        total_usd=total_usd,
        iso_values=iso_values,
        amo_values=amo_values,
        tier_counts=tier_counts,
        item_costs=item_costs,
        escalation_rate=esc_rate,
    )


def run_offline_baselines(
    *,
    items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    routers: Sequence[BaseRouter] = (),
    context_fn: Callable[[RouteItem], RoutingContext] | None = None,
    b2_target_tier_probs: Mapping[str, float] | None = None,
    cascade_confidence_fn: ConfidenceFn | None = None,
    cascade_thresholds: Sequence[float] = (0.70,),
    repeat_indices: Sequence[int] = (0, 1, 2),
    tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
    score_overrides: ScoreOverrides | None = None,
    scorer_thresholds: Mapping[str, float] | None = None,
    seed: int = 42,
    key_version: KeyVersion = "v0",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
) -> BaselineComparisonReport:
    """Execute offline comparison across B0, B1, B2, B3b/B3c routers, B4 cascade, and B6.

    The kNN router is B3b and our own routers are B3c; B3a is the pretrained RouteLLM router,
    which does not run here. The B2 row is one random draw that copies the tier mix of the first
    router only (or `b2_target_tier_probs`), so it is not a baseline for the other rows.
    """
    if not tier_order:
        msg = "tier_order must be non-empty"
        raise ValueError(msg)

    small_tier = tier_order[0]
    large_tier = tier_order[-1]
    oracle_table = compute_oracle_table(
        items,
        store,
        tiers,
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        repeat_indices=repeat_indices,
        tier_order=tier_order,
        score_overrides=score_overrides,
        scorer_thresholds=scorer_thresholds,
        key_version=key_version,
        default_body=default_body,
        base_seed=base_seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
    )

    raw_results: list[OfflineEvalResult] = []
    b0 = evaluate_routed_policy(
        name="B0_small",
        items=items,
        store=store,
        tiers=tiers,
        tier_selector=lambda _it: small_tier,
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        score_overrides=score_overrides,
        key_version=key_version,
        default_body=default_body,
        base_seed=base_seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
    )
    b1 = evaluate_routed_policy(
        name="B1_large",
        items=items,
        store=store,
        tiers=tiers,
        tier_selector=lambda _it: large_tier,
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        score_overrides=score_overrides,
        key_version=key_version,
        default_body=default_body,
        base_seed=base_seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
    )
    raw_results.extend([b0, b1])

    router_outputs: list[tuple[str, dict[str, str], list[float]]] = []
    for router in routers:
        prefix = "B3b" if isinstance(router, KnnEmbeddingRouter) else "B3c"
        selected_map: dict[str, str] = {}
        suff_scores: list[float] = []
        for item in items:
            ctx = context_fn(item) if context_fn is not None else None
            dist = router.score(item.prompt, ctx)
            selected_map[item.item_id] = dist.selected_tier
            suff_scores.append(dist.small_sufficiency_score)
        router_outputs.append((f"{prefix}_{router.name}", selected_map, suff_scores))

    # B2: seeded random baseline matching target tier mix.
    if b2_target_tier_probs is not None:
        prob_map = {t: max(0.0, float(b2_target_tier_probs.get(t, 0.0))) for t in tier_order}
    elif router_outputs:
        first_counts = Counter(router_outputs[0][1].values())
        total_r = max(1, len(items))
        prob_map = {t: first_counts.get(t, 0) / total_r for t in tier_order}
    else:
        prob_map = {t: 1.0 / len(tier_order) for t in tier_order}

    weights = [prob_map[t] for t in tier_order]
    if sum(weights) <= 0.0:
        weights = [1.0 for _ in tier_order]
    rng = random.Random(seed)
    b2_map = {
        item.item_id: rng.choices(list(tier_order), weights=weights, k=1)[0] for item in items
    }
    raw_results.append(
        evaluate_routed_policy(
            name="B2_random",
            items=items,
            store=store,
            tiers=tiers,
            tier_selector=lambda it: b2_map[it.item_id],
            sampling_params=sampling_params,
            tier_sampling_params=tier_sampling_params,
            score_overrides=score_overrides,
            key_version=key_version,
            default_body=default_body,
            base_seed=base_seed,
            request_logprobs=request_logprobs,
            top_logprobs=top_logprobs,
        )
    )

    def _select_from_map(mapping: Mapping[str, str]) -> Callable[[RouteItem], str]:
        return lambda it: mapping[it.item_id]

    for r_name, sel_map, suff_scores in router_outputs:
        raw_results.append(
            evaluate_routed_policy(
                name=r_name,
                items=items,
                store=store,
                tiers=tiers,
                tier_selector=_select_from_map(sel_map),
                sampling_params=sampling_params,
                tier_sampling_params=tier_sampling_params,
                score_overrides=score_overrides,
                small_sufficiency_scores=suff_scores,
                oracle_table=oracle_table,
                small_tier_name=small_tier,
                key_version=key_version,
                default_body=default_body,
                base_seed=base_seed,
                request_logprobs=request_logprobs,
                top_logprobs=top_logprobs,
            )
        )

    if cascade_confidence_fn is not None:
        for thresh in cascade_thresholds:
            raw_results.append(
                evaluate_cascade_b4(
                    items=items,
                    store=store,
                    tiers=tiers,
                    confidence_fn=cascade_confidence_fn,
                    sampling_params=sampling_params,
                    tier_sampling_params=tier_sampling_params,
                    threshold=thresh,
                    tier_order=tier_order,
                    score_overrides=score_overrides,
                    key_version=key_version,
                    default_body=default_body,
                    base_seed=base_seed,
                    request_logprobs=request_logprobs,
                    top_logprobs=top_logprobs,
                )
            )

    raw_results.append(
        evaluate_routed_policy(
            name=ORACLE_REFERENCE_NAME,
            items=items,
            store=store,
            tiers=tiers,
            tier_selector=lambda it: (
                large_tier
                if oracle_table[it.item_id].label == UNSOLVABLE
                else oracle_table[it.item_id].label
            ),
            sampling_params=sampling_params,
            tier_sampling_params=tier_sampling_params,
            score_overrides=score_overrides,
            key_version=key_version,
            default_body=default_body,
            base_seed=base_seed,
            request_logprobs=request_logprobs,
            top_logprobs=top_logprobs,
        )
    )

    annotated: list[OfflineEvalResult] = []
    for res in raw_results:
        delta = res.mean_score - b1.mean_score
        cost_red = (
            ((b1.total_cost_usd - res.total_cost_usd) / b1.total_cost_usd) * 100.0
            if b1.total_cost_usd > 0.0
            else 0.0
        )
        annotated.append(
            res.model_copy(
                update={
                    "quality_delta_vs_b1": delta,
                    "cost_reduction_pct_vs_b1": cost_red,
                }
            )
        )

    # B6 is a non-causal upper bound: report it as a separate reference line, never as a
    # frontier point, so realizable routers stay visible on the Pareto plot (AUD-RES-03).
    oracle_excluded = (ORACLE_REFERENCE_NAME,)
    frontier = pareto_frontier(annotated, exclude=oracle_excluded)
    auc = quality_cost_auc(
        annotated,
        exclude=oracle_excluded,
        max_cost_reference=b1.total_cost_usd if b1.total_cost_usd > 0.0 else None,
    )
    oracle_ref = next((r for r in annotated if r.name == ORACLE_REFERENCE_NAME), None)
    oracle_counts = dict(sorted(Counter(v.label for v in oracle_table.values()).items()))
    non_mono = sum(1 for v in oracle_table.values() if v.non_monotonic)
    unsolvable = sum(1 for v in oracle_table.values() if v.label == UNSOLVABLE)

    return BaselineComparisonReport(
        results=annotated,
        pareto_frontier=frontier,
        pareto_auc=auc,
        oracle_reference=oracle_ref,
        oracle_counts=oracle_counts,
        non_monotonic_count=non_mono,
        unsolvable_count=unsolvable,
    )
