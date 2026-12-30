"""Tests for the two-person check of the RQ2 test pairs (`scripts/cache_human_check.py`)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from openpyxl import load_workbook
from scripts import cache_human_check as check

from sayzek.sim.cache_splits import CachePair, load_cache_pairs

TRAPS = [f"trap{i}" for i in range(10)]


def _pair(pair_id: str, category: str) -> CachePair:
    return CachePair(
        pair_id=pair_id,
        category=category,
        label="positive" if category in ("paraphrase", "ascii_mixed") else "hard_negative",
        query_a=f"{pair_id} ilk mesaj",
        query_b=f"{pair_id} ikinci mesaj",
        template_id=pair_id,
        source_group_id=pair_id,
        provenance="llm_taslak",
    )


@pytest.fixture
def pairs() -> list[CachePair]:
    sizes = {"paraphrase": 130, "ascii_mixed": 20, **dict.fromkeys(TRAPS, 15), "trap0": 7}
    return [_pair(f"{c}-{i:03d}", c) for c, n in sizes.items() for i in range(n)]


def test_draws_a_fixed_number_per_category_without_ascii(pairs: list[CachePair]) -> None:
    drawn = check.draw_pairs(pairs, seed=43)
    counts = Counter(p.category for p in drawn)
    assert counts == {"paraphrase": 100, **dict.fromkeys(TRAPS, 10), "trap0": 7}
    assert drawn == check.draw_pairs(list(reversed(pairs)), seed=43)


def test_people_see_the_same_pairs_in_another_order(pairs: list[CachePair]) -> None:
    first, second = (check.shuffled_ids(pairs, r, seed=43) for r in check.RATERS)
    assert first != second
    assert sorted(first) == sorted(second)


def test_drops_a_pair_unless_both_people_agree_with_its_label() -> None:
    pairs = {
        i: _pair(i, c) for i, c in zip("abcde", ["paraphrase"] * 3 + ["trap1"] * 2, strict=True)
    }
    labels = {
        "D1": {"a": "evet", "b": "evet", "c": "emin_degilim", "d": "hayir", "e": "evet"},
        "D2": {"a": "evet", "b": "hayir", "c": "evet", "d": "hayir", "e": "evet"},
    }
    dropped, report = check.score(pairs, labels)
    assert dropped == {"b", "c", "e"}
    assert (report["both_sure"], report["same_answer"]) == (4, 3)
    assert report["kappa"] == pytest.approx(0.5)
    assert report["unsure"] == {"D1": 1, "D2": 0}
    assert report["matches_label"] == {"D1": 3, "D2": 3}
    assert report["dropped_by_category"] == {"paraphrase": 2, "trap1": 1}


def test_refuses_different_pairs() -> None:
    with pytest.raises(ValueError, match="same pairs"):
        check.score({}, {"D1": {"a": "evet"}, "D2": {"b": "evet"}})


def _fill(path: Path, answers: list[str | None]) -> None:
    book = load_workbook(path)
    for row, answer in enumerate(answers, 3):
        book["etiketler"].cell(row=row, column=4, value=answer)
    book.save(path)


def test_sheets_and_score_round_trip(tmp_path: Path, pairs: list[CachePair]) -> None:
    pool = tmp_path / "pool.jsonl"
    pool.write_text("".join(p.model_dump_json(exclude_none=True) + "\n" for p in pairs), "utf-8")
    key, sheets, out = tmp_path / "key.json", tmp_path / "sheets", tmp_path / "checked.jsonl"
    run = ["--pairs", str(pool), "--key", str(key), "--sheet-dir", str(sheets), "--out", str(out)]
    assert check.main(["sheets", *run]) == 0
    assert check.main(["sheets", *run]) == 1

    order = json.loads(key.read_text("utf-8"))
    labels = {p.pair_id: "evet" if p.label == "positive" else "hayir" for p in pairs}
    books = {r: sheets / f"{r}_onbellek_ciftleri.xlsx" for r in check.RATERS}
    sheet = load_workbook(books["D1"])["etiketler"]
    assert sheet["A1"].value == check.QUESTION
    assert sheet["B3"].value == f"{order['D1'][0]} ilk mesaj"
    assert "trap" not in str([c.value for c in sheet[2]])

    _fill(books["D1"], [labels[i] for i in order["D1"]])
    _fill(books["D2"], [labels[i] for i in order["D2"]][:-1])
    assert check.main(["score", *run]) == 1
    assert not out.exists()

    wrong = order["D2"][0]
    flipped = {**labels, wrong: "emin_degilim"}
    _fill(books["D2"], [flipped[i] for i in order["D2"]])
    assert check.main(["score", *run]) == 0
    left = {p.pair_id for p in load_cache_pairs(out)}
    assert left == {p.pair_id for p in pairs} - {wrong}
    report = json.loads(out.with_suffix(".report.json").read_text("utf-8"))
    assert (report["pairs"], report["kappa"], report["pairs_left"]) == (197, 1.0, len(pairs) - 1)
    assert "mesaj" not in json.dumps(report)
