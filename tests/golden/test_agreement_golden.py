"""Golden tests for Cohen's kappa used in Faz 0.12 blind cross-labelling (PREREG §6)."""

import pytest

from sayzek.stats.agreement import cohen_kappa


def test_cohen_kappa_hand_computed_symmetric_marginals() -> None:
    # po = 8/10 = 0.8; both raters say "evet" 5/10 -> pe = 0.5; kappa = (0.8-0.5)/(1-0.5) = 0.6
    a = ["evet"] * 5 + ["hayir"] * 5
    b = ["evet"] * 4 + ["hayir"] * 5 + ["evet"]
    assert cohen_kappa(a, b) == pytest.approx(0.6)


def test_cohen_kappa_hand_computed_asymmetric_marginals() -> None:
    # po = 0.75; pe = 0.75*0.5 + 0.25*0.5 = 0.5; kappa = 0.5
    a = ["evet", "evet", "evet", "hayir"]
    b = ["evet", "evet", "hayir", "hayir"]
    assert cohen_kappa(a, b) == pytest.approx(0.5)


def test_cohen_kappa_perfect_agreement_is_one() -> None:
    labels = ["evet", "hayir", "evet", "hayir", "hayir"]
    assert cohen_kappa(labels, list(labels)) == pytest.approx(1.0)


def test_cohen_kappa_chance_level_is_zero() -> None:
    a = ["evet", "evet", "hayir", "hayir"]
    b = ["evet", "hayir", "evet", "hayir"]
    assert cohen_kappa(a, b) == pytest.approx(0.0)


def test_cohen_kappa_single_class_is_undefined() -> None:
    # pe == 1 makes the denominator zero; kappa is undefined and must not be reported as 1.0.
    assert cohen_kappa(["evet"] * 4, ["evet"] * 4) is None


def test_cohen_kappa_rejects_length_mismatch_and_empty() -> None:
    with pytest.raises(ValueError, match="same length"):
        cohen_kappa(["evet"], ["evet", "hayir"])
    with pytest.raises(ValueError, match="empty"):
        cohen_kappa([], [])
