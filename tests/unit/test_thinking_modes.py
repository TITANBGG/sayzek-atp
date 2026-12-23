"""Tests for the stage 04 thinking-mode experiment (`scripts/thinking_modes.py`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from sayzek.sim import RouteItem
from sayzek.sim.b0_b1 import resolve_output_key
from sayzek.store import OutputRecord

_ROOT = Path(__file__).resolve().parents[2]
_MODELS = _ROOT / "configs/models.yaml"
_CONFIGS = {
    "current": _ROOT / "configs/experiments/routebench-v1-draft4-trainval-think.yaml",
    "flipped": _ROOT / "configs/experiments/routebench-v1-draft4-numfix2-thinking-flip.yaml",
}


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


def test_prepare_writes_the_comparison_questions_on_their_own(tmp_path: Path) -> None:
    """They have no score yet; their answers are collected in a separate experiment."""
    from scripts.thinking_modes import main

    train = [_item("comparison", n) for n in range(20)] + [_item("numeric", 1)]
    val = [_item("comparison", n) for n in range(20, 40)] + [_item("numeric", 2)]
    _write_ids(tmp_path / "items", "train", train)
    _write_ids(tmp_path / "items", "validation", val)

    assert main([*_prepare_args(tmp_path, [*train, *val]), "--comparison"]) == 0

    lines = (tmp_path / "ordered.jsonl").read_text(encoding="utf-8").splitlines()
    ids = [RouteItem.model_validate_json(line).item_id for line in lines]
    assert set(ids[:20]) == {f"com-{n:02d}" for n in range(20, 40)}
    assert set(ids[20:]) == {f"com-{n:02d}" for n in range(20)}
    assert ids[:20] != sorted(ids[:20])


def test_comparison_config_differs_only_in_its_questions() -> None:
    from sayzek.config import load_yaml_config

    main_run = load_yaml_config(_CONFIGS["flipped"])
    comparison = load_yaml_config(
        _ROOT / "configs/experiments/routebench-v1-draft4-numfix2-thinking-flip-comparison.yaml"
    )
    changed = {key for key in main_run if main_run[key] != comparison[key]}
    assert main_run.keys() == comparison.keys()
    assert changed == {"experiment_id", "data_version", "data_path"}


def test_longer_comparison_config_raises_only_the_limit_of_large() -> None:
    from sayzek.config import load_yaml_config

    base = "configs/experiments/routebench-v1-draft4-numfix2-thinking-flip-comparison"
    first, longer = (load_yaml_config(_ROOT / f"{base}{end}.yaml") for end in ("", "-1024"))
    assert longer.pop("experiment_id") == f"{first.pop('experiment_id')}-1024"
    assert first["tier_sampling_params"]["large"].pop("max_tokens") == 256
    assert longer["tier_sampling_params"]["large"].pop("max_tokens") == 1024
    assert longer == first


def test_three_answers_of_small_with_thinking_are_asked_like_the_first() -> None:
    from sayzek.config import load_yaml_config

    first = load_yaml_config(_CONFIGS["flipped"])
    more = load_yaml_config(
        _ROOT / "configs/experiments/routebench-v1-draft4-numfix2-thinking-small-r3.yaml"
    )
    # All 1,750 questions: the comparison package needs labels as well.
    assert more["data_path"] == "data/routebench/train_val_1750_v1_draft4_numfix2.jsonl"
    assert (first["collect"].pop("repeats"), more["collect"].pop("repeats")) == (1, 3)
    for settings in (first, more):
        del settings["collect"]["per_item_token_cap"]  # follows the repeats
    changed = {key for key in first if first[key] != more[key]}
    assert first.keys() == more.keys()
    assert changed == {"experiment_id", "data_version", "data_path"}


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

    default_body = load_runtime_config(
        gateway_yaml=Path("no-gateway.yaml"), models_yaml=_MODELS
    ).default_body

    def modes(name: str) -> dict[str, tuple[bool, int]]:
        path = _CONFIGS[name]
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
            for tier, pricing in load_tier_pricing(_MODELS).items()
        }
        assert {(b["temperature"], b["top_p"]) for b in bodies.values()} == {(0.7, 0.95)}
        return {
            tier: (body["chat_template_kwargs"]["enable_thinking"], body["max_tokens"])
            for tier, body in bodies.items()
        }

    off, on = (False, 256), (True, 4096)
    current = modes("current")
    assert current == {"small": off, "medium": off, "large": on}
    flipped = modes("flipped")
    assert flipped == {"small": on, "medium": on, "large": off}


def _put(store: Path, config: str, item: RouteItem, tier: str, repeat: int, **fields: Any) -> None:
    from scripts.faz1_val_analysis import build_store_context

    ctx = build_store_context(_CONFIGS[config], _MODELS, store)
    keys = {**ctx.lookup_kwargs(), "tier_sampling_params": ctx.tier_sampling_params.get(tier)}
    revision = ctx.tiers[tier].revision
    record: dict[str, Any] = {
        "content_hash": resolve_output_key(
            item=item, tier=ctx.tiers[tier], model_revision=revision, repeat_idx=repeat, **keys
        ),
        "item_id": item.item_id,
        "tier": tier,
        "model_name": ctx.tiers[tier].name,
        "model_revision": revision,
        "sampling_params_json": "{}",
        "repeat_idx": repeat,
        "response_text": item.gold_answer,
        "tokens_in": 100,
        "tokens_out": 10,
        "latency_ms": 100.0,
        "finish_reason": "stop",
    }
    ctx.store.put(OutputRecord.model_validate(record | fields))


def _analysis_args(tmp_path: Path) -> list[str]:
    """Six questions with stored answers of the small and large tier in both thinking modes."""
    val = [_item("numeric", 2), _item("numeric", 3), _item("extraction", 6)]
    train = [_item("numeric", 4), _item("numeric", 5), _item("extraction", 8)]
    for item in [*val, *train]:
        numeric = item.package == "numeric"
        for repeat in range(3):
            # Small, thinking off: numbers are right in one of the three repeats.
            text = "99" if numeric and repeat else item.gold_answer
            _put(tmp_path / "old", "current", item, "small", repeat, response_text=text)
            # Large, thinking on: every number is right, the train extraction is empty.
            cut = {"response_text": "", "finish_reason": "length"} if item in train[2:] else {}
            _put(tmp_path / "old", "current", item, "large", repeat, tokens_out=500, **cut)
        # Small, thinking on: one wrong number.
        text = "99" if item == train[1] else item.gold_answer
        fields = {"response_text": text, "tokens_out": 1000, "latency_ms": 7000.0}
        _put(tmp_path / "new", "flipped", item, "small", 0, **fields)
        # Large, thinking off: the right number is there, but it is not the final one.
        text = f"Sonuç {item.gold_answer}, sağlaması 99" if numeric else item.gold_answer
        _put(tmp_path / "new", "flipped", item, "large", 0, response_text=text)
    _write_ids(tmp_path / "items", "train", train)
    _write_ids(tmp_path / "items", "validation", val)
    data = tmp_path / "data.jsonl"
    rows = [*train, *val, _item("comparison", 90)]
    _write_ids(tmp_path / "items", "train", [*train, rows[-1]])
    data.write_text("".join(it.model_dump_json() + "\n" for it in rows), encoding="utf-8")
    options = {
        "--data": data,
        "--release-items-dir": tmp_path / "items",
        "--models": _MODELS,
        "--config": _CONFIGS["current"],
        "--store": tmp_path / "old",
        "--flip-config": _CONFIGS["flipped"],
        "--flip-store": tmp_path / "new",
        "--tiers": "small,large",
        "--out": tmp_path / "analysis.json",
    }
    return ["analyze", *(str(part) for pair in options.items() for part in pair)]


def test_analyze_compares_all_arms_on_the_same_weighted_questions(tmp_path: Path) -> None:
    from scripts.thinking_modes import main

    assert main(_analysis_args(tmp_path)) == 0
    result = json.loads((tmp_path / "analysis.json").read_text(encoding="utf-8"))

    assert result["n_questions"] == {"pooled": 6, "val": 3, "train": 3}
    assert result["missing"] == {"small/off": 0, "small/on": 0, "large/off": 0, "large/on": 0}
    # Numeric weighs 200/450 and extraction 250/450, whatever the number of questions.
    scores = {arm: rows["pooled"]["score"] for arm, rows in result["arms"].items()}
    assert scores == pytest.approx(
        {
            "small/off": (200 * 100 / 3 + 250 * 100) / 450,
            "small/on": (200 * 75 + 250 * 100) / 450,
            "large/off": (200 * 0 + 250 * 100) / 450,
            "large/on": (200 * 100 + 250 * 50) / 450,
        }
    )
    assert result["arms"]["small/on"]["pooled"]["packages"] == {"extraction": 100, "numeric": 75}
    primary = result["contrasts"]["small/on - large/on"]
    assert {name: row["diff"] for name, row in primary.items()} == pytest.approx(
        {"pooled": 50 / 3, "val": 0.0, "train": 100 / 3}
    )
    assert primary["pooled"]["packages"] == {"extraction": 50, "numeric": -25}
    assert primary["pooled"]["ci_low"] <= 50 / 3 <= primary["pooled"]["ci_high"]
    assert primary["pooled"]["n_clusters"] == 4
    assert set(result["contrasts"]) == {
        "small/on - large/on",
        "small/on - small/off",
        "large/on - large/off",
        "large/off - small/off",
    }


def test_every_contrast_is_repeated_without_cut_off_answers(tmp_path: Path) -> None:
    from scripts.thinking_modes import main

    assert main(_analysis_args(tmp_path)) == 0
    result = json.loads((tmp_path / "analysis.json").read_text(encoding="utf-8"))
    every, whole = result["contrasts"], result["untruncated_contrasts"]
    assert set(whole) == set(every)
    # The large tier has no whole answer to the train extraction: that question leaves both arms.
    row = whole["small/on - large/on"]["pooled"]
    assert (every["small/on - large/on"]["pooled"]["n_questions"], row["n_questions"]) == (6, 5)
    assert row["packages"] == {"extraction": 0, "numeric": -25}
    assert row["diff"] == pytest.approx(-25 * 200 / 450)
    # No answer of these two arms was cut off, so nothing changes.
    assert whole["large/off - small/off"] == every["large/off - small/off"]
    # The reading rules still look at all answers.
    main_row = every["small/on - large/on"]["pooled"]
    assert result["primary"]["reading"] == reading_of(main_row, result["primary"]["cost_ratio"])


def reading_of(row: dict[str, Any], cost_ratio: float) -> str:
    from scripts.thinking_modes import reading

    return reading(row["ci_low"], row["ci_high"], cost_ratio)


def test_a_question_keeps_the_answers_that_were_not_cut_off() -> None:
    from scripts.thinking_modes import answer_scores

    def answer(text: str, reason: str) -> OutputRecord:
        return OutputRecord.model_construct(
            response_text=text, tool_calls_json=None, finish_reason=reason
        )

    one, two = _item("numeric", 7), _item("numeric", 8)
    answers = {
        one.item_id: [answer("7", "stop"), answer("9", "stop"), answer("", "length")],
        two.item_id: [answer("", "length")],
    }
    assert answer_scores([one, two], answers) == pytest.approx(
        {one.item_id: 100 / 3, two.item_id: 0.0}
    )
    assert answer_scores([one, two], answers, untruncated=True) == {one.item_id: 50.0}


def test_analyze_reports_cost_latency_and_answer_problems(tmp_path: Path) -> None:
    from scripts.thinking_modes import main

    assert main(_analysis_args(tmp_path)) == 0
    result = json.loads((tmp_path / "analysis.json").read_text(encoding="utf-8"))

    arms = {name: rows["pooled"] for name, rows in result["arms"].items()}
    small_on, large_on = 0.0000378 + 0.001285, 0.0005293 + 0.0083175
    assert arms["small/on"]["cost_cr"] == pytest.approx(small_on)
    assert arms["large/on"]["cost_cr"] == pytest.approx(large_on)
    assert arms["small/on"]["latency_ms"] == {"p50": 7000.0, "p95": 7000.0}
    assert (arms["large/on"]["n_answers"], arms["small/on"]["n_answers"]) == (18, 6)
    assert (arms["large/on"]["empty"], arms["large/on"]["truncated"]) == (3, 3)
    assert (arms["small/on"]["empty"], arms["small/on"]["truncated"]) == (0, 0)
    # The right number stands in every answer of the large tier without thinking.
    assert arms["large/off"]["packages"]["numeric"] == 0
    assert arms["large/off"]["format_upper_bound"] == {"numeric": 100}
    assert result["primary"]["cost_ratio"] == pytest.approx(small_on / large_on)


def test_analyze_drops_a_question_that_one_arm_did_not_answer(tmp_path: Path) -> None:
    from scripts.thinking_modes import main

    args = _analysis_args(tmp_path)
    for path in (tmp_path / "new").rglob("*.parquet"):
        import pyarrow.parquet as pq

        row = pq.read_table(path).to_pylist()[0]
        if (row["item_id"], row["tier"]) == ("num-05", "small"):
            path.unlink()
    assert main(args) == 0
    result = json.loads((tmp_path / "analysis.json").read_text(encoding="utf-8"))
    assert result["n_questions"] == {"pooled": 5, "val": 3, "train": 2}
    assert result["missing"] == {"small/off": 0, "small/on": 1, "large/off": 0, "large/on": 0}
    assert result["arms"]["small/on"]["pooled"]["packages"]["numeric"] == 100
    assert result["arms"]["large/on"]["pooled"]["n_answers"] == 15


def test_format_upper_bound_accepts_a_gold_label_anywhere_in_the_answer() -> None:
    from scripts.thinking_modes import format_upper_bound

    item = _item("numeric", 1).model_copy(
        update={"scorer_type": "label", "gold_answer": "Kısmen Uygun"}
    )
    assert format_upper_bound(item, "Etiket: KISMEN UYGUN, çünkü süre aşılmış.") == 100
    assert format_upper_bound(item, "Uygun") == 0


@pytest.mark.parametrize(
    ("ci_low", "ci_high", "cost_ratio", "expected"),
    [
        (-3.0, 5.0, 0.6, "small_on_within_margin_and_cheaper"),
        (-3.0, 5.0, 0.61, "small_on_within_margin_not_cheaper"),
        (-3.1, 5.0, 0.2, "inconclusive"),
        (-9.0, -3.0, 0.2, "inconclusive"),
        (-9.0, -3.1, 0.2, "large_better_beyond_thinking"),
    ],
)
def test_reading_follows_the_rules_fixed_before_collection(
    ci_low: float, ci_high: float, cost_ratio: float, expected: str
) -> None:
    from scripts.thinking_modes import reading

    assert reading(ci_low, ci_high, cost_ratio) == expected
