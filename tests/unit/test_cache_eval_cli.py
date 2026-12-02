"""End-to-end CLI test for Faz 0.12 tooling on synthetic data (import → blind → labels → split)."""

import csv
import json
from pathlib import Path

import pytest
import yaml
from openpyxl import load_workbook
from scripts.cache_eval import main

from sayzek.sim.cache_eval import KATEGORI, TUR

PLAN: list[tuple[str, str, int]] = [
    ("ayni_anlam", "yeniden_ifade", 14),
    ("ayni_anlam", "yazim_farki", 6),
    ("tuzak", "olumsuzluk", 8),
    ("tuzak", "kisi", 8),
    ("tuzak", "zaman_kip", 8),
    ("tuzak", "yeterlilik_izin", 8),
    ("tuzak", "soru", 8),
]


def _write_set(path: Path, author: str, delimiter: str) -> dict[str, str]:
    intent: dict[str, str] = {}
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, delimiter=delimiter)
        writer.writerow(["no", "tur", "kategori", "cumle_1", "cumle_2", "not"])
        no = 0
        for tur, kategori, count in PLAN:
            for _ in range(count):
                no += 1
                writer.writerow([no, tur, kategori, f"{author} a{no}", f"{author} b{no}", "n"])
                intent[f"{author} a{no}"] = tur
        for extra in range(no + 1, 71):
            writer.writerow([extra, "", "", "", "", ""])
    return intent


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    (tmp_path / "in").mkdir()
    intent = _write_set(tmp_path / "in" / "d1.csv", "D1", ",")
    intent |= _write_set(tmp_path / "in" / "d2.csv", "D2", ";")
    cfg = yaml.safe_load(Path("configs/cache_eval.yaml").read_text(encoding="utf-8"))
    cfg["sets"] = [
        {"author": "D1", "path": "in/d1.csv", "provenance": "insan_yazimi"},
        {"author": "D2", "path": "in/d2.csv", "provenance": "insan_yazimi"},
    ]
    (tmp_path / "cfg.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return tmp_path, intent


def _run(root: Path, *args: str) -> int:
    return main(["--root", str(root), "--config", "cfg.yaml", *args])


def _fill(path: Path, intent: dict[str, str], flip_first: bool) -> None:
    workbook = load_workbook(path)
    sheet = workbook["etiketler"]
    for r in range(3, sheet.max_row + 1):
        a, b = str(sheet.cell(r, 2).value), str(sheet.cell(r, 3).value)
        sentence = a if a in intent else b
        label = "evet" if intent[sentence] == "ayni_anlam" else "hayir"
        if flip_first and r == 3:
            label = "hayir" if label == "evet" else "evet"
        sheet.cell(r, 4, label)
    workbook.save(path)


def test_cli_full_pipeline(repo: tuple[Path, dict[str, str]]) -> None:
    root, intent = repo
    assert _run(root, "import") == 0
    validation = json.loads((root / "data/cache_eval/pairs_v1.validation.json").read_text("utf-8"))
    assert validation["D1"]["n_pairs"] == 60 and validation["D2"]["n_pairs"] == 60
    assert validation["D2"]["flagged"] == ["D2-015", "D2-021", "D2-029", "D2-037", "D2-053"]

    assert _run(root, "blind") == 0
    blind = root / "data/cache_eval/blind"
    assert _run(root, "blind") == 1  # key already issued
    for labeler in ("D1", "D2"):
        workbook = load_workbook(blind / f"{labeler}_gorev_b.xlsx")
        assert workbook.sheetnames == ["etiketler", "bilgi"]
        sheet = workbook["etiketler"]
        assert sheet["A1"].value.startswith("Bu iki cümleye")
        assert [c.value for c in sheet[2]] == ["sira", "cumle_a", "cumle_b", "etiket", "not"]
        assert sheet.data_validations.dataValidation[0].formula1 == '"evet,hayir,emin_degilim"'
        cells = {str(c.value) for row in workbook["bilgi"].iter_rows() for c in row}
        cells |= {str(c.value) for row in sheet.iter_rows() for c in row}
        assert not cells & (set(TUR) | set(KATEGORI))
        other = "D2" if labeler == "D1" else "D1"
        assert all(str(sheet.cell(r, 2).value).startswith(other) for r in range(3, 63))
    assert (blind / "SHA256SUMS").read_text("utf-8").count("\n") == 5

    _fill(blind / "D1_gorev_b.xlsx", intent, flip_first=True)
    _fill(blind / "D2_gorev_b.xlsx", intent, flip_first=False)
    assert (
        _run(root, "ingest-labels", "--labeler", "D1", "--file", str(blind / "D1_gorev_b.xlsx"))
        == 0
    )
    assert (
        _run(root, "ingest-labels", "--labeler", "D2", "--file", str(blind / "D2_gorev_b.xlsx"))
        == 0
    )
    assert _run(root, "agreement") == 0
    report = json.loads((root / "data/cache_eval/reports/agreement_v1.json").read_text("utf-8"))
    assert report["n_scored"] == 120 and report["n_agree"] == 119

    prereg = root / "PREREG.md"
    prereg.write_text(
        "a\n<!-- cache-eval-hashes:start -->\n<!-- cache-eval-hashes:end -->\n", encoding="utf-8"
    )
    assert _run(root, "split", "--update-prereg", str(prereg)) == 0
    assert "`test/pairs.jsonl`" in prereg.read_text("utf-8")
    test_lines = (root / "data/cache_eval/test/pairs.jsonl").read_text("utf-8").splitlines()
    dev_lines = (root / "data/cache_eval/dev/pairs.jsonl").read_text("utf-8").splitlines()
    assert len(test_lines) + len(dev_lines) == 119
    assert _run(root, "split") == 1  # frozen test must not be overwritten


def test_cli_import_fails_on_invalid_values(repo: tuple[Path, dict[str, str]]) -> None:
    root, _ = repo
    path = root / "in" / "d1.csv"
    path.write_text(
        path.read_text("utf-8-sig").replace("yeniden_ifade", "yeniden", 1), encoding="utf-8-sig"
    )
    assert _run(root, "import") == 1


def test_cli_ingest_reports_unknown_rows(repo: tuple[Path, dict[str, str]]) -> None:
    root, _ = repo
    assert _run(root, "import") == 0
    assert _run(root, "blind") == 0
    bad = root / "bad.csv"
    bad.write_text("sira,cumle_a,cumle_b,etiket,not\n999,a,b,evet,\n", encoding="utf-8")
    assert _run(root, "ingest-labels", "--labeler", "D1", "--file", str(bad)) == 1
