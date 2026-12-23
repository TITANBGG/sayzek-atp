"""Tests for the task-type routing baseline (`scripts/faz1_package_baseline.py`)."""

from __future__ import annotations

import pytest
from scripts.faz1_package_baseline import (
    compare_policies,
    macro_scale,
    select_package_rule,
    size_by_policy,
    task_type_probability,
)

from sayzek.sim import RouteItem


def _item(item_id: str, package: str, group: str | None = None) -> RouteItem:
    return RouteItem(
        item_id=item_id,
        package=package,
        prompt=f"Soru {item_id}",
        gold_answer="1",
        scorer_type="numeric",
        template_id=f"tpl-{group or item_id}",
        source_group_id=f"src-{group or item_id}",
    )


def _scores(small: float, medium: float, large: float) -> dict[str, list[float]]:
    return {"small": [small] * 3, "medium": [medium] * 3, "large": [large] * 3}


def test_rule_picks_cheapest_tier_within_margin_of_large() -> None:
    items = [_item("a", "numeric"), _item("b", "extraction"), _item("c", "agent")]
    scores = {
        "a": _scores(50, 40, 80),
        "b": _scores(77, 90, 80),  # exactly on the 3-point margin: small is enough
        "c": _scores(76.9, 90, 80),
    }
    assert select_package_rule(items, scores) == {
        "numeric": "large",
        "extraction": "small",
        "agent": "medium",
    }


def test_task_type_alone_ranks_questions_by_the_train_rate_of_their_package() -> None:
    train = [_item("a", "numeric"), _item("b", "numeric"), _item("c", "extraction")]
    small_is_enough = {"a": False, "b": True, "c": True}
    val = [_item("v1", "numeric"), _item("v2", "extraction")]
    assert task_type_probability(train, small_is_enough, val) == {"v1": 0.5, "v2": 1.0}


def test_macro_scale_makes_plain_mean_equal_weighted_macro() -> None:
    items = [_item("a", "numeric"), _item("b", "numeric"), _item("c", "extraction")]
    scale = macro_scale(items)
    values = [100.0, 0.0, 80.0]
    mean = sum(s * v for s, v in zip(scale, values, strict=True)) / 3
    # PREREG weights: numeric 200, extraction 250.
    assert mean == pytest.approx((200 * 50 + 250 * 80) / 450)


def test_compare_policies_reports_macro_saving_and_difference() -> None:
    items = [_item("a", "numeric"), _item("b", "extraction")]
    scores = {"a": _scores(0, 0, 100), "b": _scores(100, 100, 100)}
    costs = {
        (i, t): c for i in "ab" for t, c in {"small": 1.0, "medium": 2.0, "large": 10.0}.items()
    }
    policies = {
        "B1_large": {"a": "large", "b": "large"},
        "rule": {"a": "large", "b": "small"},
    }
    rows = compare_policies(items, scores, costs, policies, n_resamples=50)
    assert rows["rule"]["macro"] == pytest.approx(100.0)
    assert rows["rule"]["cost_saving_vs_b1_pct"] == pytest.approx(45.0)
    assert rows["rule"]["b1_minus_policy"]["mean"] == pytest.approx(0.0)
    assert rows["rule"]["tier_counts"] == {"large": 1, "small": 1}


def test_size_shrinks_when_policy_agrees_with_large() -> None:
    items = [_item(f"i{n}", "numeric", group=f"g{n // 4}") for n in range(40)]
    scores = {
        it.item_id: _scores(0 if n % 2 else 100, 0, 100 if n % 4 else 0)
        for n, it in enumerate(items)
    }
    policies = {
        "B0_small": {it.item_id: "small" for it in items},
        "mostly_large": {it.item_id: "small" if n < 8 else "large" for n, it in enumerate(items)},
    }
    sizes = size_by_policy(items, scores, policies)
    assert sizes["mostly_large"].required_test_size < sizes["B0_small"].required_test_size
