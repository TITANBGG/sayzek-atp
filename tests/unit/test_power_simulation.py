"""Tests for the interval and power simulation of the test design."""

import numpy as np
import pytest
from scripts.power_simulation import (
    Sample,
    Stratum,
    bootstrap_draws,
    build_strata,
    components_for_target,
    formula_sizes,
    macro_difference,
    planned_test,
    pooled_intervals,
    simulate,
    stability_summary,
    stratified_interval,
    t_interval,
    t_power,
    targeted_growth,
    variance_share,
)

from sayzek.sim import RouteItem
from sayzek.sim.sizing import final_test_size_from_val
from sayzek.stats.tests import paired_bootstrap_ci


def _stratum(weight: float, values: list[list[float]]) -> Stratum:
    """One package; every component holds its item differences, equal in all three repeats."""
    sums = np.array([[sum(v)] * 3 for v in values], dtype=float)
    return Stratum(weight=weight, sums=sums, sizes=np.array([len(v) for v in values], dtype=float))


def test_macro_difference_weights_package_means_not_questions() -> None:
    strata = {"a": _stratum(0.75, [[10.0], [20.0, 30.0]]), "b": _stratum(0.25, [[-8.0]])}
    assert macro_difference(strata) == pytest.approx(0.75 * 20.0 + 0.25 * -8.0)


def test_pooled_interval_is_the_registered_cluster_bootstrap() -> None:
    rng = np.random.default_rng(1)
    groups = {"a": 12, "b": 9}
    weights = {"a": 0.6, "b": 0.4}
    values = {p: [list(rng.normal(5, 20, 3)) for _ in range(k)] for p, k in groups.items()}
    items = [
        (p, f"{p}{c}", d) for p, comps in values.items() for c, v in enumerate(comps) for d in v
    ]
    n = {p: 3 * k for p, k in groups.items()}
    scaled = [len(items) * weights[p] / n[p] * d for p, _, d in items]
    registered = paired_bootstrap_ci(
        scaled, [0.0] * len(items), cluster_ids=[c for _, c, _ in items]
    )
    sample = [
        Sample(weights[p], np.array([[sum(v) for v in values[p]]]), np.full((1, k), 3.0))
        for p, k in groups.items()
    ]
    draws = bootstrap_draws(21, 10_000, np.random.default_rng(2))

    (low, high), _ = pooled_intervals(sample, draws, margin=3.0)

    assert low[0] == pytest.approx(registered.ci_low, abs=0.6)
    assert high[0] == pytest.approx(registered.ci_high, abs=0.6)


def test_shifted_pooled_interval_is_the_interval_of_a_shifted_sample() -> None:
    rng = np.random.default_rng(4)
    sums, sizes = rng.normal(0, 40, (5, 12)), rng.integers(1, 6, (5, 12)).astype(float)
    sample = [Sample(0.7, sums[:, :7], sizes[:, :7]), Sample(0.3, sums[:, 7:], sizes[:, 7:])]
    moved = [Sample(s.weight, s.sums + 3.0 * s.sizes, s.sizes) for s in sample]
    draws = bootstrap_draws(12, 500, rng)

    _, at_margin = pooled_intervals(sample, draws, margin=3.0)

    assert np.allclose(at_margin, pooled_intervals(moved, draws, margin=0.0)[0])


def test_only_the_pooled_interval_moves_with_the_package_mix() -> None:
    sizes = np.full((1, 10), 4.0)
    constant = [Sample(0.5, 10.0 * sizes, sizes), Sample(0.5, -10.0 * sizes, sizes)]
    rng = np.random.default_rng(3)
    (low, high), _ = pooled_intervals(constant, bootstrap_draws(20, 2_000, rng), margin=3.0)
    assert low[0] < -3 and high[0] > 3
    own = [bootstrap_draws(10, 2_000, rng), bootstrap_draws(10, 2_000, rng)]
    assert np.allclose(stratified_interval(constant, own), 0.0)
    assert np.allclose(t_interval(constant), 0.0)


def test_t_interval_matches_the_textbook_interval_for_single_question_components() -> None:
    sample = [Sample(1.0, np.array([[1.0, 2.0, 3.0, 4.0], [5.0] * 4]), np.ones((2, 4)))]
    low, high = t_interval(sample)
    # mean 2.5, sd 1.2910, se 0.6455, t(0.975, 3) = 3.1824; the series is 0.004 off at 3 df
    assert (low[0], high[0]) == pytest.approx((0.4457, 4.5543), abs=3e-3)
    assert (low[1], high[1]) == (5.0, 5.0)  # no spread, no uncertainty


def test_simulation_recentres_the_population_and_counts_wrong_passes() -> None:
    rng = np.random.default_rng(5)
    strata = {"a": _stratum(1.0, [list(rng.normal(9, 4, 4)) for _ in range(40)])}
    result = simulate(strata, {"a": 60}, repeats=3, n_sims=300, n_resamples=400, margin=3.0, seed=6)
    for method in ("M0", "M1", "M2"):
        row = result[method]
        assert row["coverage"] > 0.88
        assert row["power_at_zero"] == 1.0  # a very precise design always shows non-inferiority
        assert row["false_pass_at_margin"] < 0.08
    assert result == simulate(
        strata, {"a": 60}, repeats=3, n_sims=300, n_resamples=400, margin=3.0, seed=6
    )


def test_one_answer_per_question_is_noisier_than_the_mean_of_three() -> None:
    rng = np.random.default_rng(7)
    sums = rng.normal(0, 30, (50, 3))  # repeats of a component disagree
    strata = {"a": Stratum(1.0, sums, np.full(50, 4.0))}
    one = simulate(strata, {"a": 50}, repeats=1, n_sims=200, n_resamples=200, margin=3.0, seed=8)
    three = simulate(strata, {"a": 50}, repeats=3, n_sims=200, n_resamples=200, margin=3.0, seed=8)
    assert one["M2"]["half_width"] > 1.4 * three["M2"]["half_width"]


def test_new_components_go_to_the_package_that_drives_the_variance() -> None:
    noisy = _stratum(0.5, [[100.0], [-100.0], [100.0], [-100.0]])
    quiet = _stratum(0.5, [[1.0], [-1.0], [1.0], [-1.0]])
    strata = {"noisy": noisy, "quiet": quiet}
    share = variance_share(strata, {"noisy": 10, "quiet": 10}, repeats=3)
    assert share["noisy"] > 0.99
    needed = components_for_target(strata, {"noisy": 10, "quiet": 10}, target_se=5.0, repeats=3)
    assert needed["quiet"] == 10
    assert needed["noisy"] > 100


def test_targeted_growth_adds_only_what_the_target_power_needs() -> None:
    rng = np.random.default_rng(11)
    strata = {
        "noisy": _stratum(0.5, [list(rng.normal(0, 60, 4)) for _ in range(60)]),
        "quiet": _stratum(0.5, [list(rng.normal(0, 5, 4)) for _ in range(60)]),
    }

    grown = targeted_growth(strata, {"noisy": 40, "quiet": 40}, power=0.9, repeats=3, n_sims=4_000)

    assert grown["components"]["quiet"] == 40
    assert grown["components"]["noisy"] > 40
    assert grown["new_questions"] == 4 * (grown["components"]["noisy"] - 40)
    assert grown["power"] == pytest.approx(0.9, abs=0.04)


def _item(item_id: str, package: str, group: str) -> RouteItem:
    return RouteItem(
        item_id=item_id,
        package=package,
        prompt=f"Soru {item_id}",
        gold_answer="1",
        scorer_type="numeric",
        template_id=f"tpl-{group}",
        source_group_id=f"src-{group}",
    )


def test_strata_hold_large_minus_policy_summed_per_component_and_repeat() -> None:
    items = [_item("a", "numeric", "g1"), _item("b", "numeric", "g1"), _item("c", "agent", "g2")]
    scores = {
        "a": {"small": [0.0, 0.0, 100.0], "medium": [0.0] * 3, "large": [100.0] * 3},
        "b": {"small": [0.0] * 3, "medium": [0.0] * 3, "large": [100.0, 0.0, 100.0]},
        "c": {"small": [100.0] * 3, "medium": [0.0] * 3, "large": [0.0] * 3},
    }

    strata = build_strata(items, scores, {"a": "small", "b": "large", "c": "small"})

    assert strata["numeric"].sums.tolist() == [[100.0, 100.0, 0.0]]
    assert strata["numeric"].sizes.tolist() == [2.0]
    assert strata["agent"].sums.tolist() == [[-100.0] * 3]
    assert strata["numeric"].weight == pytest.approx(200 / 300)  # PREREG weights 200 and 100


def test_formula_sizes_are_the_registered_formula_at_both_alphas() -> None:
    items = [_item(f"q{k}", "numeric", f"g{k // 4}") for k in range(80)]
    scores = {
        it.item_id: {"small": [0.0 if k % 5 == 0 else 100.0] * 3, "large": [100.0] * 3}
        for k, it in enumerate(items)
    }
    small = [scores[it.item_id]["small"][0] for it in items]
    registered = final_test_size_from_val(items, small, [100.0] * 80).required_test_size

    sizes = formula_sizes(items, scores, {it.item_id: "small" for it in items})

    assert sizes["alpha_0.05"] == registered
    assert sizes["alpha_0.025"] / registered == pytest.approx(1.27, abs=0.01)
    same = formula_sizes(items, scores, {it.item_id: "large" for it in items})
    assert same == {"alpha_0.05": 400, "alpha_0.025": 400}  # the registered floor


def test_strata_reject_a_component_that_spans_two_packages() -> None:
    items = [_item("a", "numeric", "g1"), _item("b", "agent", "g1")]
    scores = {i: {"small": [0.0] * 3, "large": [0.0] * 3} for i in ("a", "b")}
    with pytest.raises(ValueError, match="two packages"):
        build_strata(items, scores, {"a": "small", "b": "small"})


def test_planned_test_holds_the_packages_that_have_scores() -> None:
    scored = dict.fromkeys(("numeric", "agent", "extraction", "classification"), _stratum(1, [[0]]))
    today = {"extraction": 81, "numeric": 33, "classification": 49, "agent": 33}
    assert list(planned_test(scored).items()) == list(today.items())
    judged = scored | {"comparison": _stratum(1, [[0]])}
    assert planned_test(judged) == today | {"comparison": 65}


def test_t_power_is_the_power_of_the_simulated_t_interval() -> None:
    rng = np.random.default_rng(9)
    strata = {"a": _stratum(1.0, [list(rng.normal(0, 30, 4)) for _ in range(60)])}
    full = simulate(strata, {"a": 80}, repeats=3, n_sims=4_000, n_resamples=2, margin=3.0, seed=1)
    power = t_power(strata, {"a": 80}, repeats=3, n_sims=4_000, true_differences=(0.0, 3.0))
    assert power["0.0"] == pytest.approx(full["M2"]["power_at_zero"], abs=0.03)
    assert power["3.0"] == pytest.approx(full["M2"]["false_pass_at_margin"], abs=0.02)


def test_stability_summary_compares_the_decisions_of_all_fold_seeds() -> None:
    items = [_item("a", "numeric", "g1"), _item("b", "numeric", "g2")]
    scores = {
        "a": {"small": [0.0] * 3, "medium": [0.0] * 3, "large": [100.0] * 3},
        "b": {"small": [100.0] * 3, "medium": [0.0] * 3, "large": [100.0] * 3},
    }
    small_is_enough = {"a": False, "b": True}
    runs = {
        1: {"a": ("large", 0.2), "b": ("small", 0.9)},
        2: {"a": ("small", 0.6), "b": ("small", 0.8)},
    }

    summary = stability_summary(items, scores, small_is_enough, runs)

    assert summary["same_decision_in_all_seeds"] == 0.5
    assert summary["macro"] == {
        "mean": 75.0,
        "sd": pytest.approx(35.36, abs=0.01),
        "min": 50.0,
        "max": 100.0,
    }
    assert summary["b1_minus_router"]["mean"] == 25.0
    assert summary["auroc"]["mean"] == 1.0
    assert summary["large_share"] == {
        "mean": 0.25,
        "sd": pytest.approx(0.3536, abs=1e-4),
        "min": 0.0,
        "max": 0.5,
    }
