"""Regression checks for train-only selection of the Faz 1.4 router."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from scripts.faz1_router_auroc import (
    GRID,
    cache_outcomes,
    fit_candidate,
    label_scores,
    select_finalists,
    soft_target,
)

from sayzek.router import RoutingContext, TierCapabilities, TwoStageEmbeddingRouter
from sayzek.sim.b0_b1 import RouteItem


def _tiers() -> dict[str, TierCapabilities]:
    return {
        s: TierCapabilities(tier=s, name=s, context_window=8192)
        for s in ("small", "medium", "large")
    }


def test_legacy_parameters_and_weights() -> None:
    contexts = [RoutingContext(embedding=v) for v in [[1, 0], [0, 1], [-1, 0]]]
    router = TwoStageEmbeddingRouter(_tiers(), feature_mode="embedding", epochs=5)
    router.fit(["q"] * 3, ["small", "medium", "large"], contexts=contexts)
    state = router.to_dict()
    assert state["small_weights"] == pytest.approx([0.7075875690271316, -0.26474757471166815])
    assert state["tier_weights"] == pytest.approx([-0.4999418420468746, -0.49994184204687453])
    assert "preprocessing" not in state and "neighbors" not in state
    assert TwoStageEmbeddingRouter.from_dict(state, _tiers()).to_dict() == state
    with pytest.raises(ValueError):
        TwoStageEmbeddingRouter.from_dict({**state, "feature_mode": "invalid"}, _tiers())


def test_finalists_require_all_three_conditions_and_respect_budget() -> None:
    assert len(set(GRID)) == len(GRID) == 40
    rows = [
        {"id": 1, "auroc": 0.75799, "macro": 90, "cr": 1},
        {"id": 2, "auroc": 0.81, "macro": 86.99, "cr": 1},
        {"id": 3, "auroc": 0.83, "macro": 91, "cr": 6.01},
    ]
    assert select_finalists(rows, 90, 10) == []
    rows.extend({"id": i, "auroc": 0.758, "macro": 87, "cr": 6} for i in range(7, 3, -1))
    assert select_finalists(rows, 90, 10) == [4, 5, 6]


@pytest.mark.parametrize(
    "scorer, scores, hits",
    [
        ("em_f1", [79.9, 80, 100], 2),
        ("numeric", [99, 100, 0], 1),
        ("state_match", [0, 0, 0], 0),
        ("label", [100, 100, 100], 3),
    ],
)
def test_soft_target_consistent_with_official_label(
    scorer: str, scores: list[float], hits: int
) -> None:
    assert soft_target(scorer, scores, hits >= 2) == hits / 3
    with pytest.raises(ValueError):
        soft_target(scorer, scores, hits < 2)


@pytest.mark.parametrize("preprocessing, k", [("standard", 0), ("pca", 0), ("l2", 2)])
def test_fold_isolation_and_roundtrip(preprocessing: str, k: int) -> None:
    from dataclasses import replace

    config = replace(
        GRID[0],
        preprocessing=preprocessing,
        dimensions=2 if preprocessing == "pca" else 0,
        k=k,
        soft=True,
    )
    items = [
        RouteItem(
            item_id=str(i),
            prompt="q",
            package="numeric",
            gold_answer="0",
            scorer_type="numeric",
            template_id=str(i),
            source_group_id=str(i),
        )
        for i in range(5)
    ]
    contexts = {
        str(i): RoutingContext(embedding=v)
        for i, v in enumerate([[1, 0, 1], [0, 1, 1], [-1, 0, 1], [0, -1, 1], [1, 1, 1]])
    }
    labels = {"0": "small", "1": "medium", "2": "large", "3": "unsolvable", "4": "small"}
    targets = {"0": 2 / 3, "1": 1 / 3, "2": 0.0}
    router = fit_candidate(config, items[:4], labels, targets, contexts, _tiers())
    contexts["4"] = RoutingContext(embedding=[1e15, -1e15, 1.0])
    contexts["3"] = contexts["4"]
    other = fit_candidate(config, items[:4], labels, targets, contexts, _tiers())
    assert router.to_dict() == other.to_dict()
    restored = TwoStageEmbeddingRouter.from_dict(json.loads(json.dumps(router.to_dict())), _tiers())
    assert restored.to_dict() == router.to_dict()
    for ctx in contexts.values():
        assert restored.score("q", ctx) == router.score("q", ctx)


def test_compare_router_reports_detects_historical_numeric_drift(tmp_path: Path) -> None:
    from scripts.compare_router_reports import compare_reports

    old, new = tmp_path / "old", tmp_path / "new"
    for root in (old, new):
        (root / "router").mkdir(parents=True)
        (root / "cost").mkdir()
        rows = [{"name": "B1_large", "mean": 81.0}]
        costs = {"mix_summaries": {}, "price_ratio_curves": {}}
        if root == new:
            rows.append({"name": "B3c_two_stage", "n_items": 3})
            costs["mix_summaries"]["B3c_two_stage"] = {"mean": 82.0}
            costs["price_ratio_curves"]["B3c_two_stage"] = [{"ratio": 1.0}]
        scenario = {"n_evaluated": 3, "results": rows}
        (root / "router/router_val_metrics.json").write_text(json.dumps({"scenarios": [scenario]}))
        (root / "cost/cost_report.json").write_text(json.dumps(costs))
    assert compare_reports(old, new) == 2
    path = new / "router/router_val_metrics.json"
    path.write_text(path.read_text().replace("81.0", "81.0000001"))
    with pytest.raises(ValueError, match="mean"):
        compare_reports(old, new)


def test_outcomes_can_use_the_scores_of_a_gold_scenario(tmp_path: Path) -> None:
    item = RouteItem(
        item_id="q1",
        package="numeric",
        prompt="?",
        gold_answer="10",
        scorer_type="numeric",
        template_id="t",
        source_group_id="g",
        difficulty="easy",
    )
    record = SimpleNamespace(
        response_text="12", tool_calls_json=None, tokens_in=1_000_000, tokens_out=0
    )
    pricing = SimpleNamespace(price_per_1m_in_usd=2.0, price_per_1m_out_usd=1.0)
    store = SimpleNamespace(
        record=lambda *_: record, tiers=dict.fromkeys(("small", "medium", "large"), pricing)
    )
    full = dict.fromkeys(("small", "medium", "large"), [100.0, 100.0, 0.0])
    path = tmp_path / "oracle_labels.jsonl"
    row = {"item_id": "q1", "status": "labeled", "repeat_scores_by_tier": full}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Store/oracle mismatch"):
        cache_outcomes([item], store, {"q1": "small"})  # type: ignore[arg-type]
    table = cache_outcomes([item], store, {"q1": "small"}, label_scores(path))  # type: ignore[arg-type]
    assert [table["q1", "large", rep] for rep in range(3)] == [
        (100.0, 2.0),
        (100.0, 2.0),
        (0.0, 2.0),
    ]
