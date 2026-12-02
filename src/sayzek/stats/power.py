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


def paired_non_inferiority_power(
    scores_a: Sequence[float],
    scores_b: Sequence[float],
    *,
    margin_points: float = 3.0,
    alpha: float = 0.05,
    power: float = 0.80,
    correct_threshold: float = 100.0,
    planned_test_size: int = 440,
    min_test_size: int = 400,
) -> PowerAnalysisResult:
    """Estimate required paired test size for one-sided non-inferiority within `margin_points`."""
    if not scores_a or len(scores_a) != len(scores_b):
        msg = "scores_a and scores_b must be non-empty and of equal length"
        raise ValueError(msg)
    if margin_points <= 0.0:
        msg = "margin_points must be > 0"
        raise ValueError(msg)
    if not (0.0 < alpha < 0.5) or not (0.5 < power < 1.0):
        msg = "alpha must be in (0, 0.5) and power must be in (0.5, 1)"
        raise ValueError(msg)

    n = len(scores_a)
    diffs = [float(a) - float(b) for a, b in zip(scores_a, scores_b, strict=True)]
    discordant = sum(
        (float(a) >= correct_threshold) != (float(b) >= correct_threshold)
        for a, b in zip(scores_a, scores_b, strict=True)
    )
    discordance_rate = discordant / n

    mean_diff = sum(diffs) / n
    paired_sd = math.sqrt(sum((d - mean_diff) ** 2 for d in diffs) / (n - 1)) if n > 1 else 0.0

    norm = NormalDist()
    z_sum = norm.inv_cdf(1.0 - alpha) + norm.inv_cdf(power)

    margin_prop = margin_points / 100.0
    n_req_bin = math.ceil((z_sum**2) * discordance_rate / (margin_prop**2))
    n_req_cont = math.ceil((z_sum**2) * (paired_sd**2) / (margin_points**2))
    recommended = max(min_test_size, n_req_bin, n_req_cont)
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
    )


def estimate_oracle_budget(
    *,
    tier_mean_tokens: dict[str, tuple[float, float]],
    tier_prices_per_1m: dict[str, tuple[float, float]],
    n_items: int = 1100,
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
