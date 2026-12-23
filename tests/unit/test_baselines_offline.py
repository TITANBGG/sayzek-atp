"""Unit tests for Faz 1.4 offline B0–B4 & B6 baselines, AUROC, and Pareto AUC."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from sayzek.router import (
    EmbeddingLogisticRouter,
    KnnEmbeddingRouter,
    RoutingContext,
    RuleRouter,
    TierCapabilities,
)
from sayzek.sim import (
    OfflineEvalResult,
    RouteItem,
    TierPricing,
    binary_auroc,
    compute_oracle_table,
    evaluate_cascade_b4,
    evaluate_routed_policy,
    pareto_frontier,
    quality_cost_auc,
    run_offline_baselines,
)
from sayzek.sim.cost import (
    PREREG_TRAFFIC_WEIGHTS,
    mix_summary,
    prices_from_tiers,
    restrict_weights,
)
from sayzek.store import ImmutableParquetStore, OutputRecord, compute_output_key


def _make_pricing() -> tuple[dict[str, TierCapabilities], dict[str, TierPricing]]:
    caps = {
        "small": TierCapabilities(
            tier="small",
            name="small-m",
            context_window=8192,
            price_per_1m_in_usd=0.30,
            price_per_1m_out_usd=1.00,
        ),
        "medium": TierCapabilities(
            tier="medium",
            name="medium-m",
            context_window=8192,
            price_per_1m_in_usd=0.60,
            price_per_1m_out_usd=2.00,
        ),
        "large": TierCapabilities(
            tier="large",
            name="large-m",
            context_window=8192,
            price_per_1m_in_usd=5.00,
            price_per_1m_out_usd=16.00,
        ),
    }
    pricing = {
        "small": TierPricing(
            tier="small",
            name="small-m",
            revision="small@v1",
            price_per_1m_in_usd=0.30,
            price_per_1m_out_usd=1.00,
        ),
        "medium": TierPricing(
            tier="medium",
            name="medium-m",
            revision="medium@v1",
            price_per_1m_in_usd=0.60,
            price_per_1m_out_usd=2.00,
        ),
        "large": TierPricing(
            tier="large",
            name="large-m",
            revision="large@v1",
            price_per_1m_in_usd=5.00,
            price_per_1m_out_usd=16.00,
        ),
    }
    return caps, pricing


def test_binary_auroc_and_pareto_metrics() -> None:
    """Verifies Mann-Whitney U AUROC (including ties) and normalized Pareto AUC."""
    assert binary_auroc([True, True, False, False], [0.9, 0.8, 0.2, 0.1]) == pytest.approx(1.0)
    assert binary_auroc([True, False], [0.1, 0.9]) == pytest.approx(0.0)
    assert binary_auroc([True, False], [0.5, 0.5]) == pytest.approx(0.5)
    assert binary_auroc([True, True], [0.4, 0.8]) is None
    assert binary_auroc([], []) is None
    with pytest.raises(ValueError, match="Length mismatch"):
        binary_auroc([True], [0.1, 0.2])

    p1 = OfflineEvalResult(
        name="p1",
        n_items=10,
        mean_score=60.0,
        per_package_scores={},
        total_tokens_in=1000,
        total_tokens_out=500,
        total_cost_usd=1.0,
        cost_per_1m_tokens_usd=100.0,
        tier_counts={"small": 10},
    )
    dominated = p1.model_copy(update={"name": "dom", "total_cost_usd": 2.0, "mean_score": 55.0})
    p2 = p1.model_copy(update={"name": "p2", "total_cost_usd": 3.0, "mean_score": 80.0})
    p3 = p1.model_copy(update={"name": "p3", "total_cost_usd": 5.0, "mean_score": 90.0})

    frontier = pareto_frontier([p3, dominated, p2, p1])
    assert [pt.name for pt in frontier] == ["p1", "p2", "p3"]
    # Trapezoid over [1, 3] (avg 70, w=2 -> 140) + [3, 5] (avg 85, w=2 -> 170) = 310 / 4 = 77.5
    assert quality_cost_auc([p3, dominated, p2, p1]) == pytest.approx(77.5)
    assert quality_cost_auc([p1]) == 0.0
    # Fixed [0, ref] clipping at ref=4.0:
    # [0,1]->0, [1,3]->140, [3,4] interpolates p2(3,80)->p3(5,90) to (4,85):
    # avg=82.5, w=1 -> 222.5/4=55.625
    assert quality_cost_auc([p3, dominated, p2, p1], max_cost_reference=4.0) == pytest.approx(
        55.625
    )
    assert quality_cost_auc([p1], max_cost_reference=0.0) == 0.0


def test_offline_baselines_b0_b4_b6_over_immutable_store(tmp_path: Path) -> None:
    """Runs B0, B1, B2, B3b, B3c, B4 cascade, and B6 oracle against Parquet store.

    B3a is reserved for the pretrained RouteLLM router, so our own routers are B3c.
    """
    caps, pricing = _make_pricing()
    store = ImmutableParquetStore(tmp_path / "parquet_store")
    sampling: dict[str, Any] = {"temperature": 0.7}

    # Build 6 items covering:
    # 0,1: easy (solved by small) -> extraction, numeric
    # 2: medium (small 1/3, medium 3/3, large 3/3) -> numeric
    # 3: non-monotonic (small 2/3, medium 0/3, large 3/3 -> oracle=small, non_monotonic=True)
    # 4: hard comparison (score_overrides: small=40, medium=60, large=95 -> oracle=large)
    # 5: unsolvable classification (all wrong 0/3 -> oracle=unsolvable)
    items = [
        RouteItem(
            item_id="i0",
            package="extraction",
            prompt="Basit soru 0",
            gold_answer="Ankara",
            scorer_type="em_f1",
            template_id="t0",
            source_group_id="g0",
        ),
        RouteItem(
            item_id="i1",
            package="numeric",
            prompt="Basit hesap 10 ile 2 çarpımı",
            gold_answer="20",
            scorer_type="numeric",
            template_id="t1",
            source_group_id="g1",
        ),
        RouteItem(
            item_id="i2",
            package="numeric",
            prompt="[Kaynak 1] Orta soru 25 TL %10 kdv maliyeti nedir?",
            gold_answer="50",
            scorer_type="numeric",
            template_id="t2",
            source_group_id="g2",
        ),
        RouteItem(
            item_id="i3",
            package="classification",
            prompt="Monoton olmayan kısa soru",
            gold_answer="evet",
            scorer_type="label",
            template_id="t3",
            source_group_id="g3",
        ),
        RouteItem(
            item_id="i4",
            package="extraction",
            prompt=(
                "[Kaynak 1] Farklı veriler %20 maliyet.\n"
                "[Kaynak 2] Karşılaştır ve gerekçeyle analiz et."
            ),
            gold_answer="Farklılıklar",
            scorer_type="em_f1",
            template_id="t4",
            source_group_id="g4",
        ),
        RouteItem(
            item_id="i5",
            package="classification",
            prompt="Çözülemeyen soru",
            gold_answer="alfa",
            scorer_type="label",
            template_id="t5",
            source_group_id="g5",
        ),
    ]

    # Define repeat correctness patterns per (item_id, tier, repeat)
    responses: dict[tuple[str, str, int], str] = {}
    score_overrides: dict[tuple[str, str, int], float] = {}
    for it in items:
        for t in ("small", "medium", "large"):
            for r in (0, 1, 2):
                responses[(it.item_id, t, r)] = "yanlış"

    for t in ("small", "medium", "large"):
        for r in (0, 1, 2):
            responses[("i0", t, r)] = "Ankara"
            responses[("i1", t, r)] = "20"

    # i2: small passes only repeat 1 (repeat 0 fails -> B0 gets 0, oracle small=False).
    responses[("i2", "small", 1)] = "50"
    for r in (0, 1, 2):
        responses[("i2", "medium", r)] = "50"
        responses[("i2", "large", r)] = "50"

    # i3: non-monotonic (small passes repeats 0 & 1, medium fails all, large passes all).
    responses[("i3", "small", 0)] = "evet"
    responses[("i3", "small", 1)] = "evet"
    for r in (0, 1, 2):
        responses[("i3", "large", r)] = "evet"

    # i4 comparison overrides
    for r in (0, 1, 2):
        score_overrides[("i4", "small", r)] = 40.0
        score_overrides[("i4", "medium", r)] = 60.0
        score_overrides[("i4", "large", r)] = 95.0

    # Write all records to immutable store with tier-dependent GPU seconds & tokens.
    gpu_by_tier = {"small": (0.05, 0.03), "medium": (0.12, 0.08), "large": (0.80, 0.50)}
    tokens_by_tier = {"small": (100, 30), "medium": (150, 60), "large": (300, 200)}
    for it in items:
        for t in ("small", "medium", "large"):
            iso, amo = gpu_by_tier[t]
            tin, tout = tokens_by_tier[t]
            for r in (0, 1, 2):
                key = compute_output_key(
                    prompt=it.prompt,
                    model_revision=pricing[t].revision,
                    sampling_params=sampling,
                    repeat_idx=r,
                )
                store.put(
                    OutputRecord(
                        content_hash=key,
                        item_id=it.item_id,
                        tier=t,
                        model_name=pricing[t].name,
                        model_revision=pricing[t].revision,
                        sampling_params_json='{"temperature":0.7}',
                        repeat_idx=r,
                        response_text=responses[(it.item_id, t, r)],
                        tokens_in=tin,
                        tokens_out=tout,
                        latency_ms=10.0,
                        gpu_seconds_isolated=iso,
                        gpu_seconds_amortized=amo,
                    )
                )

    oracle = compute_oracle_table(
        items,
        store,
        pricing,
        sampling_params=sampling,
        score_overrides=score_overrides,
    )
    assert oracle["i0"].label == "small"
    assert oracle["i2"].label == "medium"
    assert oracle["i3"].label == "small" and oracle["i3"].non_monotonic is True
    assert oracle["i4"].label == "large"
    assert oracle["i5"].label == "unsolvable"

    # Train EmbeddingLogisticRouter & KnnEmbeddingRouter cleanly separating easy/medium/hard.
    emb_by_id = {
        "i0": [1.0, 0.0, 0.0],
        "i1": [0.95, 0.05, 0.0],
        "i2": [0.0, 1.0, 0.0],
        "i3": [0.90, 0.0, 0.1],
        "i4": [0.0, 0.0, 1.0],
        "i5": [0.0, 0.0, 0.9],
    }
    train_x = [emb_by_id[it.item_id] for it in items]
    train_y = ["small", "small", "medium", "small", "large", "large"]
    lr_router = EmbeddingLogisticRouter(caps).fit(train_x, train_y, l2=0.1, lr=0.5, epochs=150)
    knn_router = KnnEmbeddingRouter(caps, k=1).fit(train_x, train_y)
    rule_router = RuleRouter(caps)

    id_by_prompt = {it.prompt: it.item_id for it in items}

    def _ctx(it: RouteItem) -> RoutingContext:
        return RoutingContext(embedding=emb_by_id[id_by_prompt[it.prompt]])

    # Confidence function escalates i2 & i4 from small; medium accepts i2, escalates i4.
    def _conf(it: RouteItem, tier: str, _rec: OutputRecord) -> float:
        if tier == "small":
            return 0.40 if it.item_id in {"i2", "i4"} else 0.90
        if tier == "medium":
            return 0.40 if it.item_id == "i4" else 0.90
        return 0.95

    report = run_offline_baselines(
        items=items,
        store=store,
        tiers=pricing,
        sampling_params=sampling,
        routers=[rule_router, lr_router, knn_router],
        context_fn=_ctx,
        cascade_confidence_fn=_conf,
        cascade_thresholds=(0.70,),
        score_overrides=score_overrides,
        seed=42,
    )

    by_name = {r.name: r for r in report.results}
    assert set(by_name) == {
        "B0_small",
        "B1_large",
        "B2_random",
        "B3c_rule",
        "B3c_embedding_lr",
        "B3b_knn_embedding",
        "B4_cascade@0.70",
        "B6_oracle",
    }
    assert report.non_monotonic_count == 1
    assert report.unsolvable_count == 1
    assert report.oracle_counts == {"large": 1, "medium": 1, "small": 3, "unsolvable": 1}

    # B6 oracle beats B0 and stays strictly cheaper than B1.
    b0 = by_name["B0_small"]
    b1 = by_name["B1_large"]
    b6 = by_name["B6_oracle"]
    assert b6.mean_score >= b0.mean_score
    assert b6.mean_score == pytest.approx(b1.mean_score)
    assert b6.total_cost_usd < b1.total_cost_usd
    assert b6.cost_reduction_pct_vs_b1 is not None and b6.cost_reduction_pct_vs_b1 > 40.0

    # Embedded LR + kNN separate small-sufficient items cleanly (AUROC == 1.0 on toy pool).
    assert by_name["B3c_embedding_lr"].auroc_small_sufficient == pytest.approx(1.0)
    assert by_name["B3b_knn_embedding"].auroc_small_sufficient == pytest.approx(1.0)

    # B4 cascade pays cumulative multi-hop tokens and GPU seconds across tried tiers:
    # 6 items start at small + i2,i4 try medium + i4 tries large -> tokens > B0 + single-tier sum!
    b4 = by_name["B4_cascade@0.70"]
    assert b4.escalation_rate == pytest.approx(2.0 / 6.0)
    assert b4.total_tokens_in == (6 * 100 + 2 * 150 + 1 * 300)
    assert b4.gpu_seconds_isolated == pytest.approx(6 * 0.05 + 2 * 0.12 + 1 * 0.80)
    assert b4.mean_score == pytest.approx(b1.mean_score)
    assert b4.macro_mean_score is not None
    assert report.pareto_frontier and report.pareto_auc > 0.0
    # B6 is a separate reference line, never a frontier point (AUD-RES-03).
    assert report.oracle_reference is not None
    assert report.oracle_reference.name == "B6_oracle"
    assert "B6_oracle" not in {p.name for p in report.pareto_frontier}

    # Faz 1.6: every policy exposes per-item call lists for the cost model, and they reconcile
    # exactly with the aggregate totals (a cascade item lists every tier it tried).
    prices = prices_from_tiers(pricing)
    for res in report.results:
        costs = res.item_costs
        assert [c.item_id for c in costs] == [it.item_id for it in items], res.name
        assert [c.package for c in costs] == [it.package for it in items]
        calls = [call for c in costs for call in c.calls]
        assert sum(call.tokens_in for call in calls) == res.total_tokens_in
        assert sum(call.tokens_out for call in calls) == res.total_tokens_out
        usd = sum(
            (
                call.tokens_in * prices[call.component].in_per_1m
                + call.tokens_out * prices[call.component].out_per_1m
            )
            / 1_000_000.0
            for call in calls
        )
        assert usd == pytest.approx(res.total_cost_usd)
        assert sum(c.score for c in costs) / len(costs) == pytest.approx(res.mean_score)
        assert sum(call.gpu_seconds_isolated or 0.0 for call in calls) == pytest.approx(
            res.gpu_seconds_isolated
        )
        assert "item_costs" not in res.model_dump()  # report JSON shape unchanged

    b4_tiers = {c.item_id: [call.component for call in c.calls] for c in b4.item_costs}
    assert b4_tiers["i0"] == ["small"]
    assert b4_tiers["i2"] == ["small", "medium"]
    assert b4_tiers["i4"] == ["small", "medium", "large"]
    assert all(len(c.calls) == 1 for c in by_name["B1_large"].item_costs)

    weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, {it.package for it in items})
    b4_mix = mix_summary(b4.item_costs, weights, prices)
    b1_mix = mix_summary(by_name["B1_large"].item_costs, weights, prices)
    assert b4_mix.cost_complete and b4_mix.cost_per_item_usd < b1_mix.cost_per_item_usd

    # Error handling checks for invalid store lookups and cascade params.
    with pytest.raises(ValueError, match="tier_order"):
        evaluate_cascade_b4(
            items=items,
            store=store,
            tiers=pricing,
            confidence_fn=_conf,
            sampling_params=sampling,
            tier_order=(),
        )
    with pytest.raises(KeyError, match="Missing registered tier"):
        evaluate_routed_policy(
            name="bad",
            items=items,
            store=store,
            tiers=pricing,
            tier_selector=lambda _it: "nonexistent",
            sampling_params=sampling,
        )
