"""Tests for the Google Forms generator (`scripts/rater_forms.py`)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from scripts.independent_negatives import CSV_CATEGORY_CODES
from scripts.rater_forms import CONTROLS, build_forms, main, select_pairs

POOL = Path("data/cachebench/dev_pool_1.jsonl")


def _pool() -> list[dict[str, str]]:
    return [json.loads(line) for line in POOL.read_text("utf-8").split("\n") if line.strip()]


def test_forms_hold_the_planned_mix_without_two_pairs_of_one_family() -> None:
    forms = select_pairs(_pool(), seed=42)
    assert [len(form) for form in forms] == [40] * 5
    pairs = [pair for form in forms for pair in form]
    assert len({pair["pair_id"] for pair in pairs}) == 200
    mix = Counter(pair["category"] for pair in pairs)
    assert (mix.pop("paraphrase"), mix.pop("ascii_mixed")) == (90, 10)
    assert set(mix.values()) == {10}
    assert len(mix) == 10
    for form in forms:
        assert len({pair["template_id"] for pair in form}) == 40
    assert forms == select_pairs(_pool(), seed=42)


def test_a_pool_that_cannot_fill_the_plan_is_refused() -> None:
    with pytest.raises(ValueError, match="cannot fill"):
        select_pairs(_pool()[:100], seed=42)


def test_controls_are_spread_and_only_the_key_knows_them() -> None:
    shown, key = build_forms(select_pairs(_pool(), seed=42))
    assert len(CONTROLS) == 4
    for number, questions in enumerate(shown, start=1):
        assert len(questions) == 44
        assert all(set(question) == {"a", "b"} for question in questions)
        rows = [row for row in key if row["form"] == number]
        assert [row["question"] for row in rows] == list(range(1, 45))
        controls = [row["question"] for row in rows if row["control"]]
        assert len(controls) == 4
        assert min(b - a for a, b in zip(controls, controls[1:], strict=False)) >= 8


def test_script_holds_the_questions_but_no_labels(tmp_path: Path) -> None:
    out = tmp_path / "forms"
    assert main(["--pool", str(POOL), "--out-dir", str(out)]) == 0
    script = (out / "formlar.gs.txt").read_text("utf-8")
    assert "__" not in script
    for word in ("hard_negative", "positive", "pair_id", "cdp1-", "control"):
        assert word not in script
    assert all(f"'{code}'" in script for code in CSV_CATEGORY_CODES)
    key = [json.loads(line) for line in (out / "blind_key.jsonl").read_text("utf-8").splitlines()]
    assert len(key) == 220
    with pytest.raises(FileExistsError):
        main(["--pool", str(POOL), "--out-dir", str(out)])
