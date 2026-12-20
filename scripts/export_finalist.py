"""Export only frozen candidate 26 after an exact round-trip replay, without tuning."""

import argparse
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

from scripts.faz1_router_auroc import GRID, fit_candidate, load_training
from scripts.faz1_val_analysis import add_routing_inputs, load_embedding_cache, load_trainval_items

from sayzek.router import TwoStageEmbeddingRouter
from sayzek.router.types import load_tier_capabilities
from sayzek.sim.calibration import _routing_context_for_item

FINALIST = Path("runs/auroc-finalist-20261217/finalist.json")
PIN = "f4d31989330027bfa11a9c0794f24b3ba89b535b2e74f383eccfb9109f608ed6"


def read_finalist(path: Path = FINALIST) -> dict[str, Any]:
    """Require the immutable decision file from the Phase 1.4 report."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("Finalist SHA-256 mismatch")
    data: dict[str, Any] = json.loads(raw)
    return data


def check_decisions(expected: dict[str, Any], actual: dict[str, Any]) -> None:
    """Allow no tolerance on either tier or continuous score."""
    if len(expected) != 244 or actual != expected:
        raise ValueError("Finalist replay mismatch")


def export(args: argparse.Namespace) -> None:
    """Rebuild the pinned training policy once and publish only a verified artifact."""
    if any(
        os.environ.get(k) != "1"
        for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")
    ):
        raise ValueError("Set BLAS, OMP and MKL to one thread")
    frozen = read_finalist()
    tiers = load_tier_capabilities(args.models)
    training, contexts, labels, targets = load_training(args)
    train, val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    vectors, _ = load_embedding_cache(args.embeddings, args.embedding_manifest, [*train, *val])
    args.out_dir.mkdir(parents=True, exist_ok=False)
    fitted = fit_candidate(GRID[frozen["id"] - 1], training, labels, targets, contexts, tiers)
    raw = json.dumps(fitted.to_dict(), sort_keys=True, allow_nan=False).encode()
    router = TwoStageEmbeddingRouter.from_dict(json.loads(raw), tiers)
    actual = {}
    for item in val:
        if item.scorer_type == "rubric":
            continue
        context = _routing_context_for_item(item).model_copy(
            update={"embedding": vectors[item.item_id]}
        )
        decision = router.score(item.prompt, context)
        actual[item.item_id] = [decision.selected_tier, decision.small_sufficiency_score]
    check_decisions(frozen["decisions"], actual)
    with (args.out_dir / "router.json").open("xb") as stream:
        stream.write(raw)
    logging.info("candidate=26 exact=%d sha256=%s", len(actual), hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    add_routing_inputs(parser)
    asyncio.run(asyncio.to_thread(export, parser.parse_args()))
