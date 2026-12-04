"""Binomial confidence intervals shared by scripts and reports."""

import math

_Z_95 = 1.959963984540054


def wilson_ci(successes: int, total: int, z: float = _Z_95) -> tuple[float, float]:
    """Return the Wilson score confidence interval as percentages `(low_pct, high_pct)`.

    Bounds are rounded to one decimal; `total <= 0` yields `(0.0, 0.0)`.
    """
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half_width = (z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)
    low = max(0.0, (center - half_width) * 100.0)
    high = min(100.0, (center + half_width) * 100.0)
    return (round(low, 1), round(high, 1))
