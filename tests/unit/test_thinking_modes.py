"""Tests for the stage 04 thinking-mode experiment (`scripts/thinking_modes.py`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sayzek.sim import RouteItem


def _item(package: str, number: int) -> RouteItem:
    scorer = {"numeric": "numeric", "extraction": "em_f1", "comparison": "rubric"}[package]
    return RouteItem.model_validate(
        {
            "item_id": f"{package[:3]}-{number:02d}",
            "package": package,
            "prompt": f"{package} sorusu {number}",
            "gold_answer": str(number),
            "scorer_type": scorer,
            "template_id": f"{package}-{number // 2}",
            "source_group_id": f"{package}-{number // 2}",
        }
    )


def _write_ids(items_dir: Path, name: str, items: list[RouteItem]) -> None:
    items_dir.mkdir(parents=True, exist_ok=True)
    rows = "".join(json.dumps({"item_id": it.item_id}) + "\n" for it in items)
    (items_dir / f"{name}.jsonl").write_text(rows, encoding="utf-8")


def _prepare_args(tmp_path: Path, items: list[RouteItem], out: str = "ordered.jsonl") -> list[str]:
    data = tmp_path / "data.jsonl"
    data.write_text("".join(it.model_dump_json() + "\n" for it in items), encoding="utf-8")
    args = ["prepare", "--data", str(data), "--release-items-dir", str(tmp_path / "items")]
    return [*args, "--out", str(tmp_path / out)]


def test_prepare_puts_shuffled_validation_first_and_drops_comparison(tmp_path: Path) -> None:
    from scripts.thinking_modes import main

    train = [_item("numeric", n) for n in range(20)] + [_item("comparison", 90)]
    val = [_item("extraction", n) for n in range(20)] + [_item("comparison", 91)]
    # The release still lists a question that has left the dataset; that is allowed.
    _write_ids(tmp_path / "items", "train", [*train, _item("numeric", 77)])
    _write_ids(tmp_path / "items", "validation", val)

    assert main(_prepare_args(tmp_path, [*train, *val])) == 0

    lines = (tmp_path / "ordered.jsonl").read_text(encoding="utf-8").splitlines()
    ordered = [RouteItem.model_validate_json(line) for line in lines]
    ids = [it.item_id for it in ordered]
    assert set(ids[:20]) == {f"ext-{n:02d}" for n in range(20)}
    assert set(ids[20:]) == {f"num-{n:02d}" for n in range(20)}
    assert ids[:20] != sorted(ids[:20])
    assert ids[20:] != sorted(ids[20:])
    assert {it.item_id: it for it in ordered} == {
        it.item_id: it for it in [*train, *val] if it.package != "comparison"
    }
    # The same input gives the same order, whatever the order of the data file.
    assert main(_prepare_args(tmp_path, [*val, *reversed(train)], "again.jsonl")) == 0
    assert (tmp_path / "again.jsonl").read_bytes() == (tmp_path / "ordered.jsonl").read_bytes()


def test_prepare_rejects_a_question_outside_train_and_validation(tmp_path: Path) -> None:
    from scripts.thinking_modes import main

    _write_ids(tmp_path / "items", "train", [_item("numeric", 1)])
    _write_ids(tmp_path / "items", "validation", [_item("numeric", 2)])
    items = [_item("numeric", n) for n in (1, 2, 3)]
    with pytest.raises(ValueError, match="num-03"):
        main(_prepare_args(tmp_path, items))
    assert not (tmp_path / "ordered.jsonl").exists()


def test_flipped_config_reverses_the_thinking_mode_of_every_tier() -> None:
    from sayzek.config import load_yaml_config
    from sayzek.gateway.app import load_runtime_config
    from sayzek.sim.b0_b1 import (
        build_effective_request_body,
        load_sampling_config,
        load_tier_pricing,
    )

    root = Path(__file__).resolve().parents[2]
    models = root / "configs/models.yaml"
    default_body = load_runtime_config(
        gateway_yaml=Path("no-gateway.yaml"), models_yaml=models
    ).default_body

    def modes(name: str) -> dict[str, tuple[bool, int]]:
        path = root / "configs/experiments" / name
        sampling, per_tier = load_sampling_config(load_yaml_config(path), path)
        bodies = {
            tier: build_effective_request_body(
                item=_item("numeric", 1),
                tier=pricing,
                sampling_params=sampling,
                tier_sampling_params=per_tier.get(tier),
                default_body=default_body,
                seed=42000,
            )
            for tier, pricing in load_tier_pricing(models).items()
        }
        assert {(b["temperature"], b["top_p"]) for b in bodies.values()} == {(0.7, 0.95)}
        return {
            tier: (body["chat_template_kwargs"]["enable_thinking"], body["max_tokens"])
            for tier, body in bodies.items()
        }

    off, on = (False, 256), (True, 4096)
    current = modes("routebench-v1-draft4-trainval-think.yaml")
    assert current == {"small": off, "medium": off, "large": on}
    flipped = modes("routebench-v1-draft4-numfix2-thinking-flip.yaml")
    assert flipped == {"small": on, "medium": on, "large": off}
