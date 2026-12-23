"""Tests for the proposed comparison rubric lines and golds."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from scripts.comparison_audit import ComparisonAudit, audit_question
from scripts.comparison_fixes import (
    Fix,
    check_fixes,
    corrected_gold,
    corrected_rubric,
    main,
    read_fixes,
)

from sayzek.sim.b0_b1 import RouteItem

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs/reports/olcumler/2026-12-23-1.2-altin-kontrolu"


def _item(item_id: str, n_lines: int, gold: str = "- A") -> RouteItem:
    return RouteItem.model_validate(
        {
            "item_id": item_id,
            "package": "comparison",
            "prompt": "[Kaynak 1 — A] Metin.\nSoru: Hangisi daha ucuz?",
            "gold_answer": gold,
            "scorer_type": "rubric",
            "template_id": "t",
            "source_group_id": item_id,
            "difficulty": "easy",
            "rubric": [f"Madde {n}" for n in range(1, n_lines + 1)],
        }
    )


def _record(codes: str, gold: str = "dogru", *, no_result: str = "") -> ComparisonAudit:
    decision = {
        "item_id": "q1",
        "altin": gold,
        "maddeler": codes,
        "sonuc_maddede_yok": no_result,
        "not": "",
    }
    return audit_question(decision, len(codes.replace("*", "")), seen_before=False)


def _replace(line: int, problem: str, old: str | None = None) -> Fix:
    return Fix("q1", "degistir", line, problem, old or f"Madde {line}", f"Düzeltilmiş {line}")


def _add(new: str = "Sonuç A'dır") -> Fix:
    return Fix("q1", "ekle", None, "sonuc_sorulmuyor", "", new)


def _gold(problem: str, old: str = "- A") -> Fix:
    return Fix("q1", "altin", None, problem, old, "- B")


def test_corrected_rubric_counts_replaced_and_added_lines_and_drops_the_rest() -> None:
    fixes = [_add(), _replace(2, "tek_cevap_kabul_ediyor")]

    corrected = corrected_rubric(_item("q1", 4), _record("gtdi"), fixes)

    assert corrected == [
        ("Madde 1", 1),
        ("Düzeltilmiş 2", 1),
        ("Madde 3", 0),
        ("Madde 4", 0),
        ("Sonuç A'dır", 1),
    ]


def test_gold_changes_only_when_a_new_one_is_proposed() -> None:
    assert corrected_gold(_item("q1", 1), [_gold("yanlis_altin")]) == "- B"
    assert corrected_gold(_item("q1", 1), [_add()]) == "- A"


def test_complete_table_is_counted_by_problem() -> None:
    items = {"q1": _item("q1", 3)}
    records = [_record("ggy", "yanlis", no_result="1")]
    fixes = [_add(), _replace(3, "yanlis_madde"), _gold("yanlis_altin")]

    counts = check_fixes(items, records, fixes)

    assert counts["questions"] == {"text": 1, "weights_only": 0, "unchanged": 0}
    assert counts["fixes"] == {"sonuc_sorulmuyor": 1, "yanlis_madde": 1, "yanlis_altin": 1}


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        ("gg", {"text": 0, "weights_only": 0, "unchanged": 1}),
        ("gi", {"text": 0, "weights_only": 1, "unchanged": 0}),
    ],
)
def test_question_without_a_fix_needs_only_weights_or_nothing(
    codes: str, expected: dict[str, int]
) -> None:
    assert check_fixes({"q1": _item("q1", 2)}, [_record(codes)], [])["questions"] == expected


@pytest.mark.parametrize(
    ("record", "message"),
    [
        (_record("gy"), "line 2 of q1"),
        (_record("gg*"), "line 2 of q1"),
        (_record("gg", no_result="1"), "new line for q1"),
        (_record("di"), "new line for q1"),
        (_record("gg", "yanlis"), "gold of q1"),
        (_record("gg", "eksik"), "gold of q1"),
    ],
)
def test_open_problem_without_a_fix_is_refused(record: ComparisonAudit, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        check_fixes({"q1": _item("q1", 2)}, [record], [])


@pytest.mark.parametrize(
    ("record", "fix"),
    [
        (_record("gg"), _replace(1, "yanlis_madde")),  # nothing wrong with this line
        (_record("gt"), _replace(2, "yanlis_madde")),  # contested, not wrong
        (_record("gg"), _add()),  # the result is already asked
        (_record("gg"), _gold("yanlis_altin")),  # the gold is right
    ],
)
def test_fix_without_its_cause_is_refused(record: ComparisonAudit, fix: Fix) -> None:
    with pytest.raises(ValueError, match="q1"):
        check_fixes({"q1": _item("q1", 2)}, [record], [fix])


@pytest.mark.parametrize(
    "fix", [_replace(2, "yanlis_madde", old="Eski sürüm"), _gold("yanlis_altin", old="Eski sürüm")]
)
def test_old_text_must_still_be_the_text_of_the_data(fix: Fix) -> None:
    fixes = [_replace(2, "yanlis_madde"), _gold("yanlis_altin")]
    fixes = [fix if other.action == fix.action else other for other in fixes]

    with pytest.raises(ValueError, match="old text"):
        check_fixes({"q1": _item("q1", 2)}, [_record("gy", "yanlis")], fixes)


def test_a_checkout_with_windows_line_ends_reads_the_same_texts(tmp_path: Path) -> None:
    """Git on Windows turns the line breaks inside a cell into CRLF; the dataset keeps LF."""
    path = tmp_path / "fixes.csv"
    rows = 'item_id,islem,madde_no,sorun,eski,yeni\nq1,altin,,yanlis_altin,"- A\n- B","- A\n- C"\n'
    path.write_bytes(rows.replace("\n", "\r\n").encode())
    assert read_fixes(path) == [Fix("q1", "altin", None, "yanlis_altin", "- A\n- B", "- A\n- C")]


def test_committed_proposals_close_every_open_problem(tmp_path: Path) -> None:
    out = tmp_path / "fixes.json"

    main(
        [
            *("--data", str(ROOT / "data/routebench/train_val_1750_v1_draft4_numfix2.jsonl")),
            *("--audit", str(ROOT / "data/routebench/comparison_audit_v1_draft4_numfix2.jsonl")),
            *("--fixes", str(REPORT / "karsilastirma_oneriler_claude.csv")),
            *("--out", str(out)),
        ]
    )

    counts = json.loads(out.read_text(encoding="utf-8"))
    assert sum(counts["questions"].values()) == 392
    assert counts["questions"]["text"] == 60
    with (REPORT / "karsilastirma_oneriler_claude.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        assert sum(counts["fixes"].values()) == len(list(csv.DictReader(handle)))
