"""Statistical hypothesis testing and confidence intervals for SAYZEK-ATP."""

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class BootstrapResult:
    """Result of a seeded paired bootstrap confidence interval calculation."""

    mean_diff: float
    ci_low: float
    ci_high: float
    confidence: float
    n_resamples: int
    one_sided_upper: bool
    n_clusters: int | None = None


@dataclass(frozen=True)
class McNemarResult:
    """Result of a paired McNemar test on binary correctness vectors."""

    b: int
    c: int
    statistic: float
    p_value: float
    exact: bool


def _quantile(sorted_values: list[float], q: float) -> float:
    """Compute linear-interpolated quantile on a pre-sorted non-empty list."""
    n = len(sorted_values)
    if n == 1:
        return sorted_values[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    frac = pos - lo
    return sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac


def paired_bootstrap_ci(
    scores_a: Sequence[float],
    scores_b: Sequence[float],
    *,
    n_resamples: int = 10_000,
    confidence: float = 0.95,
    seed: int = 42,
    one_sided_upper: bool = False,
    cluster_ids: Sequence[str] | None = None,
) -> BootstrapResult:
    """Compute a paired bootstrap confidence interval for `mean(scores_a - scores_b)`.

    When `cluster_ids` is provided, performs cluster-level block bootstrap (sampling
    connected components / clusters with replacement and computing the ratio mean
    over sampled items). When omitted, uses standard item-level i.i.d. resampling.
    """
    if not scores_a or len(scores_a) != len(scores_b):
        msg = "scores_a and scores_b must be non-empty and of equal length"
        raise ValueError(msg)
    if n_resamples < 1:
        msg = "n_resamples must be >= 1"
        raise ValueError(msg)
    if not (0.0 < confidence < 1.0):
        msg = "confidence must be strictly between 0 and 1"
        raise ValueError(msg)

    diffs = [float(a) - float(b) for a, b in zip(scores_a, scores_b, strict=True)]
    n = len(diffs)
    mean_diff = sum(diffs) / n

    rng = random.Random(seed)
    boot_means: list[float] = []
    n_clusters: int | None = None

    if cluster_ids is None:
        for _ in range(n_resamples):
            sample_sum = 0.0
            for _idx in range(n):
                sample_sum += diffs[rng.randrange(n)]
            boot_means.append(sample_sum / n)
    else:
        if len(cluster_ids) != n or any(not cid for cid in cluster_ids):
            msg = "cluster_ids must match scores length and contain non-empty cluster IDs"
            raise ValueError(msg)
        clusters_by_id: dict[str, list[float]] = {}
        for diff, cid in zip(diffs, cluster_ids, strict=True):
            clusters_by_id.setdefault(cid, []).append(diff)
        cluster_stats = [(sum(vals), len(vals)) for vals in clusters_by_id.values()]
        n_clusters = len(cluster_stats)
        for _ in range(n_resamples):
            sample_sum = 0.0
            sample_count = 0
            for _idx in range(n_clusters):
                c_sum, c_len = cluster_stats[rng.randrange(n_clusters)]
                sample_sum += c_sum
                sample_count += c_len
            boot_means.append(sample_sum / sample_count)

    boot_means.sort()

    if one_sided_upper:
        ci_low = -math.inf
        ci_high = _quantile(boot_means, confidence)
    else:
        alpha = 1.0 - confidence
        ci_low = _quantile(boot_means, alpha / 2.0)
        ci_high = _quantile(boot_means, 1.0 - alpha / 2.0)

    return BootstrapResult(
        mean_diff=mean_diff,
        ci_low=ci_low,
        ci_high=ci_high,
        confidence=confidence,
        n_resamples=n_resamples,
        one_sided_upper=one_sided_upper,
        n_clusters=n_clusters,
    )


def mcnemar_test(
    correct_a: Sequence[bool],
    correct_b: Sequence[bool],
    *,
    exact_threshold: int = 25,
) -> McNemarResult:
    """Run paired McNemar test (exact binomial when `b + c < exact_threshold`)."""
    if not correct_a or len(correct_a) != len(correct_b):
        msg = "correct_a and correct_b must be non-empty and of equal length"
        raise ValueError(msg)

    b = 0
    c = 0
    for a, b_val in zip(correct_a, correct_b, strict=True):
        if a and not b_val:
            b += 1
        elif not a and b_val:
            c += 1

    n_disc = b + c
    if n_disc == 0:
        return McNemarResult(b=0, c=0, statistic=0.0, p_value=1.0, exact=n_disc < exact_threshold)

    if n_disc < exact_threshold:
        k_max = min(b, c)
        # Sum the binomial tail in log space: `comb(n, k) * 0.5**n` overflows float for large
        # `n` when `exact_threshold` is raised (AUD-ENG-08).
        log_terms = [
            math.lgamma(n_disc + 1) - math.lgamma(k + 1) - math.lgamma(n_disc - k + 1)
            for k in range(k_max + 1)
        ]
        peak = max(log_terms)
        log_tail = (
            peak + math.log(sum(math.exp(t - peak) for t in log_terms)) + n_disc * math.log(0.5)
        )
        p_val = min(1.0, 2.0 * math.exp(log_tail))
        return McNemarResult(b=b, c=c, statistic=float(k_max), p_value=p_val, exact=True)

    diff = abs(b - c)
    chi2 = ((max(0.0, diff - 1.0)) ** 2) / n_disc
    p_val = math.erfc(math.sqrt(chi2 / 2.0))
    return McNemarResult(b=b, c=c, statistic=chi2, p_value=p_val, exact=False)


def holm_correction(
    p_values: Sequence[float],
    alpha: float = 0.05,
) -> list[tuple[float, bool]]:
    """Apply Holm-Bonferroni step-down adjustment preserving input order."""
    if not (0.0 < alpha < 1.0):
        msg = "alpha must be strictly between 0 and 1"
        raise ValueError(msg)
    for p in p_values:
        if not (0.0 <= p <= 1.0):
            msg = f"Invalid p-value {p}; expected [0, 1]"
            raise ValueError(msg)

    m = len(p_values)
    if m == 0:
        return []

    indexed = sorted(enumerate(p_values), key=lambda item: item[1])
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p_val) in enumerate(indexed):
        scaled = min(1.0, p_val * (m - rank))
        running_max = max(running_max, scaled)
        adjusted[orig_idx] = running_max

    return [(adj_p, adj_p <= alpha) for adj_p in adjusted]
