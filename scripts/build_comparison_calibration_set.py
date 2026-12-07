"""Build the deterministic train-only 100-item comparison calibration set (ADR-010)."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

from sayzek.sim import RouteItem, split_route_items
from sayzek.sim.b0_b1 import load_route_items
from sayzek.sim.splits import build_split_manifest

logger = logging.getLogger(__name__)

DEFAULT_DATASET = Path("data/routebench/v1_draft2.jsonl")
DEFAULT_MANIFEST = Path("data/routebench/split_manifest_v1_draft2.json")
DEFAULT_OUT = Path("data/routebench/calibration/comparison_cal100_v1.jsonl")
DEFAULT_DIFFICULTY_TARGETS: dict[str, int] = {"easy": 25, "medium": 25, "hard": 50}
_DIFFICULTY_ORDER: tuple[str, ...] = ("easy", "medium", "hard")


def select_comparison_calibration_items(
    train_items: Sequence[RouteItem],
    *,
    seed: int = 42,
    difficulty_targets: Mapping[str, int] | None = None,
    max_per_template: int = 2,
) -> list[RouteItem]:
    """Select comparison calibration items purely from item metadata in `train_items`.

    Enforces proportional difficulty counts (`25 easy / 25 medium / 50 hard` by default)
    and caps selections per `template_id` at `max_per_template`. Never touches model outputs.
    """
    if max_per_template < 1:
        msg = f"max_per_template must be >= 1, got {max_per_template}"
        raise ValueError(msg)

    targets = (
        dict(difficulty_targets)
        if difficulty_targets is not None
        else dict(DEFAULT_DIFFICULTY_TARGETS)
    )
    for diff, count in targets.items():
        if count < 0:
            msg = f"Difficulty target for {diff!r} must be >= 0, got {count}"
            raise ValueError(msg)

    by_diff: dict[str, list[RouteItem]] = defaultdict(list)
    for item in train_items:
        if item.package != "comparison":
            continue
        if item.difficulty is not None:
            by_diff[item.difficulty].append(item)

    rng = random.Random(seed)
    template_counts: Counter[str] = Counter()
    selected: list[RouteItem] = []

    ordered_diffs = [d for d in _DIFFICULTY_ORDER if d in targets] + sorted(
        d for d in targets if d not in _DIFFICULTY_ORDER
    )
    for diff in ordered_diffs:
        need = targets[diff]
        if need == 0:
            continue
        pool = sorted(by_diff.get(diff, []), key=lambda it: it.item_id)
        rng.shuffle(pool)
        picked_for_diff = 0
        for item in pool:
            if template_counts[item.template_id] >= max_per_template:
                continue
            selected.append(item)
            template_counts[item.template_id] += 1
            picked_for_diff += 1
            if picked_for_diff == need:
                break
        if picked_for_diff < need:
            msg = (
                f"Insufficient comparison train items for difficulty {diff!r} with "
                f"max_per_template={max_per_template}: needed {need}, selected {picked_for_diff}"
            )
            raise ValueError(msg)

    selected.sort(key=lambda it: it.item_id)
    return selected


def build_comparison_calibration_set(
    dataset_path: Path,
    split_manifest_path: Path,
    *,
    seed: int = 42,
    max_per_template: int = 2,
    difficulty_targets: Mapping[str, int] | None = None,
) -> list[RouteItem]:
    """Verify the pinned split manifest and return a train-only comparison calibration set."""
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

    selected = select_comparison_calibration_items(
        splits.train,
        seed=seed,
        difficulty_targets=difficulty_targets,
        max_per_template=max_per_template,
    )

    forbidden_items = [*splits.val, *splits.test]
    forbidden_ids = {it.item_id for it in forbidden_items}
    forbidden_templates = {it.template_id for it in forbidden_items}
    forbidden_groups = {it.source_group_id for it in forbidden_items}
    for item in selected:
        if (
            item.item_id in forbidden_ids
            or item.template_id in forbidden_templates
            or item.source_group_id in forbidden_groups
        ):
            msg = f"Calibration item {item.item_id} overlaps val/test split or group"
            raise ValueError(msg)
    return selected


def write_calibration_jsonl(items: Sequence[RouteItem], out_path: Path) -> str:
    """Write calibration items as LF JSONL and write a sibling `.sha256` file; return digest."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(item.model_dump_json() + "\n" for item in items)
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
    sha_path = out_path.with_suffix(".sha256")
    with sha_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(f"{digest}  {out_path.name}\n")
    return digest


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for building the ADR-010 comparison calibration set."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-per-template", type=int, default=2)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Generate and persist the train-only 100-item comparison calibration set."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    selected = build_comparison_calibration_set(
        args.dataset,
        args.manifest,
        seed=args.seed,
        max_per_template=args.max_per_template,
    )
    digest = write_calibration_jsonl(selected, args.out)
    diff_counts = Counter(it.difficulty or "unknown" for it in selected)
    n_templates = len({it.template_id for it in selected})
    logger.info(
        "Wrote %d train-only comparison calibration items (%d templates, diffs=%s, seed=%d) "
        "to %s (sha256=%s)",
        len(selected),
        n_templates,
        dict(sorted(diff_counts.items())),
        args.seed,
        args.out,
        digest,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
