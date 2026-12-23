"""Unit tests for Faz 1.2 human blind review, κ >= 0.80 scoring, and ADR-010 calibration."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import scripts.routebench_review as review_cli
from openpyxl import load_workbook

from sayzek.sim.b0_b1 import RouteItem


def _synthetic_pool() -> list[RouteItem]:
    specs: list[tuple[str, int, str]] = [
        ("extraction", 20, "em_f1"),
        ("comparison", 60, "rubric"),
        ("numeric", 15, "numeric"),
        ("classification", 15, "label"),
        ("agent", 10, "state_match"),
    ]
    diffs = ("easy", "medium", "hard")
    items: list[RouteItem] = []
    for pkg, n_comps, scorer in specs:
        for comp_idx in range(1, n_comps + 1):
            for k in range(1, 3):
                diff = diffs[(comp_idx + k) % 3]
                rubric = (
                    ["Kriter 1 olgusal kontrol", "Kriter 2 karşılaştırma"]
                    if pkg == "comparison"
                    else None
                )
                agent_spec = (
                    {
                        "tools": [
                            {"type": "function", "function": {"name": name}}
                            for name in ("stok_bul", "kayit_ac")
                        ],
                        "expected_tool_trace": [
                            {"name": "stok_bul", "arguments": {"urun": "P-1", "adet": 2}},
                            {"name": "kayit_ac", "arguments": {}},
                        ],
                    }
                    if pkg == "agent"
                    else None
                )
                options = "\nSeçenekler: 1) Az  2) Orta  3) Çok" if pkg == "classification" else ""
                gold = {"numeric": f"{100 * comp_idx + k}", "classification": "Orta"}
                items.append(
                    RouteItem(
                        item_id=f"rb1-{pkg[:3]}-{comp_idx:03d}-{k:02d}",
                        package=pkg,
                        prompt=f"{pkg} bileşeni {comp_idx} soru {k}{options}",
                        gold_answer=gold.get(pkg, f"altin-{pkg}-{comp_idx}-{k}"),
                        scorer_type=scorer,  # type: ignore[arg-type]
                        template_id=f"tpl_{pkg}_{comp_idx:03d}",
                        source_group_id=f"grp_{pkg}_{comp_idx:03d}",
                        difficulty=diff,
                        rubric=rubric,
                        agent_spec=agent_spec,
                    )
                )
    return items


def test_sample_stratified_items_spreads_across_components() -> None:
    """Stratified sampler preserves package proportions and spreads across templates first."""
    pool = _synthetic_pool()  # 240 items across 120 components
    sampled = review_cli.sample_stratified_items(pool, 60, seed=42)
    assert len(sampled) == 60
    assert sampled == review_cli.sample_stratified_items(pool, 60, seed=42)

    pkg_counts = Counter(it.package for it in sampled)
    assert pkg_counts == {
        "comparison": 30,
        "extraction": 10,
        "classification": 8,
        "numeric": 7,
        "agent": 5,
    }
    # Comparison has 60 unique templates for 30 picks -> all 30 must be distinct components.
    cmp_templates = {it.template_id for it in sampled if it.package == "comparison"}
    assert len(cmp_templates) == 30

    with pytest.raises(ValueError, match="empty"):
        review_cli.sample_stratified_items([], 10)
    with pytest.raises(ValueError, match="Invalid sample size"):
        review_cli.sample_stratified_items(pool, 9999)


def test_export_judge_cal_selects_100_comparison_items(tmp_path: Path) -> None:
    """ADR-010 judge calibration exporter writes 100 comparison items across unique components."""
    pool = _synthetic_pool()  # includes 60 comparison components * 2 = 120 items
    input_path = tmp_path / "draft.jsonl"
    input_path.write_text("".join(it.model_dump_json() + "\n" for it in pool), encoding="utf-8")

    cal_dir = tmp_path / "cal"
    rc = review_cli.main(
        [
            "export-judge-cal",
            "--input",
            str(input_path),
            "--out-dir",
            str(cal_dir),
            "--n",
            "100",
            "--seed",
            "42",
        ]
    )
    assert rc == 0

    cal_key = cal_dir / "judge_cal_key.jsonl"
    cal_xlsx = cal_dir / "judge_cal_sheet.xlsx"
    assert cal_key.exists() and cal_xlsx.exists()

    rows = [json.loads(line) for line in cal_key.read_text("utf-8").splitlines()]
    assert len(rows) == 100
    assert len({r["template_id"] for r in rows}) == 60  # all 60 comparison components covered

    wb = load_workbook(cal_xlsx)
    sheet = wb["kalibrasyon"]
    assert [cell.value for cell in sheet[1]] == review_cli.JUDGE_CAL_HEADERS
    assert sheet.max_row == 101
    wb.close()


PACKAGES = {"agent", "classification", "comparison", "extraction", "numeric"}


def _export_kit(tmp_path: Path, *options: str) -> tuple[Path, list[dict[str, Any]]]:
    """Export a kit from the synthetic pool and return its folder and key rows."""
    data, kit = tmp_path / "data.jsonl", tmp_path / "kit"
    data.write_text("".join(it.model_dump_json() + "\n" for it in _synthetic_pool()), "utf-8")
    argv = ["export-blind", "--input", str(data), "--out-dir", str(kit), *options]
    assert review_cli.main(argv) == 0
    key = (kit / "blind_key.jsonl").read_text("utf-8").splitlines()
    return kit, [json.loads(row) for row in key]


def _fill(kit: Path, rater: str, cells: dict[int, tuple[Any, str]]) -> Path:
    """Type `(answer or verdict, note)` into the rows of one rater's workbook."""
    path = kit / f"altin_kontrol_{rater}.xlsx"
    workbook = load_workbook(path)
    for sheet in workbook.worksheets[1:]:
        width = sheet.max_column
        for row in range(2, sheet.max_row + 1):
            value, note = cells.get(int(sheet.cell(row, 1).value), (None, ""))
            sheet.cell(row, width - 1).value = value
            sheet.cell(row, width).value = note or None
    workbook.save(path)
    return path


def _agreeing(row: dict[str, Any]) -> Any:
    """What a rater who agrees with the gold types for this key row."""
    if row["package"] == "numeric":
        return float(row["gold_answer"])
    if row["package"] == "classification":
        return row["options"].index(row["gold_answer"]) + 1
    return "dogru"


def _score(kit: Path, first: Path, second: Path) -> tuple[int, dict[str, Any]]:
    out = kit / "score.json"
    argv = ["score-kappa", "--key", str(kit / "blind_key.jsonl"), "--out", str(out)]
    code = review_cli.main([*argv, "--rater-a", str(first), "--rater-b", str(second)])
    return code, json.loads(out.read_text("utf-8"))


def test_blind_kit_hides_the_gold_where_the_rater_can_answer(tmp_path: Path) -> None:
    kit, key = _export_kit(tmp_path, "--n", "40", "--raters", "D1", "D2")
    assert Counter(row["package"] for row in key).keys() == PACKAGES
    assert [row["sira"] for row in key] == list(range(1, 41))
    assert {path.name for path in kit.glob("*.xlsx")} == {
        "altin_kontrol_D1.xlsx",
        "altin_kontrol_D2.xlsx",
    }
    workbook = load_workbook(kit / "altin_kontrol_D1.xlsx")
    guide, *tabs = workbook.worksheets
    assert guide.title == "Yönerge"

    headers = {sheet.title: [cell.value for cell in sheet[1]] for sheet in tabs}
    assert headers == {
        "1 Sayısal": ["sira", "soru", "cevabiniz", "not"],
        "2 Bilgi çıkarma": ["sira", "soru", "onerilen_cevap", "karar", "not"],
        "3 Sınıflandırma": ["sira", "soru", "cevabiniz", "not"],
        "4 Ajan": ["sira", "soru", "beklenen_adimlar", "karar", "not"],
        "5 Karşılaştırma": ["sira", "soru", "onerilen_cevap", "puanlama_maddeleri", "karar", "not"],
    }
    shown = {row[0].value: [c.value for c in row[2:]] for sheet in tabs for row in sheet["A2:F99"]}
    for row in key:
        cells = [value for value in shown[row["sira"]] if value is not None]
        assert (
            cells
            == {
                "numeric": [],
                "classification": [],
                "extraction": [row["gold_answer"]],
                "agent": ['1. stok_bul(urun="P-1", adet=2)\n2. kayit_ac()'],
                "comparison": [
                    row["gold_answer"],
                    "1. Kriter 1 olgusal kontrol\n2. Kriter 2 karşılaştırma",
                ],
            }[row["package"]]
        )


def test_listed_questions_replace_the_random_share_of_their_package(tmp_path: Path) -> None:
    ids = tmp_path / "ids.txt"
    ids.write_text("rb1-num-003-01\nrb1-num-001-02\n\n", encoding="utf-8")
    _, key = _export_kit(tmp_path, "--n", "20", "--ids", str(ids))

    listed = {row["item_id"] for row in key if row["sample"] == "listed"}
    assert listed == {"rb1-num-003-01", "rb1-num-001-02"}
    others = Counter(row["package"] for row in key if row["sample"] == "random")
    assert others.keys() == PACKAGES - {"numeric"}
    assert others.total() == 18

    ids.write_text("rb1-num-003-01\nrb1-num-999-01\n", encoding="utf-8")
    argv = ["export-blind", "--input", str(tmp_path / "data.jsonl"), "--ids", str(ids)]
    with pytest.raises(ValueError, match="rb1-num-999-01"):
        review_cli.main([*argv, "--out-dir", str(tmp_path / "unknown")])
    assert not (tmp_path / "unknown").exists()


def test_the_dataset_must_be_named(tmp_path: Path) -> None:
    """The former default was a full draft, so a bare command opened the frozen test questions."""
    for command in ("export-blind", "export-judge-cal"):
        with pytest.raises(SystemExit):
            review_cli.main([command, "--out-dir", str(tmp_path / "kit")])


def test_verdicts_are_derived_from_the_raters_own_answers(tmp_path: Path) -> None:
    kit, key = _export_kit(tmp_path, "--n", "60")
    agreeing = {row["sira"]: (_agreeing(row), "") for row in key}
    first = {pkg: next(row for row in key if row["package"] == pkg) for pkg in PACKAGES}
    number, label = first["numeric"], first["classification"]
    one = dict(agreeing)
    two = dict(agreeing)
    one[number["sira"]] = two[number["sira"]] = (float(number["gold_answer"]) * 2, "iki katı")
    one[label["sira"]] = (label["options"].index(label["gold_answer"]) or 3, "")
    two[first["agent"]["sira"]] = ("belirsiz", "ilk adım kayit_ac da olabilir")

    code, report = _score(kit, _fill(kit, "D1", one), _fill(kit, "D2", two))

    per_package = report["per_package"]
    assert code == (0 if report["passed"] else 1)
    assert report["n_questions"] == report["n_both"] == 60
    assert report["observed_agreement"] == pytest.approx(58 / 60, abs=1e-4)
    assert per_package["numeric"]["rejected_by_both"] == 1
    assert per_package["numeric"]["not_confirmed"] == 1
    assert per_package["classification"]["rejected_by_both"] == 0
    assert per_package["classification"]["not_confirmed"] == 1
    assert per_package["classification"]["option_kappa"] < 1.0
    assert per_package["extraction"]["not_confirmed"] == 0
    settle = {row["item_id"]: row for row in report["to_settle"]}
    assert settle.keys() == {number["item_id"], label["item_id"], first["agent"]["item_id"]}
    assert settle[number["item_id"]]["verdicts"] == ["hatali", "hatali"]
    assert settle[number["item_id"]]["answers"] == [str(int(number["gold_answer"]) * 2)] * 2
    assert settle[first["agent"]["item_id"]]["verdicts"] == ["dogru", "belirsiz"]
    assert settle[first["agent"]["item_id"]]["notes"] == ["", "ilk adım kayit_ac da olabilir"]


def test_agreement_below_the_threshold_fails(tmp_path: Path) -> None:
    kit, key = _export_kit(tmp_path, "--n", "40")
    decided = [row["sira"] for row in key if row["package"] in {"comparison", "extraction"}]
    one = {sira: ("hatali" if sira % 2 else "dogru", "") for sira in decided}
    same = _fill(kit, "D1", one)
    assert _score(kit, same, _fill(kit, "D2", one))[0] == 0
    flipped = {sira: ("dogru" if sira % 2 else "hatali", "") for sira in decided}
    code, report = _score(kit, same, _fill(kit, "D2", flipped))
    assert code == 1
    assert report["passed"] is False


def test_unfinished_sheets_count_only_the_shared_rows(tmp_path: Path) -> None:
    kit, key = _export_kit(tmp_path, "--n", "40")
    numeric = [row for row in key if row["package"] == "numeric"]
    no_single_answer, not_reached = numeric[0]["sira"], numeric[1]["sira"]
    one = {row["sira"]: (_agreeing(row), "") for row in key}
    two = dict(one)
    two[no_single_answer] = (None, "oran belirtilmemiş")
    del two[not_reached]

    _, report = _score(kit, _fill(kit, "D1", one), _fill(kit, "D2", two))

    assert report["n_both"] == 39
    assert report["per_package"]["numeric"]["n_both"] == len(numeric) - 1
    assert [row["verdicts"] for row in report["to_settle"]] == [["dogru", "belirsiz"]]

    with pytest.raises(ValueError, match="no question"):
        _score(kit, _fill(kit, "D1", one), _fill(kit, "D2", {}))


def _check_reading(
    kit: Path,
    key: list[dict[str, Any]],
    sheets: tuple[Path, Path],
    changes: dict[str, dict[str, Any]],
) -> tuple[int, dict[str, Any]]:
    """Run the check on a reading that accepts every gold except for the `changes`."""
    golds, lines = kit / "golds.jsonl", kit / "lines.jsonl"
    accepting: dict[Path, list[dict[str, Any]]] = {golds: [], lines: []}
    for row in key:
        base = {"item_id": row["item_id"]} | (
            {"gold": "dogru", "weights": [1, 0]}
            if row["package"] == "comparison"
            else {"status": "verified", "accepted": [row["gold_answer"]]}
        )
        path = lines if row["package"] == "comparison" else golds
        accepting[path].append(base | changes.get(row["item_id"], {}))
    for path, rows in accepting.items():
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    out = kit / "reading.json"
    out.unlink(missing_ok=True)
    argv = ["check-reading", "--key", str(kit / "blind_key.jsonl"), "--out", str(out)]
    argv += ["--rater-a", str(sheets[0]), "--rater-b", str(sheets[1])]
    code = review_cli.main([*argv, "--reading", str(golds), str(lines)])
    return code, json.loads(out.read_text("utf-8"))


def test_reading_is_contradicted_only_by_the_rule_of_the_owner_file(tmp_path: Path) -> None:
    kit, key = _export_kit(tmp_path, "--n", "60")
    rows = {pkg: [row for row in key if row["package"] == pkg] for pkg in PACKAGES}
    label, open_label = rows["classification"][:2]
    step, rejected_step = rows["agent"][:2]
    number = rows["numeric"][0]
    one = {row["sira"]: (_agreeing(row), "") for row in key}
    two = dict(one)
    # The reading accepts two labels: "Az" fits it, "Çok" does not.
    one[label["sira"]], two[label["sira"]] = (1, ""), (3, "iki koşul da sağlanıyor")
    # A question left open with a note contradicts nothing.
    one[open_label["sira"]] = (None, "tek cevap yok")
    # Rejecting an accepted step counts, doubting it does not.
    one[step["sira"]], two[step["sira"]] = ("hatali", "önce kayıt açılmalı"), ("belirsiz", "")
    # The reading rejects this step itself. Only one rater agrees; the rule does not count it.
    one[rejected_step["sira"]] = ("hatali", "")
    # Numeric answers are reported, but the rule covers classification and agent only.
    two[number["sira"]] = (float(number["gold_answer"]) * 2, "")
    changes = {
        label["item_id"]: {"status": "ambiguous", "accepted": ["Az", "Orta"]},
        rejected_step["item_id"]: {"status": "wrong", "accepted": ["kayit_ac {}"]},
    }
    sheets = _fill(kit, "D1", one), _fill(kit, "D2", two)

    code, report = _check_reading(kit, key, sheets, changes)

    answers = 2 * (len(rows["classification"]) + len(rows["agent"]))
    assert (report["answers"], report["contradictions"]) == (answers, 2)
    assert report["contradiction_pct"] == pytest.approx(100 * 2 / answers, abs=0.01)
    assert report["limit_pct"] == 10.0
    assert (code, report["within_limit"]) == (0, True)
    assert {
        (row["item_id"], row["rater"], row["answer"], row["note"]) for row in report["contradicted"]
    } == {
        (label["item_id"], "altin_kontrol_D2", "Çok", "iki koşul da sağlanıyor"),
        (step["item_id"], "altin_kontrol_D1", "hatali", "önce kayıt açılmalı"),
        (number["item_id"], "altin_kontrol_D2", str(int(number["gold_answer"]) * 2), ""),
    }
    agent = report["per_package"]["agent"]
    assert agent["contradictions_by_rater"] == {"altin_kontrol_D1": 1, "altin_kontrol_D2": 0}
    # What the raters say about the gold itself, next to what the reading said.
    assert agent["gold_verdicts"]["wrong"] == {"hatali": 1, "dogru": 1}
    assert report["per_package"]["classification"]["gold_verdicts"]["ambiguous"] == {"hatali": 2}

    # One more label outside the accepted list passes the limit.
    two[open_label["sira"]] = (3, "")
    code, report = _check_reading(kit, key, (sheets[0], _fill(kit, "D2", two)), changes)
    assert report["contradictions"] == 3
    assert (code, report["within_limit"]) == (1, False)


def test_reading_check_shows_the_line_notes_next_to_the_required_lines(tmp_path: Path) -> None:
    kit, key = _export_kit(tmp_path, "--n", "60")
    accepted, incomplete, wrong = [row for row in key if row["package"] == "comparison"][:3]
    unread = next(row for row in key if row["package"] == "extraction")
    one: dict[int, tuple[Any, str]] = {
        accepted["sira"]: ("hatali", "2 sorulmamış"),
        incomplete["sira"]: ("hatali", ""),
        wrong["sira"]: ("dogru", ""),
        unread["sira"]: ("hatali", ""),
    }
    changes: dict[str, dict[str, Any]] = {
        incomplete["item_id"]: {"gold": "eksik"},
        wrong["item_id"]: {"gold": "yanlis", "weights": [0, 1]},
        # The random sample of the extraction reading left this gold unchecked.
        unread["item_id"]: {"status": "unchecked"},
    }
    _, report = _check_reading(kit, key, (_fill(kit, "D1", one), _fill(kit, "D2", one)), changes)

    # Only the gold that the reading calls right and complete was contradicted, by both raters.
    assert [row["item_id"] for row in report["contradicted"]] == [accepted["item_id"]] * 2
    assert report["per_package"].keys() == {"comparison"}
    notes = {row["item_id"]: row for row in report["comparison_notes"]}
    assert notes.keys() == {accepted["item_id"], incomplete["item_id"], wrong["item_id"]}
    assert notes[accepted["item_id"]] == {
        "item_id": accepted["item_id"],
        "gold": "dogru",
        "required_lines": [1],
        "notes": {"altin_kontrol_D1": "2 sorulmamış", "altin_kontrol_D2": "2 sorulmamış"},
    }
    assert notes[wrong["item_id"]]["required_lines"] == [2]
    # Nothing was answered in the two tabs of the rule.
    assert (report["answers"], report["contradiction_pct"], report["within_limit"]) == (
        0,
        None,
        None,
    )


def test_reading_check_needs_a_reading_of_every_question(tmp_path: Path) -> None:
    kit, key = _export_kit(tmp_path, "--n", "20")
    sheet = _fill(kit, "D1", {row["sira"]: (_agreeing(row), "") for row in key})
    with pytest.raises(ValueError, match=key[-1]["item_id"]):
        _check_reading(kit, key[:-1], (sheet, sheet), {})


def test_score_rejects_values_that_cannot_be_read(tmp_path: Path) -> None:
    kit, key = _export_kit(tmp_path, "--n", "40")
    good = {row["sira"]: (_agreeing(row), "") for row in key}
    clean = _fill(kit, "D1", good)
    by_package = {row["package"]: row["sira"] for row in key}
    for package, value in (("extraction", "evet"), ("numeric", "çok"), ("classification", 9)):
        sira = by_package[package]
        broken = _fill(kit, "D2", {**good, sira: (value, "")})
        with pytest.raises(ValueError, match=f"sira {sira}"):
            _score(kit, clean, broken)

    path = _fill(kit, "D2", good)
    workbook = load_workbook(path)
    workbook.worksheets[1]["A2"].value = workbook.worksheets[1]["A3"].value
    workbook.save(path)
    with pytest.raises(ValueError, match="sira"):
        _score(kit, clean, path)
