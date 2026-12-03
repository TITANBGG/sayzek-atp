"""Faz 1.1: ICC estimation on val and the K3 final test-size rule (PREREG §4b, §4c)."""

import pytest

from sayzek.sim.sizing import final_test_size_from_val
from sayzek.sim.splits import RouteItem, connected_component_ids
from sayzek.stats import anova_icc


def test_anova_icc_balanced_golden() -> None:
    """Balanced one-way ANOVA ICC(1): groups [1,2],[3,4] -> (4-0.5)/(4+0.5)."""
    assert anova_icc([[1.0, 2.0], [3.0, 4.0]]) == pytest.approx(3.5 / 4.5)


def test_anova_icc_unbalanced_golden_uses_n0() -> None:
    """Unequal cluster sizes use the n0 adjustment: [0,0,1],[1,1] -> 0.3684."""
    assert anova_icc([[0.0, 0.0, 1.0], [1.0, 1.0]]) == pytest.approx(0.31111 / 0.84444, abs=1e-4)


def test_anova_icc_truncates_negative_and_handles_zero_variance() -> None:
    """Within-cluster spread larger than between-cluster spread is truncated to 0."""
    assert anova_icc([[0.0, 100.0], [0.0, 100.0]]) == 0.0
    assert anova_icc([[5.0, 5.0], [5.0, 5.0]]) == 0.0


def test_anova_icc_rejects_degenerate_input() -> None:
    """At least two clusters and one within-cluster degree of freedom are required."""
    with pytest.raises(ValueError):
        anova_icc([[1.0, 2.0]])
    with pytest.raises(ValueError):
        anova_icc([[1.0], [2.0]])


def _item(item_id: str, template: str, source: str, package: str = "sayisal") -> RouteItem:
    return RouteItem(
        item_id=item_id,
        package=package,
        prompt=f"soru {item_id}",
        gold_answer="1",
        scorer_type="numeric",
        template_id=template,
        source_group_id=source,
    )


def test_connected_component_ids_merges_shared_template_or_source() -> None:
    """Items sharing a template or a source group transitively land in one component."""
    items = [
        _item("a", "t1", "s1"),
        _item("b", "t1", "s2"),
        _item("c", "t2", "s2"),
        _item("d", "t3", "s3"),
    ]
    ids = connected_component_ids(items)
    assert ids["a"] == ids["b"] == ids["c"]
    assert ids["d"] != ids["a"]


def test_final_test_size_applies_icc_floor_and_val_cluster_size() -> None:
    """K3: DEFF uses max(ICC_val, 0.25) and the mean component size measured on val."""
    items = [_item(f"i{k}", f"t{k // 4}", f"s{k // 4}") for k in range(40)]
    # Mostly agreeing tiers with scattered disagreements spread across components.
    small = [100.0] * 40
    large = [100.0 if k % 5 else 0.0 for k in range(40)]
    decision = final_test_size_from_val(items, small, large)

    assert decision.n_val == 40
    assert decision.n_components == 10
    assert decision.mean_cluster_size == pytest.approx(4.0)
    assert decision.icc_used == pytest.approx(max(decision.icc_val, 0.25))
    assert decision.design_effect == pytest.approx(1.0 + 3.0 * decision.icc_used)
    assert decision.required_test_size >= 400
    assert decision.total_dataset_size == -(-decision.required_test_size * 10 // 4)


def test_final_test_size_uses_measured_icc_when_above_floor() -> None:
    """A val ICC above 0.25 (disagreement concentrated in whole components) is used as is."""
    items = [_item(f"i{k}", f"t{k // 4}", f"s{k // 4}") for k in range(40)]
    small = [100.0] * 40
    large = [0.0 if (k // 4) % 3 == 0 else 100.0 for k in range(40)]
    decision = final_test_size_from_val(items, small, large)

    assert decision.icc_val > 0.25
    assert decision.icc_used == pytest.approx(decision.icc_val)


def test_final_test_size_rejects_mismatched_lengths() -> None:
    """Scores must align one-to-one with val items."""
    items = [_item("a", "t1", "s1"), _item("b", "t2", "s2")]
    with pytest.raises(ValueError):
        final_test_size_from_val(items, [100.0], [100.0, 0.0])
