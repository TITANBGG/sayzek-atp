"""Faz 1.6 cost model v1 on synthetic data: traffic mix, price-ratio curve, GPU-second views.

All numbers are synthetic; no EVREN price or GPU measurement is used here (ADR-005).
"""

import math

import pytest

from sayzek.sim.b0_b1 import TierPricing
from sayzek.sim.cost import (
    PREREG_TRAFFIC_WEIGHTS,
    CallCost,
    ItemCost,
    TokenPrice,
    item_cost_from_records,
    mix_summary,
    price_ratio_curve,
    prices_from_tiers,
    restrict_weights,
)
from sayzek.store.parquet_store import OutputRecord

PRICES = {
    "small": TokenPrice(in_per_1m=1.0, out_per_1m=2.0),
    "large": TokenPrice(in_per_1m=10.0, out_per_1m=20.0),
}


def _item(
    item_id: str,
    package: str,
    score: float,
    *calls: tuple[str, int, int],
    iso: float | None = None,
    amo: float | None = None,
) -> ItemCost:
    return ItemCost(
        item_id=item_id,
        package=package,
        score=score,
        calls=tuple(
            CallCost(
                component=c,
                tokens_in=i,
                tokens_out=o,
                gpu_seconds_isolated=iso,
                gpu_seconds_amortized=amo,
            )
            for c, i, o in calls
        ),
    )


def test_prereg_weights_match_section_3() -> None:
    expected = {
        "extraction": 250 / 900,
        "comparison": 200 / 900,
        "numeric": 200 / 900,
        "classification": 150 / 900,
        "agent": 100 / 900,
    }
    assert dict(PREREG_TRAFFIC_WEIGHTS) == pytest.approx(expected)
    assert math.isclose(sum(PREREG_TRAFFIC_WEIGHTS.values()), 1.0)


def test_mix_weights_packages_not_items() -> None:
    """Package A has 3 items, B has 1; a 50/50 mix must not follow the 3:1 item count."""
    items = [
        _item("a1", "A", 1.0, ("small", 1_000_000, 0)),
        _item("a2", "A", 1.0, ("small", 1_000_000, 0)),
        _item("a3", "A", 1.0, ("small", 1_000_000, 0)),
        _item("b1", "B", 0.0, ("large", 1_000_000, 0)),
    ]
    summary = mix_summary(items, {"A": 0.5, "B": 0.5}, PRICES)
    assert summary.mean_score == pytest.approx(0.5)
    assert summary.cost_per_item_usd == pytest.approx(0.5 * 1.0 + 0.5 * 10.0)
    assert summary.cost_per_1m_tokens_usd == pytest.approx(5.5)
    assert summary.per_package["A"].n_items == 3
    assert summary.per_package["B"].cost_per_item_usd == pytest.approx(10.0)
    assert summary.cost_complete is True
    assert summary.unpriced_components == []


def test_cost_counts_every_call_of_a_cascade_item() -> None:
    items = [_item("x", "A", 1.0, ("small", 1_000_000, 1_000_000), ("large", 0, 1_000_000))]
    summary = mix_summary(items, {"A": 1.0}, PRICES)
    assert summary.cost_per_item_usd == pytest.approx(1.0 + 2.0 + 20.0)
    assert summary.tokens_per_item == pytest.approx(3_000_000)


def test_mix_rejects_weights_that_do_not_sum_to_one() -> None:
    items = [_item("a", "A", 1.0, ("small", 1, 1))]
    with pytest.raises(ValueError, match="sum"):
        mix_summary(items, {"A": 0.9}, PRICES)


def test_mix_rejects_weighted_package_without_items() -> None:
    items = [_item("a", "A", 1.0, ("small", 1, 1))]
    with pytest.raises(ValueError, match="B"):
        mix_summary(items, {"A": 0.5, "B": 0.5}, PRICES)


def test_mix_rejects_items_outside_the_weights() -> None:
    items = [_item("a", "A", 1.0, ("small", 1, 1)), _item("c", "C", 1.0, ("small", 1, 1))]
    with pytest.raises(ValueError, match="C"):
        mix_summary(items, {"A": 1.0}, PRICES)


def test_unknown_component_raises() -> None:
    items = [_item("a", "A", 1.0, ("medium", 1, 1))]
    with pytest.raises(KeyError, match="medium"):
        mix_summary(items, {"A": 1.0}, PRICES)


def test_unpriced_component_is_flagged_not_silently_zero() -> None:
    """Embedding price is TODO(ölçülecek): the total must say it is incomplete."""
    items = [_item("a", "A", 1.0, ("small", 1_000_000, 0), ("embedding", 50, 0))]
    summary = mix_summary(items, {"A": 1.0}, {**PRICES, "embedding": None})
    assert summary.cost_per_item_usd == pytest.approx(1.0)
    assert summary.cost_complete is False
    assert summary.unpriced_components == ["embedding"]


def test_restrict_weights_renormalizes_to_available_packages() -> None:
    weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, ["extraction", "numeric", "classification"])
    assert set(weights) == {"extraction", "numeric", "classification"}
    assert math.isclose(sum(weights.values()), 1.0)
    assert weights["extraction"] == pytest.approx(250 / 600)
    with pytest.raises(ValueError, match="unknown"):
        restrict_weights(PREREG_TRAFFIC_WEIGHTS, ["extraction", "domain"])


def test_gpu_views_are_separate_and_never_mixed_with_dollars() -> None:
    items = [
        _item("a", "A", 1.0, ("small", 1, 1), iso=2.0, amo=0.5),
        _item("b", "B", 1.0, ("large", 1, 1), iso=4.0, amo=1.0),
    ]
    summary = mix_summary(items, {"A": 0.25, "B": 0.75}, PRICES)
    assert summary.gpu_seconds_isolated_per_item == pytest.approx(0.25 * 2.0 + 0.75 * 4.0)
    assert summary.gpu_seconds_amortized_per_item == pytest.approx(0.25 * 0.5 + 0.75 * 1.0)
    assert summary.cost_per_item_usd == pytest.approx(0.25 * 3e-6 + 0.75 * 30e-6)


def test_gpu_view_is_none_when_any_call_is_unmeasured() -> None:
    """A partial sum would understate GPU time; report the view as missing instead."""
    items = [
        _item("a", "A", 1.0, ("small", 1, 1), iso=2.0, amo=0.5),
        _item("b", "A", 1.0, ("small", 1, 1), iso=None, amo=0.5),
    ]
    summary = mix_summary(items, {"A": 1.0}, PRICES)
    assert summary.gpu_seconds_isolated_per_item is None
    assert summary.gpu_seconds_amortized_per_item == pytest.approx(0.5)


def test_price_ratio_curve_moves_the_break_even() -> None:
    """Policy routes half to small; at ratio 1 it saves nothing, at ratio 10 it saves 45%."""
    tokens = ("small", 1_000_000, 0)
    policy = [
        _item("a", "A", 1.0, tokens),
        _item("b", "A", 1.0, ("large", 1_000_000, 0)),
    ]
    baseline = [
        _item("a", "A", 1.0, ("large", 1_000_000, 0)),
        _item("b", "A", 1.0, ("large", 1_000_000, 0)),
    ]
    curve = price_ratio_curve(
        policy,
        baseline,
        {"A": 1.0},
        PRICES,
        ratios=[1.0, 10.0],
        scaled_tier="large",
        reference_tier="small",
    )
    assert [p.ratio for p in curve] == [1.0, 10.0]
    assert curve[0].cost_reduction_pct == pytest.approx(0.0)
    assert curve[1].cost_reduction_pct == pytest.approx(45.0)
    assert curve[1].policy_cost_per_item_usd == pytest.approx(5.5)
    assert curve[1].baseline_cost_per_item_usd == pytest.approx(10.0)


def test_price_ratio_curve_rejects_free_reference_tier() -> None:
    with pytest.raises(ValueError, match="reference"):
        price_ratio_curve(
            [],
            [],
            {"A": 1.0},
            {"small": TokenPrice(0.0, 0.0), "large": TokenPrice(1.0, 1.0)},
            ratios=[2.0],
        )


def test_price_ratio_curve_rejects_non_positive_ratio() -> None:
    items = [_item("a", "A", 1.0, ("small", 1, 1))]
    with pytest.raises(ValueError, match="ratio"):
        price_ratio_curve(items, items, {"A": 1.0}, PRICES, ratios=[0.0])


def test_prices_from_tiers_and_records_adapter() -> None:
    tiers = {
        "small": TierPricing(
            tier="small", name="s", revision="s@1", price_per_1m_in_usd=1, price_per_1m_out_usd=2
        )
    }
    assert prices_from_tiers(tiers) == {"small": TokenPrice(1.0, 2.0)}
    record = OutputRecord(
        content_hash="0" * 64,
        item_id="i1",
        tier="small",
        model_name="s",
        model_revision="s@1",
        sampling_params_json="{}",
        repeat_idx=0,
        response_text="yanıt",
        tokens_in=7,
        tokens_out=3,
        latency_ms=1.0,
        gpu_seconds_amortized=0.2,
    )
    item = item_cost_from_records("i1", "A", 0.5, [record])
    assert item.calls == (
        CallCost(
            component="small",
            tokens_in=7,
            tokens_out=3,
            gpu_seconds_isolated=None,
            gpu_seconds_amortized=0.2,
        ),
    )


def test_mix_rejects_negative_weights() -> None:
    items = [_item("a", "A", 1.0, ("small", 1, 1)), _item("b", "B", 1.0, ("small", 1, 1))]
    with pytest.raises(ValueError, match="non-negative"):
        mix_summary(items, {"A": 1.5, "B": -0.5}, PRICES)


def test_restrict_weights_rejects_all_zero_selection() -> None:
    with pytest.raises(ValueError, match="zero"):
        restrict_weights({"A": 1.0, "B": 0.0}, ["B"])


def test_zero_weight_package_is_ignored_even_without_gpu_data() -> None:
    items = [
        _item("a", "A", 1.0, ("small", 0, 0), iso=1.0, amo=1.0),
        _item("b", "B", 0.0, ("small", 0, 0)),
    ]
    summary = mix_summary(items, {"A": 1.0, "B": 0.0}, PRICES)
    assert summary.mean_score == pytest.approx(1.0)
    assert summary.gpu_seconds_isolated_per_item == pytest.approx(1.0)
    assert summary.cost_per_1m_tokens_usd == 0.0


def test_price_ratio_curve_reports_none_when_baseline_is_free() -> None:
    items = [_item("a", "A", 1.0, ("small", 0, 0))]
    curve = price_ratio_curve(items, items, {"A": 1.0}, PRICES, ratios=[2.0])
    assert curve[0].cost_reduction_pct is None
