"""Tests for `scripts/derive_trainval_inputs.py`, judged by the scripts that read its output."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from sayzek.sim import RouteItem


def _item(item_id: str, gold: str = "1") -> dict[str, Any]:
    return RouteItem(
        item_id=item_id,
        package="numeric",
        prompt=f"{item_id} kaç eder?",
        gold_answer=gold,
        scorer_type="numeric",
        template_id=f"tpl-{item_id}",
        source_group_id=f"grp-{item_id}",
    ).model_dump(mode="json")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


TRAIN = ["num-01", "num-02", "num-03"]
VAL = ["num-04", "num-05"]


def _arguments(tmp_path: Path, data: list[dict[str, Any]]) -> list[str]:
    """Write a parent version of five questions and one derived data file."""
    parent = tmp_path / "parent"
    _write_jsonl(parent / "items/train.jsonl", [_item(i) for i in TRAIN])
    _write_jsonl(parent / "items/validation.jsonl", [_item(i) for i in VAL])
    membership = {"train": _sha("\n".join(TRAIN)), "val": _sha("\n".join(VAL)), "test": "f" * 64}
    (parent / "split.json").write_text(json.dumps({"seed": 42, "membership_sha256": membership}))
    vectors = [
        {"item_id": i, "prompt_sha256": _sha(_item(i)["prompt"]), "model": "e", "embedding": [n]}
        for n, i in enumerate([*TRAIN, *VAL])
    ]
    _write_jsonl(parent / "embeddings.jsonl", vectors)
    cache = {"model": "e", "complete": True, "items_embedded": 5, "total_tokens": 99}
    (parent / "embedding_manifest.json").write_text(json.dumps(cache))
    decisions = {"num-04": ["small", 0.9], "num-05": ["large", 0.1]}
    (parent / "finalist.json").write_text(json.dumps({"id": 26, "cr": 1, "decisions": decisions}))
    _write_jsonl(tmp_path / "data.jsonl", data)
    options = {
        "--data": tmp_path / "data.jsonl",
        "--release-items-dir": parent / "items",
        "--split-manifest": parent / "split.json",
        "--embeddings": parent / "embeddings.jsonl",
        "--embedding-manifest": parent / "embedding_manifest.json",
        "--finalist": parent / "finalist.json",
        "--manifest-out": tmp_path / "split_new.json",
        "--out-dir": tmp_path / "out",
    }
    return [str(part) for pair in options.items() for part in pair]


def test_the_analysis_scripts_accept_the_derived_inputs(tmp_path: Path) -> None:
    from scripts.derive_trainval_inputs import main
    from scripts.faz1_val_analysis import load_embedding_cache, load_trainval_items

    # One train and one validation question left; one gold answer changed.
    kept = [_item("num-05"), _item("num-01"), _item("num-03", gold="7")]
    assert main(_arguments(tmp_path, kept)) == 0

    out = tmp_path / "out"
    train, val = load_trainval_items(
        tmp_path / "data.jsonl", out / "items", tmp_path / "split_new.json"
    )
    assert [it.item_id for it in train] == ["num-01", "num-03"]
    assert [it.item_id for it in val] == ["num-05"]
    vectors, manifest = load_embedding_cache(
        out / "embeddings.jsonl", out / "embedding_manifest.json", [*train, *val]
    )
    assert vectors == {"num-01": [0.0], "num-03": [2.0], "num-05": [4.0]}
    assert (manifest["model"], manifest["total_tokens"]) == ("e", 99)
    # The token total stays that of the five cached prompts, so the mean is written next to it.
    assert manifest["mean_tokens"] == pytest.approx(99 / 5)
    released = (out / "items/train.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(released[1])["gold_answer"] == "7"
    # The test split is not part of this version.
    pinned = json.loads((tmp_path / "split_new.json").read_text(encoding="utf-8"))
    assert pinned["counts"] == {"train": 2, "val": 1}
    assert set(pinned["membership_sha256"]) == {"train", "val"}
    assert (
        pinned["data_sha256"] == hashlib.sha256((tmp_path / "data.jsonl").read_bytes()).hexdigest()
    )
    # Old scores of the saved decisions would be wrong for this version, so only decisions stay.
    finalist = json.loads((out / "finalist.json").read_text(encoding="utf-8"))
    assert finalist == {"id": 26, "decisions": {"num-05": ["large", 0.1]}}


@pytest.mark.parametrize(
    ("changed", "message"),
    [
        ([_item("num-01"), _item("num-05"), _item("num-99")], "num-99"),
        ([_item("num-01"), _item("num-05"), _item("num-05")], "twice"),
        ([_item("num-01") | {"prompt": "başka soru"}, _item("num-05")], "num-01"),
    ],
)
def test_a_question_that_does_not_match_the_parent_stops_everything(
    tmp_path: Path, changed: list[dict[str, Any]], message: str
) -> None:
    from scripts.derive_trainval_inputs import main

    with pytest.raises(ValueError, match=message):
        main(_arguments(tmp_path, changed))
    assert not (tmp_path / "out").exists()
    assert not (tmp_path / "split_new.json").exists()


def test_an_unpinned_parent_membership_is_rejected(tmp_path: Path) -> None:
    from scripts.derive_trainval_inputs import main

    args = _arguments(tmp_path, [_item("num-01"), _item("num-05")])
    _write_jsonl(tmp_path / "parent/items/train.jsonl", [_item(i) for i in TRAIN[:2]])
    with pytest.raises(ValueError, match="train membership"):
        main(args)
