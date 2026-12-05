"""Unit and data-integrity tests for the 50-item train-only oracle smoke subset."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from sayzek.sim import RouteItem, split_route_items
from sayzek.sim.b0_b1 import load_route_items
from sayzek.sim.splits import build_split_manifest

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_PATH = REPO_ROOT / "data/routebench/v1_draft2.jsonl"
MANIFEST_PATH = REPO_ROOT / "data/routebench/split_manifest_v1_draft2.json"
SMOKE_PATH = REPO_ROOT / "data/routebench/smoke_train_50_v1_draft2.jsonl"


def _make_item(
    item_id: str,
    *,
    package: str,
    template_id: str,
    source_group_id: str,
) -> RouteItem:
    return RouteItem(
        item_id=item_id,
        package=package,
        prompt=f"Soru metni {item_id}",
        gold_answer="42",
        scorer_type="numeric",
        template_id=template_id,
        source_group_id=source_group_id,
    )


def test_select_stratified_train_subset_is_deterministic_and_balanced() -> None:
    """select_stratified_train_subset picks exact per_package items deterministically."""
    from scripts.build_oracle_smoke_subset import select_stratified_train_subset

    items = [
        _make_item(
            f"{pkg}-{i:02d}",
            package=pkg,
            template_id=f"tpl-{pkg}-{i:02d}",
            source_group_id=f"grp-{pkg}-{i:02d}",
        )
        for pkg in ("numeric", "extraction", "agent")
        for i in range(6)
    ]
    sub1 = select_stratified_train_subset(items, per_package=3, seed=42)
    sub2 = select_stratified_train_subset(list(reversed(items)), per_package=3, seed=42)
    assert [it.item_id for it in sub1] == [it.item_id for it in sub2]
    assert Counter(it.package for it in sub1) == {"agent": 3, "extraction": 3, "numeric": 3}

    with pytest.raises(ValueError, match="fewer than"):
        select_stratified_train_subset(items[:4], per_package=5, seed=42)


def test_smoke_subset_file_is_train_only_zero_val_test_overlap() -> None:
    """Committed smoke subset has 50 items (10/pkg), LF line endings, and 0 val/test overlap."""
    from scripts.build_oracle_smoke_subset import build_stratified_train_subset

    assert SMOKE_PATH.exists(), f"Missing generated smoke file: {SMOKE_PATH}"
    raw_bytes = SMOKE_PATH.read_bytes()
    assert b"\r\n" not in raw_bytes, "Smoke subset JSONL must use LF line endings"

    smoke_items = load_route_items(SMOKE_PATH)
    assert len(smoke_items) == 50
    assert Counter(it.package for it in smoke_items) == {
        "agent": 10,
        "classification": 10,
        "comparison": 10,
        "extraction": 10,
        "numeric": 10,
    }

    full_items = load_route_items(DATASET_PATH)
    splits = split_route_items(full_items, seed=42)
    pinned = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    computed = build_split_manifest(splits, seed=42)
    assert pinned["counts"] == computed.counts
    assert pinned["membership_sha256"] == computed.membership_sha256

    train_ids = {it.item_id for it in splits.train}
    val_test_items = [*splits.val, *splits.test]
    val_test_ids = {it.item_id for it in val_test_items}
    val_test_templates = {it.template_id for it in val_test_items}
    val_test_groups = {it.source_group_id for it in val_test_items}

    smoke_ids = {it.item_id for it in smoke_items}
    smoke_templates = {it.template_id for it in smoke_items}
    smoke_groups = {it.source_group_id for it in smoke_items}

    assert smoke_ids <= train_ids
    assert smoke_ids.isdisjoint(val_test_ids)
    assert smoke_templates.isdisjoint(val_test_templates)
    assert smoke_groups.isdisjoint(val_test_groups)

    rebuilt = build_stratified_train_subset(
        DATASET_PATH,
        MANIFEST_PATH,
        per_package=10,
        seed=42,
    )
    assert [it.item_id for it in rebuilt] == [it.item_id for it in smoke_items]
