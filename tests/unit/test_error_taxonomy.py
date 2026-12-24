"""Sampling and counting of wrong answers for the error taxonomy (Faz 3.2)."""

import csv
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from scripts.error_taxonomy import (
    CODES,
    SHEET_COLUMNS,
    WrongAnswer,
    draw,
    read_codes,
    tally,
    write_sheet,
)


def _wrong(package: str, number: int, tier: str = "small", group: str | None = None) -> WrongAnswer:
    return WrongAnswer(
        item_id=f"{package}-{number}",
        tier=tier,
        package=package,
        component=group or f"{package}-{number}",
        prompt="soru",
        gold="altın",
        answer="=yanıt",
        tool_calls="",
        cut=False,
    )


def _pool() -> list[WrongAnswer]:
    sizes = {"numeric": 60, "extraction": 30, "agent": 5}
    return [_wrong(p, i) for p, n in sizes.items() for i in range(n)]


def test_draw_is_even_over_packages_and_repeatable() -> None:
    chosen = draw(_pool(), 25, seed=7)
    assert Counter(w.package for w in chosen) == {"agent": 5, "extraction": 10, "numeric": 10}
    assert chosen == draw(list(reversed(_pool())), 25, seed=7)
    assert chosen != draw(_pool(), 25, seed=8)


def test_one_question_family_gives_one_example() -> None:
    pool = [_wrong("numeric", i, tier, "same") for i in range(9) for tier in ("small", "large")]
    assert len(draw([*pool, _wrong("numeric", 99)], 2, seed=1)) == 2
    with pytest.raises(ValueError, match="independent"):
        draw(pool, 2, seed=1)


def test_the_sheet_hides_the_model_and_marks_cut_answers(tmp_path: Path) -> None:
    cut = replace(_wrong("numeric", 1, tier="large"), cut=True)
    write_sheet([cut, _wrong("agent", 2, tier="medium")], tmp_path / "s")
    text = (tmp_path / "s" / "sheet.csv").read_text(encoding="utf-8-sig")
    assert "large" not in text and "medium" not in text and "numeric-1" not in text
    rows = list(csv.DictReader(text.splitlines()))
    assert list(rows[0]) == list(SHEET_COLUMNS)
    assert [row["kod"] for row in rows] == ["kesik", ""]
    assert rows[0]["yanit"] == "'=yanıt"  # a spreadsheet must not run it as a formula
    key = (tmp_path / "s" / "sheet_key.csv").read_text(encoding="utf-8-sig")
    assert "large" in key and "numeric-1" in key
    with pytest.raises(FileExistsError):
        write_sheet([cut], tmp_path / "s")


def _filled(path: Path, codes: list[str]) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["no", "kod"])
        writer.writerows([i + 1, code] for i, code in enumerate(codes))
    return path


def test_codes_are_checked(tmp_path: Path) -> None:
    assert read_codes(_filled(tmp_path / "a.csv", ["sayi", " Altin "])) == {1: "sayi", 2: "altin"}
    for bad in ("", "bilmiyorum"):
        with pytest.raises(ValueError, match="2"):
            read_codes(_filled(tmp_path / "b.csv", ["sayi", bad]))


def test_tally_weights_each_package_by_its_wrong_answers() -> None:
    """2 of 90 numeric errors and 2 of 10 agent errors were read: the shares must say 90:10."""
    packages = {1: "numeric", 2: "numeric", 3: "agent", 4: "agent"}
    codes = {1: "sayi", 2: "altin", 3: "arac", 4: "arac"}
    result = tally(codes, packages, {"numeric": 90, "agent": 10})
    assert result["weighted_share"] == pytest.approx({"sayi": 0.45, "altin": 0.45, "arac": 0.10})
    assert result["measurement_share"] == pytest.approx(0.45)
    assert result["counts"]["numeric"] == {"sayi": 1, "altin": 1}
    with pytest.raises(ValueError, match="every"):
        tally({1: "sayi"}, packages, {"numeric": 90, "agent": 10})


def test_the_code_book_and_the_script_name_the_same_codes() -> None:
    book = Path("docs/hata-taksonomisi.md").read_text(encoding="utf-8")
    listed = [line.split("`")[1] for line in book.splitlines() if line.startswith("| `")]
    assert listed == list(CODES)
