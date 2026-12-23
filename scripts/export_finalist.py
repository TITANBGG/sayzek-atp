"""Export a trained router for the gateway after an exact replay of its choices, without tuning.

`two_stage` is candidate 26. The defaults rebuild the router of the Phase 1.4 report, which T02
measured. Other labels (new golds, tiers or judge scores) give another router: `--finalist` names
the decision file of that run (`faz1_router_auroc --validate`) and `--finalist-sha256` pins it.

`task_type_rule` is the row `task_type_rule_predicted` of the RQ1 table: the cheapest tier of
every task type that is good enough on train. A request does not say its type, so one classifier
learns the tier from the prompt embedding.
"""

import argparse
import hashlib
import json
import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.faz1_package_baseline import select_package_rule
from scripts.faz1_router_auroc import GRID, fit_candidate, load_training
from scripts.faz1_val_analysis import (
    add_routing_inputs,
    load_embedding_cache,
    load_trainval_items,
    read_jsonl,
)
from scripts.rq1_table import fit_rule, follow

from sayzek.router import BaseRouter, EmbeddingLogisticRouter, TwoStageEmbeddingRouter
from sayzek.router.types import load_tier_capabilities
from sayzek.sim.b0_b1 import RouteItem

FINALIST = Path("runs/auroc-finalist-20261217/finalist.json")
PIN = "f4d31989330027bfa11a9c0794f24b3ba89b535b2e74f383eccfb9109f608ed6"


def read_finalist(path: Path = FINALIST, pin: str = PIN) -> dict[str, Any]:
    """Require the immutable decision file with this hash."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError("Finalist SHA-256 mismatch")
    data: dict[str, Any] = json.loads(raw)
    return data


def check_decisions(expected: dict[str, Any], actual: dict[str, Any]) -> None:
    """Allow no tolerance on either tier or continuous score."""
    if not expected or actual != expected:
        raise ValueError("Finalist replay mismatch")


def replay(
    router: BaseRouter, items: Sequence[RouteItem], vectors: Mapping[str, Sequence[float]]
) -> dict[str, Any]:
    """Choice and score of every question in the form of the decision file."""
    choices, small = follow(router, items, vectors)
    return {key: [choices[key], small[key]] for key in choices}


def export(args: argparse.Namespace) -> None:
    """Rebuild the policy once and publish only a verified artifact."""
    if any(
        os.environ.get(k) != "1"
        for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")
    ):
        raise ValueError("Set BLAS, OMP and MKL to one thread")
    tiers = load_tier_capabilities(args.models)
    train, val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    vectors, _ = load_embedding_cache(args.embeddings, args.embedding_manifest, [*train, *val])
    fitted: EmbeddingLogisticRouter | TwoStageEmbeddingRouter
    if args.policy == "two_stage":
        frozen = read_finalist(args.finalist, args.finalist_sha256)
        items, contexts, labels, targets = load_training(args)
        fitted = fit_candidate(GRID[frozen["id"] - 1], items, labels, targets, contexts, tiers)
        expected = frozen["decisions"]
        # A comparison question has no decision while it waits for a judge score.
        asked = [it for it in val if it.scorer_type != "rubric" or it.item_id in expected]
    else:
        scores = {
            row["item_id"]: row["repeat_scores_by_tier"]
            for row in read_jsonl(args.labels)
            if row["status"] == "labeled"
        }
        labeled = [it for it in train if it.item_id in scores]
        rule = select_package_rule(labeled, scores)
        fitted = fit_rule(labeled, vectors, rule, tiers)
        asked = val
        expected = replay(fitted, asked, vectors)
        logging.info("rule=%s", rule)
    raw = json.dumps(fitted.to_dict(), sort_keys=True, allow_nan=False).encode()
    restored = type(fitted).from_dict(json.loads(raw), tiers)
    actual = replay(restored, asked, vectors)
    check_decisions(expected, actual)
    args.out_dir.mkdir(parents=True, exist_ok=False)
    with (args.out_dir / "router.json").open("xb") as stream:
        stream.write(raw)
    digest = hashlib.sha256(raw).hexdigest()
    logging.info("policy=%s exact=%d sha256=%s", args.policy, len(actual), digest)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    add_routing_inputs(parser)
    parser.add_argument("--policy", choices=("two_stage", "task_type_rule"), default="two_stage")
    parser.add_argument("--finalist", type=Path, default=FINALIST)
    parser.add_argument("--finalist-sha256", default=PIN)
    export(parser.parse_args(argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
