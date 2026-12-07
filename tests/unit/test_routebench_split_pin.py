"""Pin the T03 split of TR-RouteBench v1 so items cannot silently move between splits (Faz 1.8)."""

import hashlib
import json
from pathlib import Path

from sayzek.sim import split_route_items
from sayzek.sim.b0_b1 import load_route_items
from sayzek.sim.splits import SplitManifest, build_split_manifest

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET = REPO_ROOT / "data" / "routebench" / "v1_draft3.jsonl"
PINNED_MANIFEST = REPO_ROOT / "data" / "routebench" / "split_manifest_v1_draft3.json"
PREVIOUS_MANIFEST = REPO_ROOT / "data" / "routebench" / "split_manifest_v1_draft2.json"


def test_routebench_v1_split_matches_pinned_manifest() -> None:
    pinned = SplitManifest.model_validate(json.loads(PINNED_MANIFEST.read_text(encoding="utf-8")))
    previous = SplitManifest.model_validate(
        json.loads(PREVIOUS_MANIFEST.read_text(encoding="utf-8"))
    )
    splits = split_route_items(load_route_items(DATASET), seed=pinned.seed)
    current = build_split_manifest(
        splits,
        seed=pinned.seed,
        dataset_sha256=hashlib.sha256(DATASET.read_bytes()).hexdigest(),
    )
    assert current == pinned, (
        "TR-RouteBench v1 split changed. Re-pin only together with a new dataset version "
        "and before the test split is frozen (Sert Kapı 7)."
    )
    assert current.counts == previous.counts
    assert current.membership_sha256 == previous.membership_sha256
