"""Fixed 2/3 oracle labelling rule (PREREG §2) and paired discordance for power analysis."""

from collections.abc import Mapping, Sequence

from pydantic import BaseModel

UNSOLVABLE = "unsolvable"
REQUIRED_REPEATS = 3
MIN_CORRECT = 2
DEFAULT_SCORER_THRESHOLDS: dict[str, float] = {
    "numeric": 100.0,
    "label": 100.0,
    "em_f1": 80.0,
    "rubric": 80.0,
    # TODO(karar): state_match threshold awaits ADR-010 (Faz 1.3); do not fabricate before T09.
}


def threshold_for_scorer(
    scorer_type: str,
    thresholds: Mapping[str, float] | None = None,
    *,
    default: float = 100.0,
) -> float:
    """Return the oracle correctness threshold (0–100) for `scorer_type`."""
    mapping = thresholds if thresholds is not None else DEFAULT_SCORER_THRESHOLDS
    return float(mapping.get(scorer_type, default))


class OracleLabel(BaseModel):
    """Oracle verdict for one item."""

    label: str
    non_monotonic: bool


class Discordance(BaseModel):
    """Paired disagreement counts between two systems on the same items."""

    n: int
    only_a: int
    only_b: int
    rate: float


def is_sufficient(repeat_scores: Sequence[float], *, correct_threshold: float = 100.0) -> bool:
    """Return True if at least 2 of exactly 3 repeats score `>= correct_threshold`."""
    if len(repeat_scores) != REQUIRED_REPEATS:
        msg = f"Oracle rule needs exactly {REQUIRED_REPEATS} repeats, got {len(repeat_scores)}"
        raise ValueError(msg)
    return sum(score >= correct_threshold for score in repeat_scores) >= MIN_CORRECT


def oracle_label(sufficient: Mapping[str, bool], tier_order: Sequence[str]) -> OracleLabel:
    """Cheapest sufficient tier in `tier_order` (cheap → expensive), else `unsolvable`.

    Items where any cheaper tier is sufficient while the immediately costlier tier is not
    are flagged non-monotonic.
    """
    verdicts = [sufficient[tier] for tier in tier_order]
    label = next(
        (tier for tier, ok in zip(tier_order, verdicts, strict=True) if ok),
        UNSOLVABLE,
    )
    non_monotonic = any(verdicts[i] and not verdicts[i + 1] for i in range(len(verdicts) - 1))
    return OracleLabel(label=label, non_monotonic=non_monotonic)


def paired_discordance(correct_a: Sequence[bool], correct_b: Sequence[bool]) -> Discordance:
    """Share of items where exactly one of two systems is correct (McNemar discordant pairs)."""
    if len(correct_a) != len(correct_b):
        msg = "Paired sequences must have equal length"
        raise ValueError(msg)
    only_a = sum(a and not b for a, b in zip(correct_a, correct_b, strict=True))
    only_b = sum(b and not a for a, b in zip(correct_a, correct_b, strict=True))
    n = len(correct_a)
    return Discordance(n=n, only_a=only_a, only_b=only_b, rate=(only_a + only_b) / n if n else 0.0)
