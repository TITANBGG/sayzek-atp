"""Sheet for the human decision on the test golds that the blind reading did not confirm.

Each row shows the question, the gold and the reader's answer with its reason; the person decides.
The sheet holds test golds, so it is written under `runs/`, outside Git. Only counts are logged.
Rules: docs/superpowers/specs/2026-12-28-test-gold-audit-design.md
"""

from __future__ import annotations

import argparse
import logging
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from scripts.comparison_fixes import read_fixes
from scripts.gold_scenarios import _read_csv, _read_jsonl

logger = logging.getLogger(__name__)

HEADERS: tuple[str, ...] = (
    "No",
    "Paket",
    "Soru",
    "Şu anki altın",
    "Önerilen cevap",
    "Gerekçe",
    "Kararın",
    "Doğrusu (gerekirse)",
    "Notun",
)
WIDTHS: tuple[int, ...] = (6, 14, 80, 40, 40, 40, 16, 30, 30)
DECISIONS = ("altın doğru", "öneri doğru", "ikisi de olur", "hiçbiri")
SECOND_LOOKS = ("numeric", "numeric_tolerans", "classification", "agent")


def review_rows(folder: Path, questions: Mapping[str, Mapping[str, Any]]) -> list[tuple[str, ...]]:
    """Every gold that differs from all frozen answers, then the faulty comparison golds."""
    rows: list[tuple[str, ...]] = []
    for name in SECOND_LOOKS:
        package = name.partition("_")[0]
        audits = {row["item_id"]: row for row in _read_jsonl(folder / f"denetim_{package}.jsonl")}
        for look in _read_csv(folder / f"ikinci_bakis_{name}.csv"):
            audit = audits[look["item_id"]]
            answer = look["dogru_cevap"] or " || ".join(
                [audit["reading"], *audit["other_readings"]]
            )
            prompt = str(questions[look["item_id"]]["prompt"])
            rows.append((package, prompt, str(audit["gold"]), answer, look["gerekce"]))
    notes = {row["item_id"]: row["not"] for row in _read_csv(folder / "kararlar_comparison.csv")}
    for fix in read_fixes(folder / "oneriler_comparison.csv"):
        if fix.action == "altin":
            prompt = str(questions[fix.item_id]["prompt"])
            rows.append(("comparison", prompt, fix.old, fix.new, notes[fix.item_id]))
    return rows


def write_sheet(rows: Sequence[tuple[str, ...]], out: Path) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None  # a new workbook has one sheet  # noqa: S101
    sheet.title = "Kararlar"
    sheet.append(HEADERS)
    for number, row in enumerate(rows, start=1):
        sheet.append([number, *row, "", "", ""])
    for cells in sheet.iter_rows():
        for cell in cells:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if isinstance(cell.value, str):
                cell.data_type = "s"  # an answer that starts with `=` or `-` stays text
    for number, width in enumerate(WIDTHS, start=1):
        sheet.cell(1, number).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(number)].width = width
    choice = DataValidation(type="list", formula1=f'"{",".join(DECISIONS)}"', allow_blank=True)
    sheet.add_data_validation(choice)
    choice.add(f"G2:G{len(rows) + 1}")
    for (cell,) in sheet[f"G2:G{len(rows) + 1}"]:
        cell.fill = PatternFill("solid", fgColor="FFF2CC")
    sheet.freeze_panes = "A2"
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        msg = f"{out} exists and may hold decisions"
        raise FileExistsError(msg)
    book.save(out)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--parent", type=Path, default=Path("data/routebench/v1_draft4.jsonl"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    questions = {row["item_id"]: row for row in _read_jsonl(args.parent)}
    rows = review_rows(args.audit_dir, questions)
    write_sheet(rows, args.out)
    logger.info("%d golds to decide: %s", len(rows), dict(Counter(row[0] for row in rows)))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
