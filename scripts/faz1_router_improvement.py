"""Select a two-stage router on grouped train folds and replay its decisions on validation."""

from __future__ import annotations

import argparse
import logging
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from scripts.faz1_val_analysis import (
    _write_json,
    add_routing_inputs,
    build_store_context,
    first_step_overrides,
    load_embedding_cache,
    load_oracle_labels,
    load_trainval_items,
)

from sayzek.router import RoutingContext, TierCapabilities, TwoStageEmbeddingRouter
from sayzek.router.types import DEFAULT_TIER_ORDER, load_tier_capabilities
from sayzek.scoring.oracle import OracleLabel
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.baselines import binary_auroc, evaluate_routed_policy
from sayzek.sim.calibration import _routing_context_for_item
from sayzek.sim.splits import connected_component_ids

type FeatureMode = Literal["rules", "embedding", "embedding_rules"]
FEATURE_MODES: tuple[FeatureMode, ...] = ("rules", "embedding", "embedding_rules")


@dataclass(frozen=True)
class Fold:
    train_indices: tuple[int, ...]
    validation_indices: tuple[int, ...]


def build_grouped_folds(items: Sequence[RouteItem], n_splits: int, seed: int) -> list[Fold]:
    """Balance fold sizes without cutting transitive template/source components."""
    ids = connected_component_ids(items)
    if len(ids) != len(items):
        raise ValueError("Duplicate item IDs in grouped cross-validation")
    groups: dict[int, list[int]] = defaultdict(list)
    for idx, item in enumerate(items):
        groups[ids[item.item_id]].append(idx)
    if not 2 <= n_splits <= len(groups):
        raise ValueError("Fold count must be between two and the number of independent components")
    ordered = [groups[key] for key in sorted(groups)]
    random.Random(seed).shuffle(ordered)
    buckets: list[list[int]] = [[] for _ in range(n_splits)]
    for group in sorted(ordered, key=len, reverse=True):
        min(buckets, key=len).extend(group)
    indices = set(range(len(items)))
    return [Fold(tuple(sorted(indices.difference(b))), tuple(sorted(b))) for b in buckets]


def fit_router(
    mode: FeatureMode,
    items: Sequence[RouteItem],
    labels: Mapping[str, OracleLabel],
    contexts: Mapping[str, RoutingContext],
    tiers: Mapping[str, TierCapabilities],
) -> TwoStageEmbeddingRouter:
    """Fit on rows with an actionable tier label within the supplied training partition."""
    fit = [
        it
        for it in items
        if it.item_id in labels and labels[it.item_id].label in DEFAULT_TIER_ORDER
    ]
    return TwoStageEmbeddingRouter(tiers, feature_mode=mode).fit(
        [it.prompt for it in fit],
        [labels[it.item_id].label for it in fit],
        contexts=[contexts[it.item_id] for it in fit],
    )


def select_features(
    train: Sequence[RouteItem],
    labels: Mapping[str, OracleLabel],
    contexts: Mapping[str, RoutingContext],
    tiers: Mapping[str, TierCapabilities],
) -> tuple[FeatureMode, dict[FeatureMode, float]]:
    """Select by pooled out-of-fold small-sufficiency AUROC; ties use declaration order."""
    folds = build_grouped_folds(train, n_splits=5, seed=42)
    scores: dict[FeatureMode, float] = {}
    for mode in FEATURE_MODES:
        targets: list[bool] = []
        predictions: list[float] = []
        for fold in folds:
            router = fit_router(
                mode, [train[i] for i in fold.train_indices], labels, contexts, tiers
            )
            for idx in fold.validation_indices:
                item = train[idx]
                if item.scorer_type == "rubric":
                    continue
                targets.append(labels[item.item_id].label == "small")
                decision = router.score(item.prompt, contexts[item.item_id])
                predictions.append(decision.small_sufficiency_score)
        score = binary_auroc(targets, predictions)
        if score is None:
            raise ValueError("Out-of-fold predictions require both sufficiency classes")
        scores[mode] = score
    return max(scores, key=scores.__getitem__), scores


def main(argv: Sequence[str] | None = None) -> int:
    """Write the train selection, fitted parameters and held-out validation metrics."""
    parser = argparse.ArgumentParser(description=__doc__)
    add_routing_inputs(parser)
    args = parser.parse_args(argv)
    args.out_dir.mkdir(parents=True, exist_ok=False)
    train, val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    items = [*train, *val]
    components = connected_component_ids(items)
    if {components[it.item_id] for it in train} & {components[it.item_id] for it in val}:
        raise ValueError("Connected components overlap between train and validation")
    labels = load_oracle_labels(args.labels)
    if set(labels) != {it.item_id for it in items if it.scorer_type != "rubric"}:
        raise ValueError("Expected oracle labels for exactly the scorable train/val rows")
    vectors, _ = load_embedding_cache(args.embeddings, args.embedding_manifest, items)
    contexts = {
        it.item_id: _routing_context_for_item(it).model_copy(
            update={"embedding": vectors[it.item_id]}
        )
        for it in items
    }
    tiers = load_tier_capabilities(args.models)
    mode, scores = select_features(train, labels, contexts, tiers)
    router = fit_router(mode, train, labels, contexts, tiers)
    _write_json(args.out_dir / "router.json", router.to_dict())
    _write_json(
        args.out_dir / "train_cv.json",
        {
            "seed": 42,
            "folds": 5,
            "pooled_auroc": scores,
            "selected_features": mode,
        },
    )
    scored = [it for it in val if it.scorer_type != "rubric"]
    decisions = {it.item_id: router.score(it.prompt, contexts[it.item_id]) for it in scored}
    store = build_store_context(args.config, args.models, args.store)
    result = evaluate_routed_policy(
        name=router.name,
        items=scored,
        store=store.store,
        tiers=store.tiers,
        tier_selector=lambda it: decisions[it.item_id].selected_tier,
        small_sufficiency_scores=[decisions[it.item_id].small_sufficiency_score for it in scored],
        oracle_table=labels,
        score_overrides=first_step_overrides(scored, store),
        **store.lookup_kwargs(),
    )
    _write_json(args.out_dir / "validation.json", result.model_dump(mode="json"))
    logging.getLogger(__name__).info(
        "Selected %s, val AUROC %.4f", mode, result.auroc_small_sufficient
    )
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
