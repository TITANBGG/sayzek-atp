"""Run the frozen training grid, or separately validate the single pinned finalist."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
from scripts.faz1_router_improvement import build_grouped_folds
from scripts.faz1_val_analysis import (
    AGENT_SCORING,
    REPEATS,
    StoreContext,
    _membership_sha256,
    _write_json,
    add_routing_inputs,
    build_store_context,
    load_embedding_cache,
    load_oracle_labels,
    load_trainval_items,
    read_jsonl,
)

from sayzek.router import RoutingContext, TierCapabilities, TwoStageEmbeddingRouter
from sayzek.router.types import DEFAULT_TIER_ORDER, load_tier_capabilities
from sayzek.scoring.oracle import is_sufficient, oracle_label, threshold_for_scorer
from sayzek.sim.b0_b1 import RouteItem, score_item
from sayzek.sim.baselines import _record_cost_usd, binary_auroc
from sayzek.sim.calibration import _routing_context_for_item
from sayzek.sim.cost import PREREG_TRAFFIC_WEIGHTS, restrict_weights
from sayzek.sim.splits import connected_component_ids

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Candidate:
    soft: bool
    preprocessing: Literal["l2", "standard", "pca"]
    penalty: float
    dimensions: int = 0
    k: int = 0
    temperature: float = 0.03


# One-based identifiers follow the exact order frozen in 4870f78.
GRID = [
    candidate
    for soft in (False, True)
    for candidate in (
        *(Candidate(soft, "l2", c) for c in (0.1, 0.001, 0.01, 1.0, 10.0)),
        *(Candidate(soft, "standard", c) for c in (0.001, 0.01, 0.1, 1.0)),
        *(Candidate(soft, "pca", c, d) for d in (32, 128, 256) for c in (0.001, 0.01)),
        *(
            Candidate(soft, "l2", 0.01, k=k, temperature=t)
            for k, t in ((8, 0.03), (32, 0.03), (32, 0.1), (128, 0.03), (128, 0.1))
        ),
    )
]


def soft_target(scorer: str, scores: Sequence[float], small: bool) -> float:
    """Compute the training rate and check its agreement with the official binary label."""
    threshold = threshold_for_scorer(scorer)
    if is_sufficient(scores, correct_threshold=threshold) != small:
        raise ValueError("Small repeat scores disagree with the official label")
    return sum(score >= threshold for score in scores) / len(scores)


def fit_candidate(
    config: Candidate,
    items: Sequence[RouteItem],
    labels: Mapping[str, str],
    targets: Mapping[str, float],
    contexts: Mapping[str, RoutingContext],
    tiers: Mapping[str, TierCapabilities],
    trace: dict[int, float] | None = None,
) -> TwoStageEmbeddingRouter:
    fit = [it for it in items if labels.get(it.item_id) in DEFAULT_TIER_ORDER]
    rate = {0.001: 1.0, 10.0: 0.05}.get(config.penalty, 0.5)
    return TwoStageEmbeddingRouter(
        tiers,
        feature_mode="embedding",
        small_l2=config.penalty,
        preprocessing=config.preprocessing,
        pca_dim=config.dimensions,
        neighbors=config.k,
        neighbor_temperature=config.temperature,
        epochs=600 if config.penalty == 0.001 else 200,
        learning_rate=rate,
    ).fit(
        [it.prompt for it in fit],
        [labels[it.item_id] for it in fit],
        contexts=[contexts[it.item_id] for it in fit],
        loss_trace=trace,
        small_rates=[targets[it.item_id] for it in fit] if config.soft else None,
    )


def _training_rows(path: Path, ids: set[str]) -> dict[str, dict[str, Any]]:
    """Read only matching payloads from the item_id-first train/val JSONL files."""
    rows = {}
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            match = re.match(r'^\s*\{\s*"item_id"\s*:\s*"([^"]+)"', line)
            if not match or match[1] not in ids:
                continue
            if match[1] in rows:
                raise ValueError(f"Duplicate training row in {path}")
            rows[match[1]] = json.loads(line)
    if set(rows) != ids:
        raise ValueError(f"Incomplete training data in {path}")
    return rows


def load_training(
    args: argparse.Namespace,
) -> tuple[list[RouteItem], dict[str, RoutingContext], dict[str, str], dict[str, float]]:
    ids = {row["item_id"] for row in read_jsonl(args.release_items_dir / "train.jsonl")}
    manifest = json.loads(args.split_manifest.read_text(encoding="utf-8"))
    if _membership_sha256(ids) != manifest["membership_sha256"]["train"]:
        raise ValueError("Unpinned training membership")
    items = [RouteItem.model_validate(r) for r in _training_rows(args.data, ids).values()]
    labels = {}
    targets = {}
    contexts = {}
    cache = json.loads(args.embedding_manifest.read_text(encoding="utf-8"))
    if not cache["complete"]:
        raise ValueError("Incomplete embedding cache")
    embeddings = _training_rows(args.embeddings, ids)
    oracle = _training_rows(args.labels, ids)
    for item in items:
        key = item.item_id
        row = oracle[key]
        if item.scorer_type == "rubric" and row["status"] == "deferred":
            continue
        vector = embeddings[key]
        if (
            vector["prompt_sha256"] != hashlib.sha256(item.prompt.encode()).hexdigest()
            or vector["model"] != cache["model"]
        ):
            raise ValueError(f"Embedding mismatch for {key}")
        contexts[key] = _routing_context_for_item(item).model_copy(
            update={"embedding": vector["embedding"]}
        )
        if (
            row["scorer_version"] != "v1.4"
            or row["agent_scoring"] != AGENT_SCORING
            or row["status"] != "labeled"
        ):
            raise ValueError(f"Expected v1.4 first_step labels for {key}")
        labels[key] = row["oracle_label"]
        targets[key] = soft_target(
            item.scorer_type, row["repeat_scores_by_tier"]["small"], labels[key] == "small"
        )
    return items, contexts, labels, targets


type Outcomes = dict[tuple[str, str, int], tuple[float, float]]
type LabelScores = Mapping[str, Mapping[str, Sequence[float]]]


def label_scores(path: Path, *, judged_only: bool = False) -> LabelScores:
    """Repeat scores of the label file: of a gold scenario, or only those of the judge."""
    return {
        row["item_id"]: row["repeat_scores_by_tier"]
        for row in read_jsonl(path)
        if row["status"] == "labeled" and (not judged_only or row.get("scorer_type") == "rubric")
    }


def cache_outcomes(
    items: Sequence[RouteItem],
    store: StoreContext,
    labels: Mapping[str, str],
    scenario: LabelScores | None = None,
) -> Outcomes:
    """Read and score each response once. Verify all three repeats against oracle labels.

    Questions in `scenario` take their scores from the label file, only the costs come from the
    store.
    """
    table: Outcomes = {}
    for item in items:
        given = scenario.get(item.item_id) if scenario is not None else None
        sufficient = {}
        for tier in DEFAULT_TIER_ORDER:
            scores = []
            for rep in REPEATS:
                rec = store.record(item, tier, rep)
                score = (
                    given[tier][rep]
                    if given is not None
                    else score_item(
                        item,
                        rec.response_text,
                        tool_calls_json=rec.tool_calls_json,
                        agent_scoring=AGENT_SCORING,
                    )
                )
                scores.append(score)
                table[item.item_id, tier, rep] = score, _record_cost_usd(rec, store.tiers[tier])
            sufficient[tier] = is_sufficient(
                scores, correct_threshold=threshold_for_scorer(item.scorer_type)
            )
        if oracle_label(sufficient, DEFAULT_TIER_ORDER).label != labels[item.item_id]:
            raise ValueError(f"Store/oracle mismatch for {item.item_id}")
    return table


def policy_totals(
    items: Sequence[RouteItem], table: Outcomes, choices: Mapping[str, str]
) -> tuple[float, float]:
    packages: dict[str, list[float]] = defaultdict(list)
    cost = 0.0
    for it in items:
        score, price = table[it.item_id, choices[it.item_id], it.repeat_idx]
        packages[it.package].append(score)
        cost += price
    weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, packages)
    return sum(weights[p] * sum(rows) / len(rows) for p, rows in packages.items()), cost


def package_errors(
    items: Sequence[RouteItem],
    labels: Mapping[str, str],
    scores: Mapping[str, float],
    choices: Mapping[str, str],
) -> dict[str, Any]:
    """False small decisions and unnecessary escalations relative to binary sufficiency."""
    result = {}
    for package in sorted({it.package for it in items}):
        keys = [it.item_id for it in items if it.package == package]
        truth = [labels[key] == "small" for key in keys]
        result[package] = {
            "n": len(keys),
            "auroc": binary_auroc(truth, [scores[key] for key in keys]),
            "false_small": sum(choices[key] == "small" and labels[key] != "small" for key in keys),
            "false_upgrade": sum(
                choices[key] != "small" and labels[key] == "small" for key in keys
            ),
            "unsolvable": sum(labels[key] == "unsolvable" for key in keys),
        }
    return result


def select_finalists(rows: Sequence[dict[str, Any]], b1_score: float, b1_cost: float) -> list[int]:
    eligible = [
        r
        for r in rows
        if r["auroc"] >= 0.758 and r["macro"] >= b1_score - 3 and r["cr"] <= 0.6 * b1_cost
    ]
    eligible.sort(key=lambda r: (-r["auroc"], r["cr"], r["id"]))
    return [r["id"] for r in eligible[:3]]


def validate_finalist(args: argparse.Namespace) -> None:
    """Score the pinned candidate once and keep its decisions for the two reporting scenarios."""
    number = args.candidate
    train, contexts, labels, targets = load_training(args)
    router = fit_candidate(
        GRID[number - 1], train, labels, targets, contexts, load_tier_capabilities(args.models)
    )
    _, val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    components = connected_component_ids([*train, *val])
    if {components[it.item_id] for it in train} & {components[it.item_id] for it in val}:
        raise ValueError("Overlapping train/val components")
    vectors, _ = load_embedding_cache(args.embeddings, args.embedding_manifest, [*train, *val])
    oracle = load_oracle_labels(args.labels)
    scored = [it for it in val if it.scorer_type != "rubric" or it.item_id in oracle]
    truth = {it.item_id: oracle[it.item_id].label for it in scored}
    store = build_store_context(args.config, args.models, args.store)
    scenario = label_scores(args.labels, judged_only=not args.scores_from_labels)
    table = cache_outcomes(scored, store, truth, scenario)
    b1_macro, b1_cr = policy_totals(scored, table, dict.fromkeys(truth, "large"))
    scores = {}
    choices = {}
    for it in scored:
        ctx = _routing_context_for_item(it).model_copy(update={"embedding": vectors[it.item_id]})
        decision = router.score(it.prompt, ctx)
        scores[it.item_id] = decision.small_sufficiency_score
        choices[it.item_id] = decision.selected_tier
    macro, cr = policy_totals(scored, table, choices)
    _write_json(
        args.out_dir / "finalist.json",
        {
            "id": number,
            "auroc": binary_auroc([truth[k] == "small" for k in scores], list(scores.values())),
            "macro": macro,
            "cr": cr,
            "b1_macro": b1_macro,
            "b1_cr": b1_cr,
            "packages": package_errors(scored, truth, scores, choices),
            "counts": Counter(choices.values()),
            "decisions": {k: [choices[k], scores[k]] for k in scores},
        },
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_routing_inputs(parser)
    parser.add_argument("--validate", action="store_true", help="Evaluate only the pinned finalist")
    parser.add_argument(
        "--candidate",
        type=int,
        choices=range(1, len(GRID) + 1),
        metavar="NUMBER",
        default=26,
        help="Finalist that `--validate` scores (default: 26, chosen on 2026-12-17)",
    )
    parser.add_argument(
        "--scores-from-labels",
        action="store_true",
        help="Use the repeat scores of a gold scenario instead of the official scorer",
    )
    args = parser.parse_args(argv)
    args.out_dir.mkdir(parents=True, exist_ok=False)
    if args.validate:
        validate_finalist(args)
        return 0
    train, contexts, labels, targets = load_training(args)
    scored = [it for it in train if it.item_id in labels]
    folds = build_grouped_folds(train, 5, 42)
    tiers = load_tier_capabilities(args.models)
    logger.info("Caching %d training responses", len(scored) * 9)
    table = cache_outcomes(
        scored,
        build_store_context(args.config, args.models, args.store),
        labels,
        label_scores(args.labels, judged_only=not args.scores_from_labels),
    )
    b1_score, b1_cost = policy_totals(scored, table, dict.fromkeys(labels, "large"))
    rows: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    for number, config in enumerate(GRID, 1):
        scores = {}
        choices = {}
        fold_aurocs = []
        for fold in folds:
            trace: dict[int, float] = {}
            router = fit_candidate(
                config,
                [train[i] for i in fold.train_indices],
                labels,
                targets,
                contexts,
                tiers,
                trace if number == 1 else None,
            )
            if number == 1:
                diagnostics.append(
                    {
                        "loss": trace,
                        "norm": float(np.linalg.norm(router.to_dict()["small_weights"])),
                    }
                )
            keys = []
            for idx in fold.validation_indices:
                item = train[idx]
                if item.item_id not in labels:
                    continue
                key = item.item_id
                keys.append(key)
                decision = router.score(item.prompt, contexts[key])
                scores[key] = decision.small_sufficiency_score
                choices[key] = decision.selected_tier
            fold_auc = binary_auroc([labels[k] == "small" for k in keys], [scores[k] for k in keys])
            if fold_auc is None:
                raise ValueError("Single-class fold")
            fold_aurocs.append(fold_auc)
        auc = binary_auroc([labels[k] == "small" for k in scores], list(scores.values()))
        macro, cost = policy_totals(scored, table, choices)
        row = {
            "id": number,
            "auroc": auc,
            "mean": float(np.mean(fold_aurocs)),
            "sd": float(np.std(fold_aurocs)),
            "macro": macro,
            "cr": cost,
            "packages": package_errors(scored, labels, scores, choices),
        }
        rows.append(row)
        if number == 1:
            _write_json(
                args.out_dir / "diagnostics.json",
                {
                    "trace": diagnostics,
                    "baseline": row,
                    "all": Counter(round(t * 3) for t in targets.values()),
                    "fit": Counter(
                        round(t * 3) for k, t in targets.items() if labels[k] != "unsolvable"
                    ),
                    "b1_macro": b1_score,
                    "b1_cr": b1_cost,
                    "records": len(table),
                },
            )
        logger.info("Candidate %d: AUROC %.6f, macro %.3f, CR %.5f", number, auc, macro, cost)
    _write_json(
        args.out_dir / "cv.json",
        {"results": rows, "finalists": select_finalists(rows, b1_score, b1_cost)},
    )
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
