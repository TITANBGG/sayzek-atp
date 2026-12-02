"""Inter-rater agreement statistics (Cohen's kappa) for blind cross-labelling (PREREG §6)."""

from collections import Counter
from collections.abc import Hashable, Sequence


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
