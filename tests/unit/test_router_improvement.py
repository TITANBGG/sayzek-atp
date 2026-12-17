"""Regression tests for the train-CV-selected Faz 1.4 router."""

from __future__ import annotations

import pytest
from scripts.faz1_router_improvement import build_grouped_folds

from sayzek.router import RoutingContext, TierCapabilities, TwoStageEmbeddingRouter
from sayzek.sim.b0_b1 import RouteItem


def _tiers() -> dict[str, TierCapabilities]:
    return {
        name: TierCapabilities(tier=name, name=name, context_window=8192)
        for name in ("small", "medium", "large")
    }


def test_two_stage_router_does_not_collapse_on_85_15_embeddings() -> None:
    """The minority large class remains reachable under severe class imbalance."""
    embeddings = [[1.0, 0.0] for _ in range(85)] + [[0.0, 1.0] for _ in range(15)]
    labels = ["small"] * 85 + ["large"] * 15
    contexts = [RoutingContext(embedding=vec) for vec in embeddings]
    router = TwoStageEmbeddingRouter(
        _tiers(), feature_mode="embedding", small_threshold=0.5, epochs=100
    ).fit(["query"] * len(labels), labels, contexts=contexts)

    selected = [router.score("query", context).selected_tier for context in contexts]

    assert selected.count("large") >= 1
    assert selected.count("small") >= 1


def test_two_stage_router_ignores_package_metadata() -> None:
    """Offline package annotations cannot affect a live routing decision."""
    router = TwoStageEmbeddingRouter(_tiers(), feature_mode="embedding", epochs=80).fit(
        ["short question", "long reasoning"],
        ["small", "large"],
        contexts=[
            RoutingContext(embedding=[1.0, 0.0]),
            RoutingContext(embedding=[0.0, 1.0]),
        ],
    )
    first = router.score(
        "same request",
        RoutingContext(embedding=[0.8, 0.2], metadata={"package": "numeric"}),
    )
    second = router.score(
        "same request",
        RoutingContext(embedding=[0.8, 0.2], metadata={"package": "extraction"}),
    )

    assert first.selected_tier == second.selected_tier
    assert first.probabilities == second.probabilities


def test_two_stage_router_serialization_preserves_decisions() -> None:
    """A fitted router round trip preserves its deterministic decisions."""
    router = TwoStageEmbeddingRouter(
        _tiers(), feature_mode="embedding_rules", small_threshold=0.4, epochs=80
    ).fit(
        ["kısa soru", "uzun karşılaştırma ve gerekçe"],
        ["small", "large"],
        contexts=[
            RoutingContext(embedding=[1.0, 0.0]),
            RoutingContext(embedding=[0.0, 1.0], requires_tools=True),
        ],
    )
    contexts = [
        RoutingContext(embedding=[0.9, 0.1]),
        RoutingContext(embedding=[0.1, 0.9], requires_tools=True),
    ]
    before = [router.score("test", ctx) for ctx in contexts]
    restored = TwoStageEmbeddingRouter.from_dict(router.to_dict(), _tiers())
    after = [restored.score("test", ctx) for ctx in contexts]

    assert [row.selected_tier for row in before] == [row.selected_tier for row in after]
    assert [row.probabilities for row in before] == [row.probabilities for row in after]


def test_grouped_cv_never_splits_connected_components() -> None:
    """Every template/source connected component belongs to one CV validation fold."""
    items = [
        RouteItem(
            item_id=f"item-{idx}",
            package="numeric",
            prompt=f"Question {idx}",
            gold_answer=str(idx),
            scorer_type="numeric",
            template_id=f"template-{idx // 2}",
            source_group_id=f"source-{idx // 2}",
        )
        for idx in range(20)
    ]

    # Connect pairs 0/1 and 2/3 by source alone, even across different templates.
    items[2] = items[2].model_copy(update={"source_group_id": items[1].source_group_id})
    folds = build_grouped_folds(items, n_splits=5, seed=42)

    assert len(folds) == 5
    assert sorted(i for fold in folds for i in fold.validation_indices) == list(range(len(items)))
    for fold in folds:
        assert bool(fold.validation_indices)
        assert set(fold.train_indices) | set(fold.validation_indices) == set(range(len(items)))
        assert len(set(fold.validation_indices) & {0, 1, 2, 3}) in (0, 4)
        validation_ids = {items[index].item_id for index in fold.validation_indices}
        train_ids = {items[index].item_id for index in fold.train_indices}
        assert train_ids.isdisjoint(validation_ids)
        component_folds: dict[tuple[str, str], set[str]] = {}
        for item in items:
            component = (item.template_id, item.source_group_id)
            component_folds.setdefault(component, set()).add(
                "validation" if item.item_id in validation_ids else "train"
            )
        assert all(len(split_names) == 1 for split_names in component_folds.values())

    with pytest.raises(ValueError, match="components"):
        build_grouped_folds(items, n_splits=10, seed=42)


def test_small_threshold_gates_before_medium_large_choice() -> None:
    labels = ["small", "small", "medium", "medium", "medium", "large", "large", "large"]
    ctx = RoutingContext(embedding=[1.0])
    router = TwoStageEmbeddingRouter(
        _tiers(), feature_mode="embedding", class_weight="none", small_threshold=0.32
    ).fit(["query"] * len(labels), labels, contexts=[ctx] * len(labels))
    decision = router.score("query", ctx)
    assert decision.small_sufficiency_score < router.small_threshold
    assert decision.selected_tier == "medium"
