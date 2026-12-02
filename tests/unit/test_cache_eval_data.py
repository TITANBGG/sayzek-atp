"""Integrity tests for the committed Faz 0.12 evaluator data (no analyzer is run on it)."""

import json
import re
from pathlib import Path

import pytest
from openpyxl import load_workbook
from scripts.cache_eval import read_matrix

from sayzek.sim.cache_eval import (
    KATEGORI,
    TUR,
    parse_pairs,
    rows_from_matrix,
    sha256_file,
    validate_set,
)

ROOT = Path(__file__).resolve().parents[2]
INCOMING = ROOT / "data" / "cache_eval" / "incoming"
BLIND = ROOT / "data" / "cache_eval" / "blind"
_HASH_ROW = re.compile(r"`([^`]+\.(?:xlsx|csv|md))`[^`]*?`([0-9a-f]{64})`")


def _recorded_hashes() -> dict[str, str]:
    text = (INCOMING / "PROVENANCE.md").read_text(encoding="utf-8")
    return dict(_HASH_ROW.findall(text))


def test_provenance_hashes_match_incoming_files() -> None:
    recorded = _recorded_hashes()
    assert len(recorded) == 5
    for name, digest in recorded.items():
        assert sha256_file(INCOMING / name) == digest, name


@pytest.mark.parametrize(
    ("author", "name", "soru_without_q"),
    [("D1", "gorev_a_cumle_ciftleri.duzeltilmis.csv", 4), ("D2", "D2_gorev_a.csv", 5)],
)
def test_incoming_sets_meet_plan(author: str, name: str, soru_without_q: int) -> None:
    rows = rows_from_matrix(read_matrix(INCOMING / name))
    pairs, issues = parse_pairs(rows, author=author, provenance="insan_yazimi", flags_by_no={})
    assert issues == []
    assert validate_set(pairs, author=author) == []
    soru = [p for p in pairs if p.kategori == "soru"]
    assert sum(1 for p in soru if "?" not in p.cumle_1 + p.cumle_2) == soru_without_q


def test_committed_blind_sheets_hide_metadata_and_match_key() -> None:
    key_path = BLIND / "key_v1.jsonl"
    if not key_path.exists():
        pytest.skip("Blind sheets not generated yet")
    pairs = {
        r["pair_id"]: r
        for r in map(
            json.loads, (ROOT / "data/cache_eval/pairs_v1.jsonl").read_text("utf-8").splitlines()
        )
    }
    notes = {r["not"] for r in pairs.values() if r["not"]}
    key = [json.loads(line) for line in key_path.read_text("utf-8").splitlines()]
    for labeler in ("D1", "D2"):
        workbook = load_workbook(BLIND / f"{labeler}_gorev_b.xlsx")
        cells = [
            str(c.value)
            for ws in workbook
            for row in ws.iter_rows()
            for c in row
            if c.value is not None
        ]
        assert not set(cells) & (set(TUR) | set(KATEGORI))
        assert not any(note in cell for note in notes for cell in cells)
        sheet = workbook["etiketler"]
        entries = [k for k in key if k["labeler"] == labeler]
        assert len(entries) == 60
        for entry in entries:
            pair = pairs[entry["pair_id"]]
            assert pair["author"] != labeler
            a, b = sheet.cell(entry["sira"] + 2, 2).value, sheet.cell(entry["sira"] + 2, 3).value
            expected = (
                (pair["cumle_2"], pair["cumle_1"])
                if entry["swapped"]
                else (pair["cumle_1"], pair["cumle_2"])
            )
            assert (a, b) == expected
        assert [e["pair_id"] for e in entries] != sorted(e["pair_id"] for e in entries)
    sums = (BLIND / "SHA256SUMS").read_text("utf-8").splitlines()
    for line in sums:
        digest, name = line.split("  ")
        assert sha256_file(BLIND / name) == digest
