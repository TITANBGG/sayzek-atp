"""Tests for the decision sheet of the test gold audit; every question here is invented."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from openpyxl import load_workbook
from scripts.gold_review_sheet import SECOND_LOOKS, main


def _csv(path: Path, header: str, *rows: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows([header.split(","), *rows])


def test_sheet_holds_every_open_gold_once_and_is_never_overwritten(tmp_path: Path) -> None:
    for package in ("numeric", "classification", "agent"):
        audit = {"item_id": package, "gold": "1", "reading": "=2", "other_readings": ["3"]}
        (tmp_path / f"denetim_{package}.jsonl").write_text(json.dumps(audit), encoding="utf-8")
    header = "item_id,karar,dogru_cevap,gerekce"
    for name in SECOND_LOOKS:
        _csv(tmp_path / f"ikinci_bakis_{name}.csv", header)
    _csv(tmp_path / "ikinci_bakis_numeric.csv", header, ["numeric", "yanlis", "2", "neden"])
    _csv(tmp_path / "ikinci_bakis_agent.csv", header, ["agent", "belirsiz", "", "neden"])
    _csv(tmp_path / "kararlar_comparison.csv", "item_id,not", ["cmp", "not"])
    fixes = [
        ["cmp", "altin", "", "yanlis_altin", "eski", "yeni"],
        ["cmp", "ekle", "", "s", "", "m"],
    ]
    _csv(tmp_path / "oneriler_comparison.csv", "item_id,islem,madde_no,sorun,eski,yeni", *fixes)
    parent = tmp_path / "p.jsonl"
    questions = [{"item_id": i, "prompt": f"soru {i}"} for i in ("numeric", "agent", "cmp")]
    parent.write_text("\n".join(map(json.dumps, questions)), encoding="utf-8")

    out = tmp_path / "out" / "karar.xlsx"
    args = ["--audit-dir", str(tmp_path), "--parent", str(parent), "--out", str(out)]
    main(args)
    sheet = load_workbook(out).active
    assert sheet is not None
    rows = [row[1:6] for row in sheet.iter_rows(min_row=2, values_only=True)]
    assert rows == [
        ("numeric", "soru numeric", "1", "2", "neden"),
        ("agent", "soru agent", "1", "=2 || 3", "neden"),
        ("comparison", "soru cmp", "eski", "yeni", "not"),
    ]
    with pytest.raises(FileExistsError):
        main(args)
