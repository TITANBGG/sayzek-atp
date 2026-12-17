"""Faz 1.4/1.5/1.6 dev-only temperature/threshold calibration and val cost evaluation."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field

from sayzek.cascade.confidence import (
    calibrate_temperature,
    expected_calibration_error,
    extract_logprob_confidence,
)
from sayzek.router import RuleRouter
from sayzek.router.types import (
    DEFAULT_TIER_ORDER,
    RoutingContext,
    TierCapabilities,
    estimate_tokens,
    load_tier_capabilities,
)
from sayzek.scoring.oracle import UNSOLVABLE, OracleLabel, threshold_for_scorer
from sayzek.sim.b0_b1 import RouteItem, TierPricing
from sayzek.sim.baselines import (
    BaselineComparisonReport,
    OfflineEvalResult,
    ScoreOverrides,
    _lookup_record,
    _score_for_item,
    evaluate_cascade_b4,
    evaluate_routed_policy,
    logprob_confidence_from_record,
    run_offline_baselines,
)
from sayzek.sim.cost import (
    PREREG_TRAFFIC_WEIGHTS,
    MixSummary,
    SensitivityPoint,
    mix_summary,
    price_ratio_curve,
    prices_from_tiers,
    restrict_weights,
)
from sayzek.store import ImmutableParquetStore, KeyVersion

_AUTO_SCORERS: frozenset[str] = frozenset({"numeric", "label", "em_f1", "state_match"})


class TierCalibrationReport(BaseModel):
    """Logprob temperature calibration result computed strictly on `dev` / `train`."""

    tier: str
    n_total: int
    n_calibrated: int
    n_missing_logprobs: int = 0
    n_deferred: int = 0
    ece_before: float
    ece_after: float
    selected_temperature: float = Field(gt=0.0)


class ThresholdPoint(BaseModel):
    """Single point on the dev cascade confidence threshold sweep."""

    threshold: float
    mean_score: float
    total_cost_usd: float
    escalation_rate: float


class CascadeThresholdSelection(BaseModel):
    """Cascade threshold selected on `dev` to stay within `margin_points` of B1."""

    b1_mean_score: float
    b1_total_cost_usd: float
    margin_points: float
    temperature: float
    temperatures_by_tier: dict[str, float] = Field(default_factory=dict)
    selected_threshold: float
    meets_margin: bool
    sweep: list[ThresholdPoint] = Field(default_factory=list)


class ValCalibrationReport(BaseModel):
    """Offline B0-B6 comparison + traffic-mix cost & sensitivity evaluated on `val`."""

    n_val_items: int
    n_evaluated: int
    n_deferred: int = 0
    hard_gate_7_test_overlap: int = 0
    selected_temperature: float
    temperatures_by_tier: dict[str, float] = Field(default_factory=dict)
    selected_threshold: float
    comparison: BaselineComparisonReport
    mix_summaries: dict[str, MixSummary] = Field(default_factory=dict)
    price_ratio_curves: dict[str, list[SensitivityPoint]] = Field(default_factory=dict)


DEFAULT_RULE_SMALL_THRESHOLDS: tuple[float, ...] = (
    0.10,
    0.15,
    0.20,
    0.25,
    0.30,
    0.35,
    0.40,
    0.45,
    0.50,
)
DEFAULT_RULE_MEDIUM_THRESHOLDS: tuple[float, ...] = (
    0.30,
    0.35,
    0.40,
    0.45,
    0.50,
    0.55,
    0.60,
    0.65,
    0.68,
    0.72,
)


class RuleThresholdPoint(BaseModel):
    """Single `(small_threshold, medium_threshold)` point on the RuleRouter dev grid."""

    small_threshold: float
    medium_threshold: float
    mean_score: float
    total_cost_usd: float
    tier_counts: dict[str, int] = Field(default_factory=dict)
    auroc_small_sufficient: float | None = None


class RuleRouterThresholdSelection(BaseModel):
    """Dev-only RuleRouter threshold selection using the same objective as learned routers."""

    n_total_train: int
    n_excluded_unsolvable: int
    n_deferred: int = 0
    n_evaluated: int
    b1_mean_score: float
    b1_total_cost_usd: float
    margin_points: float
    selected_small_threshold: float
    selected_medium_threshold: float
    meets_margin: bool
    selected_point: RuleThresholdPoint
    sweep: list[RuleThresholdPoint] = Field(default_factory=list)


class _MarginCandidate(Protocol):
    @property
    def mean_score(self) -> float: ...

    @property
    def total_cost_usd(self) -> float: ...


def _select_under_margin[CandidateT: _MarginCandidate](
    candidates: Sequence[CandidateT],
    *,
    b1_score: float,
    margin_points: float,
    tie_key: Any,
) -> tuple[CandidateT, bool]:
    """Select cheapest candidate within `b1_score - margin_points`, else highest quality."""
    feasible = [pt for pt in candidates if pt.mean_score >= b1_score - margin_points]
    if feasible:
        chosen = min(
            feasible,
            key=lambda pt: (pt.total_cost_usd, -pt.mean_score, tie_key(pt)),
        )
        return chosen, True
    chosen = max(
        candidates,
        key=lambda pt: (pt.mean_score, -pt.total_cost_usd, tie_key(pt)),
    )
    return chosen, False


def ensure_non_test_items(
    candidate_items: Sequence[RouteItem],
    test_items: Sequence[RouteItem],
) -> None:
    """Enforce Hard Gate 7: reject empty `test_items` or any overlap with `test_items`."""
    if not test_items:
        msg = "Hard Gate 7 violation: test_items must be non-empty"
        raise ValueError(msg)
    forbidden_ids = {it.item_id for it in test_items}
    forbidden_tpls = {it.template_id for it in test_items}
    forbidden_groups = {it.source_group_id for it in test_items}
    for item in candidate_items:
        if (
            item.item_id in forbidden_ids
            or item.template_id in forbidden_tpls
            or item.source_group_id in forbidden_groups
        ):
            msg = (
                f"Hard Gate 7 violation: candidate item {item.item_id!r} "
                f"(template={item.template_id!r}, group={item.source_group_id!r}) "
                "overlaps the frozen test split"
            )
            raise ValueError(msg)


def _is_scorable(
    item: RouteItem,
    tier_name: str,
    repeat_idx: int,
    score_overrides: ScoreOverrides | None,
) -> bool:
    if item.scorer_type in _AUTO_SCORERS:
        return True
    return score_overrides is not None and (item.item_id, tier_name, repeat_idx) in score_overrides


def _filter_scorable_for_tiers(
    items: Sequence[RouteItem],
    tiers_needed: Sequence[str],
    score_overrides: ScoreOverrides | None,
) -> tuple[list[RouteItem], int]:
    kept: list[RouteItem] = []
    deferred = 0
    for item in items:
        if all(_is_scorable(item, t, item.repeat_idx, score_overrides) for t in tiers_needed):
            kept.append(item)
        else:
            deferred += 1
    return kept, deferred


def calibrate_tier_temperature(
    dev_items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    *,
    tier_name: str = "small",
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    candidates: Sequence[float] = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0),
    n_bins: int = 10,
    score_overrides: ScoreOverrides | None = None,
    scorer_thresholds: Mapping[str, float] | None = None,
    key_version: KeyVersion = "v1",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
    test_items: Sequence[RouteItem],
) -> TierCalibrationReport:
    """Calibrate logprob temperature for `tier_name` on `dev_items` minimizing binary NLL."""
    ensure_non_test_items(dev_items, test_items)
    per_tier = tier_sampling_params or {}
    logprobs: list[float] = []
    accuracies: list[bool] = []
    confs_before: list[float] = []
    responses: list[dict[str, Any]] = []
    n_missing = 0
    n_deferred = 0

    for item in dev_items:
        rep = item.repeat_idx
        if not _is_scorable(item, tier_name, rep, score_overrides):
            n_deferred += 1
            continue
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
        if not rec.logprobs_json:
            n_missing += 1
            continue
        try:
            parsed = json.loads(rec.logprobs_json)
        except ValueError:
            n_missing += 1
            continue
        resp_obj: dict[str, Any] = {"choices": [{"logprobs": parsed}]}
        info = extract_logprob_confidence(resp_obj, temperature=1.0)
        if info.mean_logprob is None or info.n_tokens == 0:
            n_missing += 1
            continue
        sc = _score_for_item(item, tier_name, rep, rec, score_overrides)
        thresh = threshold_for_scorer(item.scorer_type, scorer_thresholds)
        logprobs.append(info.mean_logprob)
        confs_before.append(info.confidence)
        accuracies.append(sc >= thresh)
        responses.append(resp_obj)

    if not logprobs:
        msg = f"No valid logprob/scorable items found for tier {tier_name!r} calibration"
        raise ValueError(msg)

    ece_before = expected_calibration_error(confs_before, accuracies, n_bins=n_bins)
    selected_temp = calibrate_temperature(logprobs, accuracies, candidates=candidates)
    confs_after = [
        extract_logprob_confidence(resp, temperature=selected_temp).confidence for resp in responses
    ]
    ece_after = expected_calibration_error(confs_after, accuracies, n_bins=n_bins)

    return TierCalibrationReport(
        tier=tier_name,
        n_total=len(dev_items),
        n_calibrated=len(logprobs),
        n_missing_logprobs=n_missing,
        n_deferred=n_deferred,
        ece_before=ece_before,
        ece_after=ece_after,
        selected_temperature=selected_temp,
    )


def calibrate_non_large_temperatures(
    dev_items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    *,
    tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    candidates: Sequence[float] = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0),
    n_bins: int = 10,
    score_overrides: ScoreOverrides | None = None,
    scorer_thresholds: Mapping[str, float] | None = None,
    key_version: KeyVersion = "v1",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
    test_items: Sequence[RouteItem],
) -> dict[str, TierCalibrationReport]:
    """Calibrate logprob temperature separately for every non-large tier in `tier_order`."""
    ensure_non_test_items(dev_items, test_items)
    non_large = tier_order[:-1] if len(tier_order) > 1 else tier_order
    return {
        tier_name: calibrate_tier_temperature(
            dev_items,
            store,
            tiers,
            tier_name=tier_name,
            sampling_params=sampling_params,
            tier_sampling_params=tier_sampling_params,
            candidates=candidates,
            n_bins=n_bins,
            score_overrides=score_overrides,
            scorer_thresholds=scorer_thresholds,
            key_version=key_version,
            default_body=default_body,
            base_seed=base_seed,
            request_logprobs=request_logprobs,
            top_logprobs=top_logprobs,
            test_items=test_items,
        )
        for tier_name in non_large
    }


def _resolve_temperatures(
    tier_order: Sequence[str],
    temperature: float,
    temperatures_by_tier: Mapping[str, float] | None,
) -> dict[str, float]:
    resolved = {tier: float(temperature) for tier in tier_order}
    if temperatures_by_tier is not None:
        for tier, val in temperatures_by_tier.items():
            resolved[tier] = float(val)
    return resolved


def select_cascade_threshold_on_dev(
    dev_items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    *,
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    temperature: float = 1.0,
    temperatures_by_tier: Mapping[str, float] | None = None,
    thresholds: Sequence[float] = (
        0.50,
        0.55,
        0.60,
        0.65,
        0.70,
        0.75,
        0.80,
        0.85,
        0.90,
        0.95,
    ),
    margin_points: float = 3.0,
    max_escalations: int = 2,
    tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
    score_overrides: ScoreOverrides | None = None,
    key_version: KeyVersion = "v1",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
    test_items: Sequence[RouteItem],
) -> CascadeThresholdSelection:
    """Sweep confidence thresholds on `dev_items` and choose the cheapest meeting B1 - margin."""
    if not thresholds:
        msg = "thresholds must be non-empty"
        raise ValueError(msg)
    ensure_non_test_items(dev_items, test_items)
    eval_items, _ = _filter_scorable_for_tiers(dev_items, tier_order, score_overrides)
    if not eval_items:
        msg = "No scorable items available on dev for cascade threshold selection"
        raise ValueError(msg)

    temp_map = _resolve_temperatures(tier_order, temperature, temperatures_by_tier)
    large_tier = tier_order[-1]
    b1 = evaluate_routed_policy(
        name="B1_large",
        items=eval_items,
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
    b1_score = b1.macro_mean_score if b1.macro_mean_score is not None else b1.mean_score

    sweep: list[ThresholdPoint] = []
    for thresh in thresholds:
        res = evaluate_cascade_b4(
            items=eval_items,
            store=store,
            tiers=tiers,
            confidence_fn=lambda it, t, rec: logprob_confidence_from_record(
                it, t, rec, temperature=temp_map.get(t, temperature)
            ),
            sampling_params=sampling_params,
            tier_sampling_params=tier_sampling_params,
            threshold=float(thresh),
            max_escalations=max_escalations,
            tier_order=tier_order,
            score_overrides=score_overrides,
            key_version=key_version,
            default_body=default_body,
            base_seed=base_seed,
            request_logprobs=request_logprobs,
            top_logprobs=top_logprobs,
        )
        res_score = res.macro_mean_score if res.macro_mean_score is not None else res.mean_score
        sweep.append(
            ThresholdPoint(
                threshold=float(thresh),
                mean_score=res_score,
                total_cost_usd=res.total_cost_usd,
                escalation_rate=res.escalation_rate,
            )
        )

    chosen, meets_margin = _select_under_margin(
        sweep,
        b1_score=b1_score,
        margin_points=margin_points,
        tie_key=lambda pt: pt.threshold,
    )

    stored_temps = (
        dict(temperatures_by_tier)
        if temperatures_by_tier is not None
        else {t: temp_map[t] for t in tier_order[:-1]}
    )
    return CascadeThresholdSelection(
        b1_mean_score=b1_score,
        b1_total_cost_usd=b1.total_cost_usd,
        margin_points=margin_points,
        temperature=temp_map.get(tier_order[0], temperature),
        temperatures_by_tier=stored_temps,
        selected_threshold=chosen.threshold,
        meets_margin=meets_margin,
        sweep=sweep,
    )


def _routing_context_for_item(item: RouteItem) -> RoutingContext:
    has_tools = bool(isinstance(item.agent_spec, Mapping) and item.agent_spec.get("tools"))
    return RoutingContext(
        estimated_input_tokens=estimate_tokens(item.prompt),
        requires_tools=has_tools,
        requires_logprobs=True,
    )


def policy_cost_tables(
    policies: Sequence[OfflineEvalResult],
    b1: OfflineEvalResult,
    tiers: Mapping[str, TierPricing],
    price_ratios: Sequence[float] = (1.0, 5.0, 14.0, 25.0),
) -> tuple[dict[str, MixSummary], dict[str, list[SensitivityPoint]]]:
    """Use the same traffic mix and B1 calls for original and supplemental policies."""
    prices = prices_from_tiers(tiers)
    weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, b1.per_package_scores.keys())
    mix_summaries: dict[str, MixSummary] = {}
    curves: dict[str, list[SensitivityPoint]] = {}
    for res in policies:
        policy_key = "B4_cascade" if res.name.startswith("B4_cascade@") else res.name
        mix_summaries[policy_key] = mix_summary(res.item_costs, weights, prices)
        if policy_key != "B1_large":
            curves[policy_key] = price_ratio_curve(
                res.item_costs, b1.item_costs, weights, prices, ratios=price_ratios
            )
    return mix_summaries, curves


def evaluate_val_with_cost_model(
    val_items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    *,
    models_yaml: Path,
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    selected_temperature: float = 1.0,
    temperatures_by_tier: Mapping[str, float] | None = None,
    selected_threshold: float = 0.70,
    price_ratios: Sequence[float] = (1.0, 5.0, 14.0, 25.0),
    tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
    score_overrides: ScoreOverrides | None = None,
    key_version: KeyVersion = "v1",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
    test_items: Sequence[RouteItem],
) -> ValCalibrationReport:
    """Evaluate offline baselines and traffic-mix cost model on `val_items`."""
    ensure_non_test_items(val_items, test_items)
    computed_overlap = 0

    eval_items, n_deferred = _filter_scorable_for_tiers(val_items, tier_order, score_overrides)
    if not eval_items:
        msg = "No scorable val items available for evaluation"
        raise ValueError(msg)

    temp_map = _resolve_temperatures(tier_order, selected_temperature, temperatures_by_tier)
    caps = load_tier_capabilities(models_yaml)
    rule_router = RuleRouter(caps, tier_order=tier_order)
    comparison = run_offline_baselines(
        items=eval_items,
        store=store,
        tiers=tiers,
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        routers=[rule_router],
        context_fn=_routing_context_for_item,
        cascade_confidence_fn=lambda it, t, rec: logprob_confidence_from_record(
            it, t, rec, temperature=temp_map.get(t, selected_temperature)
        ),
        cascade_thresholds=(selected_threshold,),
        tier_order=tier_order,
        score_overrides=score_overrides,
        key_version=key_version,
        default_body=default_body,
        base_seed=base_seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
    )

    b1_result = next(r for r in comparison.results if r.name == "B1_large")
    mix_summaries, curves = policy_cost_tables(comparison.results, b1_result, tiers, price_ratios)

    stored_temps = (
        dict(temperatures_by_tier)
        if temperatures_by_tier is not None
        else {t: temp_map[t] for t in tier_order[:-1]}
    )
    return ValCalibrationReport(
        n_val_items=len(val_items),
        n_evaluated=len(eval_items),
        n_deferred=n_deferred,
        hard_gate_7_test_overlap=computed_overlap,
        selected_temperature=temp_map.get(tier_order[0], selected_temperature),
        temperatures_by_tier=stored_temps,
        selected_threshold=selected_threshold,
        comparison=comparison,
        mix_summaries=mix_summaries,
        price_ratio_curves=curves,
    )


def select_rule_router_thresholds_on_dev(
    train_items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    *,
    oracle_labels: Mapping[str, OracleLabel],
    models_yaml: Path | None = None,
    tier_capabilities: Mapping[str, TierCapabilities] | None = None,
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    small_thresholds: Sequence[float] = DEFAULT_RULE_SMALL_THRESHOLDS,
    medium_thresholds: Sequence[float] = DEFAULT_RULE_MEDIUM_THRESHOLDS,
    margin_points: float = 3.0,
    tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
    score_overrides: ScoreOverrides | None = None,
    key_version: KeyVersion = "v1",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
    test_items: Sequence[RouteItem],
) -> RuleRouterThresholdSelection:
    """Grid-search `(small_threshold, medium_threshold)` on `train_items` under B1 - margin.

    Uses the exact same dev selection objective (`_select_under_margin`) as learned/cascade
    thresholds, excluding `unsolvable` oracle items (PREREG §2) and enforcing Hard Gate 7.
    """
    ensure_non_test_items(train_items, test_items)
    if tier_capabilities is not None:
        caps = dict(tier_capabilities)
    elif models_yaml is not None:
        caps = load_tier_capabilities(models_yaml)
    else:
        msg = "Either `models_yaml` or `tier_capabilities` must be provided"
        raise ValueError(msg)

    pairs = [
        (float(s), float(m))
        for s in small_thresholds
        for m in medium_thresholds
        if 0.0 < float(s) < float(m) < 1.0
    ]
    if not pairs:
        msg = "No valid (small_threshold, medium_threshold) pairs with 0 < s < m < 1"
        raise ValueError(msg)

    solvable_items: list[RouteItem] = []
    n_unsolvable = 0
    for item in train_items:
        lbl = oracle_labels.get(item.item_id)
        if lbl is not None and lbl.label == UNSOLVABLE:
            n_unsolvable += 1
            continue
        solvable_items.append(item)

    eval_items, n_deferred = _filter_scorable_for_tiers(solvable_items, tier_order, score_overrides)
    if not eval_items:
        msg = "No scorable solvable train items available for RuleRouter threshold selection"
        raise ValueError(msg)

    large_tier = tier_order[-1]
    b1 = evaluate_routed_policy(
        name="B1_large",
        items=eval_items,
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
    b1_score = b1.macro_mean_score if b1.macro_mean_score is not None else b1.mean_score
    contexts = {it.item_id: _routing_context_for_item(it) for it in eval_items}
    oracle_sub = {
        it.item_id: oracle_labels[it.item_id] for it in eval_items if it.item_id in oracle_labels
    }
    use_oracle = len(oracle_sub) == len(eval_items)

    sweep: list[RuleThresholdPoint] = []
    for small_t, medium_t in pairs:
        router = RuleRouter(
            caps,
            small_threshold=small_t,
            medium_threshold=medium_t,
            tier_order=tier_order,
        )
        selected_map: dict[str, str] = {}
        suff_scores: list[float] = []
        for it in eval_items:
            dist = router.score(it.prompt, contexts[it.item_id])
            selected_map[it.item_id] = dist.selected_tier
            suff_scores.append(dist.small_sufficiency_score)

        res = evaluate_routed_policy(
            name=f"rule@{small_t:.2f}/{medium_t:.2f}",
            items=eval_items,
            store=store,
            tiers=tiers,
            tier_selector=lambda it, m=selected_map: m[it.item_id],  # type: ignore[misc]
            sampling_params=sampling_params,
            tier_sampling_params=tier_sampling_params,
            score_overrides=score_overrides,
            small_sufficiency_scores=suff_scores if use_oracle else None,
            oracle_table=oracle_sub if use_oracle else None,
            small_tier_name=tier_order[0],
            key_version=key_version,
            default_body=default_body,
            base_seed=base_seed,
            request_logprobs=request_logprobs,
            top_logprobs=top_logprobs,
        )
        res_score = res.macro_mean_score if res.macro_mean_score is not None else res.mean_score
        sweep.append(
            RuleThresholdPoint(
                small_threshold=small_t,
                medium_threshold=medium_t,
                mean_score=res_score,
                total_cost_usd=res.total_cost_usd,
                tier_counts=res.tier_counts,
                auroc_small_sufficient=res.auroc_small_sufficient,
            )
        )

    chosen, meets_margin = _select_under_margin(
        sweep,
        b1_score=b1_score,
        margin_points=margin_points,
        tie_key=lambda pt: (pt.small_threshold, pt.medium_threshold),
    )
    return RuleRouterThresholdSelection(
        n_total_train=len(train_items),
        n_excluded_unsolvable=n_unsolvable,
        n_deferred=n_deferred,
        n_evaluated=len(eval_items),
        b1_mean_score=b1_score,
        b1_total_cost_usd=b1.total_cost_usd,
        margin_points=margin_points,
        selected_small_threshold=chosen.small_threshold,
        selected_medium_threshold=chosen.medium_threshold,
        meets_margin=meets_margin,
        selected_point=chosen,
        sweep=sweep,
    )
