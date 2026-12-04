"""Sample-size power analysis and ~9,900-call oracle compute budget estimator (Faz 0.15)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import NormalDist


@dataclass(frozen=True)
class PowerAnalysisResult:
    """Required test-set size for a paired non-inferiority claim at margin `delta_max`."""

    margin_points: float
    alpha: float
    power: float
    n_pilot: int
    discordance_rate: float
    paired_sd_points: float
    n_required_binary: int
    n_required_continuous: int
    recommended_test_size: int
    planned_test_size: int
    achievable_with_planned: bool
    reporting_mode: str
    icc: float = 0.0
    mean_cluster_size: float = 1.0
    design_effect: float = 1.0
    n_required_binary_deff: int = 0
    n_required_continuous_deff: int = 0


@dataclass(frozen=True)
class DeffBudgetRow:
    """One scenario in the `(ICC, m)` cluster-adjusted sample-size and budget sensitivity grid."""

    icc: float
    mean_cluster_size: float
    design_effect: float
    required_test_size: int
    total_dataset_size: int
    oracle_calls: int
    components_per_package: int
    estimated_total_tokens: int | None
    estimated_days_at_quota: float | None


@dataclass(frozen=True)
class OracleBudgetEstimate:
    """Projected token and EVREN credit budget for full-scale oracle labeling."""

    n_items: int
    n_tiers: int
    repeats: int
    total_calls: int
    estimated_tokens_in: int
    estimated_tokens_out: int
    estimated_total_tokens: int
    estimated_credits_offpeak: float
    estimated_credits_peak_x2: float
    daily_token_quota: int
    estimated_days_at_quota: float
    per_run_token_cap: int
    per_run_credit_cap: float


def anova_icc(groups: Sequence[Sequence[float]]) -> float:
    """Estimate the one-way random-effects intraclass correlation ICC(1) from clustered values.

    Uses the ANOVA estimator with the `n0` adjustment for unequal cluster sizes:
    `ICC = (MSB - MSW) / (MSB + (n0 - 1) * MSW)`, `n0 = (N - sum(n_i^2) / N) / (k - 1)`.
    Negative estimates (more spread within than between clusters) are truncated to `0.0`, and
    data with no variance at all yields `0.0`. This is the estimator fixed for the K3
    `ICC_val` measurement (PREREG section 4c).
    """
    clusters = [[float(v) for v in g] for g in groups if len(g) > 0]
    k = len(clusters)
    n_total = sum(len(g) for g in clusters)
    if k < 2:
        msg = "anova_icc needs at least two non-empty clusters"
        raise ValueError(msg)
    if n_total - k < 1:
        msg = "anova_icc needs at least one cluster with two or more values"
        raise ValueError(msg)

    grand_mean = sum(sum(g) for g in clusters) / n_total
    means = [sum(g) / len(g) for g in clusters]
    ss_between = sum(len(g) * (m - grand_mean) ** 2 for g, m in zip(clusters, means, strict=True))
    ss_within = sum(sum((v - m) ** 2 for v in g) for g, m in zip(clusters, means, strict=True))
    ms_between = ss_between / (k - 1)
    ms_within = ss_within / (n_total - k)
    n0 = (n_total - sum(len(g) ** 2 for g in clusters) / n_total) / (k - 1)
    denominator = ms_between + (n0 - 1.0) * ms_within
    if denominator <= 0.0:
        return 0.0
    return min(1.0, max(0.0, (ms_between - ms_within) / denominator))


def design_effect(mean_cluster_size: float, icc: float) -> float:
    """Compute Kish cluster design effect `DEFF = 1 + (m - 1) * ICC`."""
    if mean_cluster_size < 1.0:
        msg = "mean_cluster_size must be >= 1.0"
        raise ValueError(msg)
    if not (0.0 <= icc <= 1.0):
        msg = "icc must be in [0.0, 1.0]"
        raise ValueError(msg)
    return 1.0 + (mean_cluster_size - 1.0) * icc


def paired_non_inferiority_power(
    scores_a: Sequence[float],
    scores_b: Sequence[float],
    *,
    margin_points: float = 3.0,
    alpha: float = 0.05,
    power: float = 0.80,
    correct_threshold: float = 100.0,
    correct_thresholds: Sequence[float] | None = None,
    planned_test_size: int = 440,
    min_test_size: int = 400,
    icc: float = 0.0,
    mean_cluster_size: float = 1.0,
) -> PowerAnalysisResult:
    """Estimate required paired test size for one-sided non-inferiority within `margin_points`.

    `correct_thresholds`, when given, holds one oracle correctness threshold per item (e.g. 80
    for `em_f1`, 100 for `numeric`) and overrides the scalar `correct_threshold` (AUD-RES-04).
    """
    if not scores_a or len(scores_a) != len(scores_b):
        msg = "scores_a and scores_b must be non-empty and of equal length"
        raise ValueError(msg)
    if correct_thresholds is not None and len(correct_thresholds) != len(scores_a):
        msg = "correct_thresholds must align one-to-one with the scores"
        raise ValueError(msg)
    thresholds = (
        [float(t) for t in correct_thresholds]
        if correct_thresholds is not None
        else [float(correct_threshold)] * len(scores_a)
    )
    if margin_points <= 0.0:
        msg = "margin_points must be > 0"
        raise ValueError(msg)
    if not (0.0 < alpha < 0.5) or not (0.5 < power < 1.0):
        msg = "alpha must be in (0, 0.5) and power must be in (0.5, 1)"
        raise ValueError(msg)

    deff = design_effect(mean_cluster_size, icc)
    n = len(scores_a)
    diffs = [float(a) - float(b) for a, b in zip(scores_a, scores_b, strict=True)]
    discordant = sum(
        (float(a) >= thr) != (float(b) >= thr)
        for a, b, thr in zip(scores_a, scores_b, thresholds, strict=True)
    )
    discordance_rate = discordant / n

    mean_diff = sum(diffs) / n
    paired_sd = math.sqrt(sum((d - mean_diff) ** 2 for d in diffs) / (n - 1)) if n > 1 else 0.0

    norm = NormalDist()
    z_sum = norm.inv_cdf(1.0 - alpha) + norm.inv_cdf(power)

    margin_prop = margin_points / 100.0
    n_req_bin_raw = (z_sum**2) * discordance_rate / (margin_prop**2)
    n_req_cont_raw = (z_sum**2) * (paired_sd**2) / (margin_points**2)
    n_req_bin = math.ceil(n_req_bin_raw)
    n_req_cont = math.ceil(n_req_cont_raw)
    n_req_bin_deff = math.ceil(n_req_bin_raw * deff)
    n_req_cont_deff = math.ceil(n_req_cont_raw * deff)
    recommended = max(min_test_size, n_req_bin_deff, n_req_cont_deff)
    achievable = recommended <= planned_test_size
    reporting_mode = "non_inferiority" if achievable else "diff_plus_ci"

    return PowerAnalysisResult(
        margin_points=margin_points,
        alpha=alpha,
        power=power,
        n_pilot=n,
        discordance_rate=discordance_rate,
        paired_sd_points=paired_sd,
        n_required_binary=n_req_bin,
        n_required_continuous=n_req_cont,
        recommended_test_size=recommended,
        planned_test_size=planned_test_size,
        achievable_with_planned=achievable,
        reporting_mode=reporting_mode,
        icc=icc,
        mean_cluster_size=mean_cluster_size,
        design_effect=deff,
        n_required_binary_deff=n_req_bin_deff,
        n_required_continuous_deff=n_req_cont_deff,
    )


def build_deff_budget_grid(
    scores_a: Sequence[float],
    scores_b: Sequence[float],
    *,
    icc_values: Sequence[float] = (0.05, 0.15, 0.25),
    cluster_sizes: Sequence[float] = (3.0, 4.0, 6.0, 8.0),
    margin_points: float = 3.0,
    alpha: float = 0.05,
    power: float = 0.80,
    correct_threshold: float = 100.0,
    min_test_size: int = 400,
    test_fraction: float = 0.40,
    n_tiers: int = 3,
    repeats: int = 3,
    n_packages: int = 5,
    tier_mean_tokens: dict[str, tuple[float, float]] | None = None,
    daily_token_quota: int = 10_000_000,
) -> list[DeffBudgetRow]:
    """Build an `ICC × m` sensitivity grid of required test sizes and EVREN oracle budgets."""
    if not (0.0 < test_fraction <= 1.0):
        msg = "test_fraction must be in (0, 1]"
        raise ValueError(msg)
    if n_tiers < 1 or repeats < 1 or n_packages < 1 or daily_token_quota < 1:
        msg = "n_tiers, repeats, n_packages, and daily_token_quota must be >= 1"
        raise ValueError(msg)

    has_measured_tokens = (
        tier_mean_tokens is not None
        and len(tier_mean_tokens) == n_tiers
        and all(
            in_tok >= 0.0 and out_tok >= 0.0 and (in_tok + out_tok) > 0.0
            for in_tok, out_tok in tier_mean_tokens.values()
        )
    )
    sum_in_per_call = sum(v[0] for v in tier_mean_tokens.values()) if tier_mean_tokens else 0.0
    sum_out_per_call = sum(v[1] for v in tier_mean_tokens.values()) if tier_mean_tokens else 0.0

    rows: list[DeffBudgetRow] = []
    for icc_val in icc_values:
        for cluster_size in cluster_sizes:
            res = paired_non_inferiority_power(
                scores_a,
                scores_b,
                margin_points=margin_points,
                alpha=alpha,
                power=power,
                correct_threshold=correct_threshold,
                min_test_size=min_test_size,
                icc=icc_val,
                mean_cluster_size=cluster_size,
            )
            req_test = res.recommended_test_size
            total_items = math.ceil(req_test / test_fraction)
            calls = total_items * n_tiers * repeats
            comp_per_pkg = math.ceil(total_items / (n_packages * cluster_size))
            if has_measured_tokens:
                est_tokens = math.ceil(sum_in_per_call * total_items * repeats) + math.ceil(
                    sum_out_per_call * total_items * repeats
                )
                est_days = est_tokens / daily_token_quota
            else:
                est_tokens = None
                est_days = None

            rows.append(
                DeffBudgetRow(
                    icc=icc_val,
                    mean_cluster_size=cluster_size,
                    design_effect=res.design_effect,
                    required_test_size=req_test,
                    total_dataset_size=total_items,
                    oracle_calls=calls,
                    components_per_package=comp_per_pkg,
                    estimated_total_tokens=est_tokens,
                    estimated_days_at_quota=est_days,
                )
            )
    return rows


def estimate_oracle_budget(
    *,
    tier_mean_tokens: dict[str, tuple[float, float]],
    tier_prices_per_1m: dict[str, tuple[float, float]],
    n_items: int = 900,
    repeats: int = 3,
    daily_token_quota: int = 10_000_000,
    safety_factor: float = 1.2,
) -> OracleBudgetEstimate:
    """Scale pilot per-call token averages and tier prices to full oracle collection."""
    if not tier_mean_tokens or n_items < 1 or repeats < 1:
        msg = "tier_mean_tokens must be non-empty and n_items/repeats must be >= 1"
        raise ValueError(msg)
    if daily_token_quota < 1 or safety_factor < 1.0:
        msg = "daily_token_quota must be >= 1 and safety_factor must be >= 1.0"
        raise ValueError(msg)

    n_tiers = len(tier_mean_tokens)
    calls_per_tier = n_items * repeats
    total_calls = calls_per_tier * n_tiers

    est_in = 0.0
    est_out = 0.0
    est_credits = 0.0
    for tier_name, (mean_in, mean_out) in tier_mean_tokens.items():
        tier_in = mean_in * calls_per_tier
        tier_out = mean_out * calls_per_tier
        est_in += tier_in
        est_out += tier_out
        price_in, price_out = tier_prices_per_1m.get(tier_name, (0.0, 0.0))
        est_credits += (tier_in / 1_000_000.0) * price_in + (tier_out / 1_000_000.0) * price_out

    tokens_in_int = math.ceil(est_in)
    tokens_out_int = math.ceil(est_out)
    total_tokens = tokens_in_int + tokens_out_int
    days = total_tokens / daily_token_quota

    return OracleBudgetEstimate(
        n_items=n_items,
        n_tiers=n_tiers,
        repeats=repeats,
        total_calls=total_calls,
        estimated_tokens_in=tokens_in_int,
        estimated_tokens_out=tokens_out_int,
        estimated_total_tokens=total_tokens,
        estimated_credits_offpeak=est_credits,
        estimated_credits_peak_x2=est_credits * 2.0,
        daily_token_quota=daily_token_quota,
        estimated_days_at_quota=days,
        per_run_token_cap=math.ceil(total_tokens * safety_factor),
        per_run_credit_cap=est_credits * safety_factor,
    )
