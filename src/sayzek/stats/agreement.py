"""Inter-rater agreement and rank correlation statistics (Cohen's kappa, Spearman rho)."""

from collections import Counter
from collections.abc import Hashable, Sequence
from math import sqrt
from typing import Literal


def cohen_kappa(a: Sequence[Hashable], b: Sequence[Hashable]) -> float | None:
    """Return Cohen's kappa for two aligned label sequences.

    Returns ``None`` when chance agreement equals 1 (both raters used a single identical class),
    because kappa is then undefined; reporting 1.0 would overstate agreement.
    """
    if len(a) != len(b):
        msg = f"Label sequences must have the same length, got {len(a)} and {len(b)}"
        raise ValueError(msg)
    n = len(a)
    if n == 0:
        msg = "Cannot compute kappa on empty label sequences"
        raise ValueError(msg)
    observed = sum(1 for x, y in zip(a, b, strict=True) if x == y) / n
    count_a = Counter(a)
    count_b = Counter(b)
    expected = sum(count_a[label] * count_b[label] for label in count_a) / (n * n)
    if expected >= 1.0:
        return None
    return (observed - expected) / (1.0 - expected)


def weighted_cohen_kappa(
    a: Sequence[float | int],
    b: Sequence[float | int],
    *,
    weights: Literal["linear", "quadratic"] = "quadratic",
) -> float | None:
    """Compute linear or quadratic weighted Cohen's kappa over aligned ordinal/numeric ratings.

    Returns ``None`` when expected chance disagreement is zero (single-class ratings).
    """
    if weights not in ("linear", "quadratic"):
        msg = f"Unsupported weights mode {weights!r}; expected 'linear' or 'quadratic'"
        raise ValueError(msg)
    if len(a) != len(b):
        msg = f"Rating sequences must have the same length, got {len(a)} and {len(b)}"
        raise ValueError(msg)
    n = len(a)
    if n == 0:
        msg = "Cannot compute weighted kappa on empty rating sequences"
        raise ValueError(msg)

    levels = sorted({float(x) for x in a} | {float(y) for y in b})
    if len(levels) < 2:
        return None
    span = levels[-1] - levels[0]
    idx = {val: pos for pos, val in enumerate(levels)}
    k = len(levels)

    observed_counts = [[0] * k for _ in range(k)]
    hist_a = [0] * k
    hist_b = [0] * k
    for x, y in zip(a, b, strict=True):
        ia = idx[float(x)]
        ib = idx[float(y)]
        observed_counts[ia][ib] += 1
        hist_a[ia] += 1
        hist_b[ib] += 1

    obs_weighted = 0.0
    exp_weighted = 0.0
    for i in range(k):
        for j in range(k):
            diff = abs(levels[i] - levels[j]) / span
            w = diff if weights == "linear" else diff * diff
            obs_weighted += w * (observed_counts[i][j] / n)
            exp_weighted += w * ((hist_a[i] * hist_b[j]) / (n * n))

    if exp_weighted <= 0.0:
        return None
    return 1.0 - (obs_weighted / exp_weighted)


def _average_ranks(values: Sequence[float]) -> list[float]:
    n = len(values)
    indexed = sorted(enumerate(values), key=lambda pair: pair[1])
    ranks = [0.0] * n
    pos = 0
    while pos < n:
        end = pos + 1
        while end < n and indexed[end][1] == indexed[pos][1]:
            end += 1
        avg_rank = 0.5 * ((pos + 1) + end)
        for j in range(pos, end):
            ranks[indexed[j][0]] = avg_rank
        pos = end
    return ranks


def spearman_correlation(x: Sequence[float | int], y: Sequence[float | int]) -> float | None:
    """Compute Spearman rank correlation with mid-ranks for ties; None if constant or n < 2."""
    if len(x) != len(y):
        msg = f"Sequences must have the same length, got {len(x)} and {len(y)}"
        raise ValueError(msg)
    if len(x) < 2:
        return None
    rx = _average_ranks([float(v) for v in x])
    ry = _average_ranks([float(v) for v in y])
    mean_x = sum(rx) / len(rx)
    mean_y = sum(ry) / len(ry)
    num = sum((a - mean_x) * (b - mean_y) for a, b in zip(rx, ry, strict=True))
    den_x = sum((a - mean_x) ** 2 for a in rx)
    den_y = sum((b - mean_y) ** 2 for b in ry)
    denom = sqrt(den_x * den_y)
    if denom <= 0.0:
        return None
    return num / denom


def krippendorff_alpha_nominal(units: Sequence[Sequence[Hashable]]) -> float | None:
    """Krippendorff's alpha for nominal labels; the number of raters may differ per unit.

    Units with fewer than two labels say nothing about agreement and are skipped. Returns ``None``
    when all remaining labels are the same, because alpha is then undefined.
    """
    counts = [Counter(unit) for unit in units if len(unit) >= 2]
    totals: Counter[Hashable] = sum(counts, Counter())
    n = totals.total()
    expected = n * n - sum(count * count for count in totals.values())
    if expected == 0:
        return None
    observed = sum(
        (unit.total() ** 2 - sum(count * count for count in unit.values())) / (unit.total() - 1)
        for unit in counts
    )
    return 1.0 - (n - 1) * observed / expected
