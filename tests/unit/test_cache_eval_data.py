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


RETURNED = ROOT / "data" / "cache_eval" / "returned"
CACHE_EVAL = ROOT / "data" / "cache_eval"
_PREREG_HASH = re.compile(r"- `([^`]+)`: `([0-9a-f]{64})`")


def test_returned_label_files_match_provenance() -> None:
    text = (RETURNED / "PROVENANCE.md").read_text(encoding="utf-8")
    recorded = dict(re.findall(r"`([^`]+\.(?:pdf|csv))`[^`]*?`([0-9a-f]{64})`", text))
    assert len(recorded) == 4
    for name, digest in recorded.items():
        assert sha256_file(RETURNED / name) == digest, name


@pytest.mark.parametrize("labeler", ["D1", "D2"])
def test_label_csvs_cover_blind_sheet_and_match_ingested(labeler: str) -> None:
    rows = rows_from_matrix(read_matrix(RETURNED / f"{labeler}_gorev_b_labels.csv"))
    sheet = load_workbook(BLIND / f"{labeler}_gorev_b.xlsx")["etiketler"]
    assert [int(r["sira"]) for r in rows] == list(range(1, 61))
    for row in rows:
        sira = int(row["sira"])
        assert (row["cumle_a"], row["cumle_b"]) == (
            sheet.cell(sira + 2, 2).value,
            sheet.cell(sira + 2, 3).value,
        )
    ingested = [
        json.loads(line)
        for line in (CACHE_EVAL / "labels" / f"{labeler}.jsonl").read_text("utf-8").splitlines()
    ]
    assert {r["sira"]: r["etiket"] for r in ingested} == {int(r["sira"]): r["etiket"] for r in rows}


def test_frozen_split_matches_prereg_hashes() -> None:
    text = (ROOT / "PREREG.md").read_text(encoding="utf-8")
    block = text.split("<!-- cache-eval-hashes:start -->")[1].split(
        "<!-- cache-eval-hashes:end -->"
    )[0]
    recorded = dict(_PREREG_HASH.findall(block))
    assert set(recorded) == {"dev/pairs.jsonl", "test/pairs.jsonl", "excluded.jsonl"}
    for name, digest in recorded.items():
        assert sha256_file(CACHE_EVAL / name) == digest, name
    counts = {name: len((CACHE_EVAL / name).read_text("utf-8").splitlines()) for name in recorded}
    assert counts == {"dev/pairs.jsonl": 31, "test/pairs.jsonl": 85, "excluded.jsonl": 4}


def test_agreement_report_is_recorded() -> None:
    report = json.loads((CACHE_EVAL / "reports" / "agreement_v1.json").read_text("utf-8"))
    assert report["n_scored"] == 120
    assert report["n_agree"] == 116
    assert report["n_unsure"] == 0
    assert report["kappa"] == pytest.approx(12 / 13)


def test_morph_test_report_is_recorded_once() -> None:
    report = json.loads((CACHE_EVAL / "reports" / "morph_test_v1.json").read_text("utf-8"))
    test_hash = dict(_PREREG_HASH.findall((ROOT / "PREREG.md").read_text(encoding="utf-8")))[
        "test/pairs.jsonl"
    ]
    assert report["split"] == "test"
    assert report["n_pairs"] == 85
    assert report["environment"]["pairs_sha256"] == test_hash
    assert report["decision"]["chosen"] == "lightweight_rule"
    assert report["decision"]["adequate"] is True
