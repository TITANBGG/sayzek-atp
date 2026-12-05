"""Build a deterministic stratified train-only subset for Phase 1.3 oracle smoke runs."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import random
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from sayzek.sim import RouteItem, split_route_items
from sayzek.sim.b0_b1 import load_route_items
from sayzek.sim.splits import build_split_manifest

logger = logging.getLogger(__name__)

DEFAULT_DATASET = Path("data/routebench/v1_draft2.jsonl")
DEFAULT_MANIFEST = Path("data/routebench/split_manifest_v1_draft2.json")
DEFAULT_OUT = Path("data/routebench/smoke_train_50_v1_draft2.jsonl")


def select_stratified_train_subset(
    train_items: Sequence[RouteItem],
    *,
    per_package: int = 10,
    seed: int = 42,
) -> list[RouteItem]:
    """Select exactly `per_package` items per package deterministically from `train_items`."""
    if per_package < 1:
        msg = f"per_package must be >= 1, got {per_package}"
        raise ValueError(msg)
    by_package: dict[str, list[RouteItem]] = defaultdict(list)
    for item in train_items:
        by_package[item.package].append(item)
    if not by_package:
        msg = "No train items available to sample from"
        raise ValueError(msg)

    rng = random.Random(seed)
    selected: list[RouteItem] = []
    for package in sorted(by_package):
        pool = sorted(by_package[package], key=lambda item: item.item_id)
        if len(pool) < per_package:
            msg = (
                f"Package {package!r} has fewer than {per_package} train items (found {len(pool)})"
            )
            raise ValueError(msg)
        selected.extend(rng.sample(pool, per_package))

    selected.sort(key=lambda item: (item.package, item.item_id))
    return selected


def build_stratified_train_subset(
    dataset_path: Path,
    split_manifest_path: Path,
    *,
    per_package: int = 10,
    seed: int = 42,
) -> list[RouteItem]:
    """Verify split manifest integrity and return a train-only stratified smoke subset."""
    dataset_sha256 = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    pinned = json.loads(split_manifest_path.read_text(encoding="utf-8"))
    if pinned.get("dataset_sha256") != dataset_sha256:
        msg = (
            f"Dataset SHA-256 mismatch: {dataset_sha256} != manifest {pinned.get('dataset_sha256')}"
        )
        raise ValueError(msg)
    manifest_seed = int(pinned["seed"])
    items = load_route_items(dataset_path)
    splits = split_route_items(items, seed=manifest_seed)
    computed = build_split_manifest(splits, seed=manifest_seed, dataset_sha256=dataset_sha256)
    if (
        pinned.get("counts") != computed.counts
        or pinned.get("membership_sha256") != computed.membership_sha256
    ):
        msg = f"Computed splits do not match pinned manifest {split_manifest_path}"
        raise ValueError(msg)

    subset = select_stratified_train_subset(splits.train, per_package=per_package, seed=seed)

    # Belt-and-suspenders guard against any val/test membership or group overlap (Hard Gate 7).
    forbidden_items = [*splits.val, *splits.test]
    forbidden_ids = {it.item_id for it in forbidden_items}
    forbidden_templates = {it.template_id for it in forbidden_items}
    forbidden_groups = {it.source_group_id for it in forbidden_items}
    for item in subset:
        if (
            item.item_id in forbidden_ids
            or item.template_id in forbidden_templates
            or item.source_group_id in forbidden_groups
        ):
            msg = f"Subset item {item.item_id} overlaps val/test split or group"
            raise ValueError(msg)
    return subset


def write_jsonl_lf(path: Path, items: Sequence[RouteItem]) -> None:
    """Write RouteItem records as UTF-8 JSONL with LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(item.model_dump_json() + "\n" for item in items)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for building the train-only smoke subset."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--split-manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--per-package", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Generate and persist the stratified train-only smoke subset."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    subset = build_stratified_train_subset(
        args.dataset,
        args.split_manifest,
        per_package=args.per_package,
        seed=args.seed,
    )
    write_jsonl_lf(args.out, subset)
    out_sha256 = hashlib.sha256(args.out.read_bytes()).hexdigest()
    logger.info(
        "Wrote %d train-only smoke items (%d/package, seed=%d) to %s (sha256=%s)",
        len(subset),
        args.per_package,
        args.seed,
        args.out,
        out_sha256,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
