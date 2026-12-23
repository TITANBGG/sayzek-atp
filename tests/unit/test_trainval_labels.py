"""Tests for the oracle labels of train and validation (`scripts/trainval_labels.py`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from sayzek.sim import RouteItem
from sayzek.sim.b0_b1 import resolve_output_key
from sayzek.store import OutputRecord

_ROOT = Path(__file__).resolve().parents[2]
_MODELS = _ROOT / "configs/models.yaml"
_CONFIG = _ROOT / "configs/experiments/routebench-v1-draft4-trainval-think.yaml"


def _item(number: int, package: str = "numeric") -> RouteItem:
    return RouteItem.model_validate(
        {
            "item_id": f"{package[:3]}-{number:02d}",
            "package": package,
            "prompt": f"Soru {number}",
            "gold_answer": str(number),
            "scorer_type": "rubric" if package == "comparison" else "numeric",
            "template_id": f"t-{number}",
            "source_group_id": f"t-{number}",
        }
    )


def _put(store: Path, item: RouteItem, tier: str, repeat: int, text: str) -> None:
    from scripts.faz1_val_analysis import build_store_context

    ctx = build_store_context(_CONFIG, _MODELS, store)
    keys = {**ctx.lookup_kwargs(), "tier_sampling_params": ctx.tier_sampling_params.get(tier)}
    model = ctx.tiers[tier]
    record: dict[str, Any] = {
        "content_hash": resolve_output_key(
            item=item, tier=model, model_revision=model.revision, repeat_idx=repeat, **keys
        ),
        "item_id": item.item_id,
        "tier": tier,
        "model_name": model.name,
        "model_revision": model.revision,
        "sampling_params_json": "{}",
        "repeat_idx": repeat,
        "response_text": text,
        "tokens_in": 100,
        "tokens_out": 10,
        "latency_ms": 100.0,
        "finish_reason": "stop",
    }
    ctx.store.put(OutputRecord.model_validate(record))


def _args(tmp_path: Path, train: list[RouteItem], val: list[RouteItem]) -> list[str]:
    config = yaml.safe_load(_CONFIG.read_text(encoding="utf-8"))
    config["models_config"] = str(_MODELS)
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    items = tmp_path / "items"
    items.mkdir()
    for name, split in (("train", train), ("validation", val)):
        rows = "".join(json.dumps({"item_id": it.item_id}) + "\n" for it in split)
        (items / f"{name}.jsonl").write_text(rows, encoding="utf-8")
    data = "".join(it.model_dump_json() + "\n" for it in [*train, *val])
    (tmp_path / "data.jsonl").write_text(data, encoding="utf-8")
    options = {
        "--config": tmp_path / "config.yaml",
        "--data": tmp_path / "data.jsonl",
        "--release-items-dir": items,
        "--store": tmp_path / "store",
        "--out-dir": tmp_path / "labels",
    }
    return [str(part) for pair in options.items() for part in pair]


def _rows(tmp_path: Path) -> dict[str, dict[str, Any]]:
    lines = (tmp_path / "labels/oracle_labels.jsonl").read_text(encoding="utf-8").splitlines()
    return {row["item_id"]: row for row in map(json.loads, lines)}


def test_label_is_the_cheapest_tier_with_two_right_answers_of_three(tmp_path: Path) -> None:
    from scripts.trainval_labels import main

    easy, hard, lost = _item(1), _item(2), _item(3)
    right = {  # right answers per tier
        easy.item_id: {"small": 2, "medium": 3, "large": 3},
        hard.item_id: {"small": 1, "medium": 2, "large": 0},
        lost.item_id: {"small": 0, "medium": 1, "large": 1},
    }
    for item in (easy, hard, lost):
        for tier, count in right[item.item_id].items():
            for repeat in range(3):
                text = item.gold_answer if repeat < count else "99"
                _put(tmp_path / "store", item, tier, repeat, text)

    assert main(_args(tmp_path, [easy, hard], [lost])) == 0
    labels = {item_id: row["oracle_label"] for item_id, row in _rows(tmp_path).items()}
    assert labels == {
        easy.item_id: "small",
        hard.item_id: "medium",
        lost.item_id: "unsolvable",
    }


def test_comparison_questions_wait_for_the_judge(tmp_path: Path) -> None:
    from scripts.trainval_labels import main

    # Its answers are not needed: the input package of the tables does not hold them.
    question = _item(4, "comparison")
    args = _args(tmp_path, [question], [])
    assert main(args) == 0
    assert _rows(tmp_path)[question.item_id]["status"] == "deferred"

    for tier in ("small", "medium", "large"):
        for repeat in range(3):
            _put(tmp_path / "store", question, tier, repeat, "Metin")
    judged = [
        {"item_id": question.item_id, "tier": tier, "repeat_idx": repeat, "score": score}
        for tier, score in (("small", 60.0), ("medium", 90.0), ("large", 95.0))
        for repeat in range(3)
    ]
    (tmp_path / "judge.json").write_text(json.dumps(judged), encoding="utf-8")
    args[args.index("--out-dir") + 1] = str(tmp_path / "judged")
    assert main([*args, "--score-overrides", str(tmp_path / "judge.json")]) == 0
    row = json.loads((tmp_path / "judged/oracle_labels.jsonl").read_text(encoding="utf-8"))
    assert (row["status"], row["oracle_label"]) == ("labeled", "medium")


def test_question_outside_train_and_validation_is_rejected(tmp_path: Path) -> None:
    from scripts.trainval_labels import main

    args = _args(tmp_path, [_item(1)], [_item(2)])
    with (tmp_path / "data.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(_item(5).model_dump_json() + "\n")
    with pytest.raises(ValueError, match="outside the train/validation release"):
        main(args)
    assert not (tmp_path / "labels").exists()


def test_existing_labels_are_not_overwritten(tmp_path: Path) -> None:
    from scripts.trainval_labels import main

    args = _args(tmp_path, [_item(1)], [_item(2)])
    (tmp_path / "labels").mkdir()
    with pytest.raises(FileExistsError):
        main(args)
