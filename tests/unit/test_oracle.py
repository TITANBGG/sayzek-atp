"""Unit tests for the fixed 2/3 oracle labelling rule (PREREG §2, docs/metrics.md §2)."""

import pytest

from sayzek.scoring.oracle import (
    DEFAULT_SCORER_THRESHOLDS,
    UNSOLVABLE,
    is_sufficient,
    oracle_label,
    paired_discordance,
    threshold_for_scorer,
)

TIERS = ["small", "medium", "large"]


def test_is_sufficient_needs_two_of_three_correct() -> None:
    """A tier is sufficient when at least 2 of 3 repeats reach the correctness threshold."""
    assert is_sufficient([100.0, 100.0, 0.0])
    assert not is_sufficient([100.0, 0.0, 0.0])
    assert is_sufficient([100.0, 100.0, 100.0])


def test_is_sufficient_respects_threshold_for_partial_scores() -> None:
    """Partial F1 scores count only if they reach the explicit threshold."""
    assert not is_sufficient([80.0, 80.0, 80.0])
    assert is_sufficient([80.0, 80.0, 0.0], correct_threshold=50.0)


def test_is_sufficient_rejects_wrong_repeat_count() -> None:
    """The rule is defined for exactly 3 repeats."""
    with pytest.raises(ValueError):
        is_sufficient([100.0, 100.0])


def test_oracle_label_is_cheapest_sufficient_tier() -> None:
    """Cheapest sufficient tier wins; none sufficient → unsolvable."""
    assert oracle_label({"small": False, "medium": True, "large": True}, TIERS).label == "medium"
    assert oracle_label({"small": True, "medium": True, "large": True}, TIERS).label == "small"
    assert (
        oracle_label({"small": False, "medium": False, "large": False}, TIERS).label == UNSOLVABLE
    )


def test_oracle_label_flags_non_monotonic_items() -> None:
    """Any cheaper sufficient tier followed by a failed costlier tier sets non_monotonic."""
    result = oracle_label({"small": False, "medium": True, "large": False}, TIERS)
    assert result.label == "medium"
    assert result.non_monotonic
    small_only = oracle_label({"small": True, "medium": False, "large": True}, TIERS)
    assert small_only.label == "small"
    assert small_only.non_monotonic
    assert not oracle_label({"small": False, "medium": True, "large": True}, TIERS).non_monotonic


def test_oracle_label_requires_every_tier() -> None:
    """Missing tier verdicts are an error, not a silent 'insufficient'."""
    with pytest.raises(KeyError):
        oracle_label({"small": True, "large": True}, TIERS)


def test_paired_discordance_counts_disagreements() -> None:
    """Discordance = share of items where exactly one of the two systems is correct."""
    a = [True, True, False, False]
    b = [True, False, True, False]
    result = paired_discordance(a, b)
    assert result.n == 4
    assert result.only_a == 1
    assert result.only_b == 1
    assert result.rate == pytest.approx(0.5)
    with pytest.raises(ValueError):
        paired_discordance([True], [True, False])


def test_threshold_for_scorer_defaults_and_overrides() -> None:
    """Per-scorer oracle thresholds follow PREREG 3A rules and allow explicit overrides."""
    assert DEFAULT_SCORER_THRESHOLDS == {
        "numeric": 100.0,
        "label": 100.0,
        "em_f1": 80.0,
        "rubric": 80.0,
        "state_match": 100.0,
    }
    assert threshold_for_scorer("numeric") == 100.0
    assert threshold_for_scorer("label") == 100.0
    assert threshold_for_scorer("em_f1") == 80.0
    assert threshold_for_scorer("rubric") == 80.0
    assert threshold_for_scorer("state_match") == 100.0
    assert threshold_for_scorer("unknown") == 100.0
    assert threshold_for_scorer("em_f1", {"em_f1": 90.0}) == 90.0
