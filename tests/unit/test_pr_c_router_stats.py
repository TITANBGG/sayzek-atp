"""Regression tests for audit PR-C (router features/boundaries, sizing, Pareto, stats)."""

from __future__ import annotations

import math

import pytest

from sayzek.router import RoutingContext, RuleRouter, TierCapabilities
from sayzek.router.routers import extract_rule_features
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.baselines import OfflineEvalResult, pareto_frontier, quality_cost_auc
from sayzek.sim.sizing import final_test_size_from_val
from sayzek.sim.splits import find_sparse_cosine_pairs
from sayzek.stats import mcnemar_test, paired_non_inferiority_power, wilson_ci


def _caps() -> dict[str, TierCapabilities]:
    return {
        name: TierCapabilities(tier=name, name=f"m-{name}", context_window=262144)
        for name in ("small", "medium", "large")
    }


# --- AUD-ENG-01: Turkish diacritics and currency cues -------------------------------------


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Bu iki metni karşılaştır.", 0.0),  # 'kar' inside 'karşılaştır' is not a currency cue
        ("Kar yağışı başladı.", 1.0),  # standalone 'kar' still counts (spec: \bkar\b)
        ("Şirketin kârı 100 TL arttı.", 1.0),  # 'TL' only; 'kârı' is an inflected form
        ("Yüzde 5 faizi ve 20 USD tutarını hesapla.", 3.0),
        ("%18 KDV dahil 50 EUR.", 3.0),
    ],
)
def test_percent_currency_hits_are_word_bounded_and_case_insensitive(
    query: str, expected: float
) -> None:
    feats = extract_rule_features(query, RoutingContext())
    assert feats["percent_currency_hits"] == expected


def test_reasoning_and_negation_cues_match_turkish_letters() -> None:
    feats = extract_rule_features(
        "Çelişkiyi açıkla ve gerekçeyle değerlendir; özetle, ancak kısa değil.",
        RoutingContext(),
    )
    # çelişki, açıkla, gerekçe, değerlendir, özetle
    assert feats["reasoning_cue_count"] == 5.0
    # ancak, değil
    assert feats["negation_contrast_count"] == 2.0


@pytest.mark.parametrize(
    ("step", "code"),
    [("araç", 0.5), ("ARAÇ_ÇAĞRISI", 0.5), ("tool", 0.5), ("özet", 0.1), ("plan", 1.0)],
)
def test_agent_step_hint_accepts_turkish_letters(step: str, code: float) -> None:
    assert extract_rule_features("x", RoutingContext(agent_step=step))["agent_step_code"] == code


# --- AUD-ENG-05: extra registered tiers ----------------------------------------------------


def test_router_ignores_registered_tier_outside_tier_order() -> None:
    tiers = _caps()
    tiers["ultra"] = TierCapabilities(tier="ultra", name="m-ultra", context_window=262144)
    dist = RuleRouter(tiers).score("Merhaba")
    assert set(dist.probabilities) == {"small", "medium", "large"}
    assert "ultra" not in dist.eligible_tiers
    assert sum(dist.probabilities.values()) == pytest.approx(1.0)


# --- AUD-ENG-06: decision boundaries equal the configured thresholds ----------------------


@pytest.mark.parametrize(("small_t", "medium_t"), [(0.35, 0.68), (0.10, 0.80), (0.60, 0.65)])
@pytest.mark.parametrize("difficulty", [0.02, 0.2, 0.349, 0.36, 0.5, 0.62, 0.66, 0.7, 0.81, 0.99])
def test_selected_tier_follows_thresholds(
    monkeypatch: pytest.MonkeyPatch, small_t: float, medium_t: float, difficulty: float
) -> None:
    router = RuleRouter(_caps(), small_threshold=small_t, medium_threshold=medium_t)
    monkeypatch.setattr(router, "_difficulty_score", lambda _f: difficulty)
    dist = router.score("soru")
    if difficulty <= small_t:
        expected = "small"
    elif difficulty <= medium_t:
        expected = "medium"
    else:
        expected = "large"
    assert dist.selected_tier == expected


def test_threshold_value_itself_stays_in_lower_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    router = RuleRouter(_caps(), small_threshold=0.35, medium_threshold=0.68)
    monkeypatch.setattr(router, "_difficulty_score", lambda _f: 0.35)
    assert router.score("soru").selected_tier == "small"
    monkeypatch.setattr(router, "_difficulty_score", lambda _f: 0.68)
    assert router.score("soru").selected_tier == "medium"


@pytest.mark.parametrize(("small_t", "medium_t"), [(0.35, 0.68), (0.60, 0.65), (0.30, 0.34)])
@pytest.mark.parametrize("query", ["Merhaba", "Kaynak 1 ve Kaynak 2 farklılıklarını açıkla " * 8])
def test_tool_step_always_routes_to_medium(small_t: float, medium_t: float, query: str) -> None:
    router = RuleRouter(_caps(), small_threshold=small_t, medium_threshold=medium_t)
    dist = router.score(query, RoutingContext(agent_step="tool"))
    assert dist.selected_tier == "medium"


@pytest.mark.parametrize("medium_t", [0.68, 0.85, 0.95])
def test_plan_step_always_routes_to_large(medium_t: float) -> None:
    router = RuleRouter(_caps(), small_threshold=0.30, medium_threshold=medium_t)
    assert router.score("Merhaba", RoutingContext(agent_step="plan")).selected_tier == "large"


@pytest.mark.parametrize("small_t", [0.05, 0.35])
def test_summarize_step_always_routes_to_small(small_t: float) -> None:
    router = RuleRouter(_caps(), small_threshold=small_t, medium_threshold=0.68)
    query = "Kaynak 1 ve Kaynak 2 farklılıklarını gerekçeyle açıkla " * 8
    assert router.score(query, RoutingContext(agent_step="özet")).selected_tier == "small"


# --- AUD-RES-03: oracle stays out of the Pareto frontier ----------------------------------


def _point(name: str, cost: float, score: float) -> OfflineEvalResult:
    return OfflineEvalResult(
        name=name,
        n_items=1,
        mean_score=score,
        per_package_scores={},
        total_tokens_in=0,
        total_tokens_out=0,
        total_cost_usd=cost,
        cost_per_1m_tokens_usd=0.0,
        tier_counts={},
    )


def test_pareto_and_auc_skip_excluded_reference_points() -> None:
    points = [
        _point("B0_small", 1.0, 50.0),
        _point("B1_large", 10.0, 90.0),
        _point("B6_oracle", 2.0, 95.0),
    ]
    frontier = pareto_frontier(points, exclude=("B6_oracle",))
    assert [p.name for p in frontier] == ["B0_small", "B1_large"]
    assert quality_cost_auc(points, exclude=("B6_oracle",)) == pytest.approx(70.0)
    # Fixed [0, B1] reference range: [0, 1] has 0 area + [1, 10] has 9 * 70 = 630 -> 630 / 10 = 63.0
    assert quality_cost_auc(
        points, exclude=("B6_oracle",), max_cost_reference=10.0
    ) == pytest.approx(63.0)
    # Flat extension past last frontier point to ref=12.0: (630 + 90 * 2) / 12 = 810 / 12 = 67.5
    assert quality_cost_auc(
        points, exclude=("B6_oracle",), max_cost_reference=12.0
    ) == pytest.approx(67.5)


def test_source_marker_cue_removed_from_rule_router() -> None:
    """AUD-RES-09b: synthetic `[Kaynak N]` tags must not boost RuleRouter difficulty."""
    metin_q = "[Metin 1] [Metin 2] Sadece basit bir soru soruyorum."
    kaynak_q = "[Kaynak 1] [Kaynak 2] Sadece basit bir soru soruyorum."
    plain = extract_rule_features(metin_q, RoutingContext())
    tagged = extract_rule_features(
        kaynak_q,
        RoutingContext(estimated_input_tokens=plain["estimated_tokens"]),
    )
    assert "source_marker_count" not in plain
    assert "source_marker_count" not in tagged
    r = RuleRouter(_caps())
    d_plain = r.score(metin_q, RoutingContext(estimated_input_tokens=plain["estimated_tokens"]))
    d_tagged = r.score(kaynak_q, RoutingContext(estimated_input_tokens=plain["estimated_tokens"]))
    assert d_plain.features["difficulty"] == pytest.approx(d_tagged.features["difficulty"])


# --- AUD-RES-04: per-scorer correctness thresholds and planned test size ------------------


def _items(scorer: str, n: int) -> list[RouteItem]:
    # Components of two items each, so the ANOVA ICC is defined.
    return [
        RouteItem(
            item_id=f"{scorer}-{i}",
            package="p",
            prompt=f"soru {i}",
            gold_answer="x",
            scorer_type=scorer,
            template_id=f"{scorer}-t-{i // 2}",
            source_group_id=f"{scorer}-g-{i // 2}",
        )
        for i in range(n)
    ]


def test_sizing_uses_scorer_threshold_per_item() -> None:
    items = _items("em_f1", 2) + _items("numeric", 2)
    # em_f1 (threshold 80): 85 vs 100 agree. numeric (threshold 100): 85 vs 100 disagree.
    dec = final_test_size_from_val(items, [85.0, 85.0, 85.0, 85.0], [100.0] * 4)
    assert dec.discordance_rate == pytest.approx(0.5)


def test_sizing_reporting_mode_uses_planned_test_size() -> None:
    items = _items("numeric", 40)
    small = [100.0] * 40
    large = [100.0 if k % 5 else 0.0 for k in range(40)]
    tight = final_test_size_from_val(items, small, large, planned_test_size=400)
    roomy = final_test_size_from_val(items, small, large, planned_test_size=100_000)
    assert tight.required_test_size > 400
    assert tight.reporting_mode == "diff_plus_ci"
    assert roomy.reporting_mode == "non_inferiority"


def test_power_rejects_misaligned_thresholds() -> None:
    with pytest.raises(ValueError, match="correct_thresholds"):
        paired_non_inferiority_power([100.0, 0.0], [100.0, 100.0], correct_thresholds=[100.0])


# --- AUD-ENG-08: McNemar overflow, sparse cosine pruning, wilson_ci location --------------


def test_mcnemar_exact_matches_closed_form_small_n() -> None:
    res = mcnemar_test([True] * 8 + [False] * 2, [False] * 8 + [True] * 2)
    expected = 2.0 * sum(math.comb(10, k) for k in range(3)) / 2**10
    assert res.exact is True
    assert res.p_value == pytest.approx(expected, rel=1e-12)


def test_mcnemar_exact_large_n_is_finite_and_balanced_is_one() -> None:
    skewed = mcnemar_test(
        [True] * 600 + [False] * 500, [False] * 600 + [True] * 500, exact_threshold=5000
    )
    assert 0.0 < skewed.p_value < 0.01
    balanced = mcnemar_test(
        [True] * 550 + [False] * 550, [False] * 550 + [True] * 550, exact_threshold=5000
    )
    assert balanced.p_value == pytest.approx(1.0)


def test_sparse_cosine_tiny_threshold_does_not_prune_matching_pair() -> None:
    pairs = find_sparse_cosine_pairs(
        [{"a": 5e-7}, {"a": 5e-7}], group_keys=["g1", "g2"], threshold=2e-13
    )
    assert len(pairs) == 1


def test_wilson_ci_is_exported_from_stats() -> None:
    assert wilson_ci(6, 8) == (40.9, 92.9)
