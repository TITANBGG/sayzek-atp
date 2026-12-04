"""Unit tests for Faz 1.2 human blind review, κ >= 0.80 scoring, and ADR-010 calibration."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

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
                        "tools": [{"name": "stok_bul"}, {"name": "kayit_ac"}],
                        "expected_tool_trace": [{"name": "stok_bul"}, {"name": "kayit_ac"}],
                    }
                    if pkg == "agent"
                    else None
                )
                items.append(
                    RouteItem(
                        item_id=f"rb1-{pkg[:3]}-{comp_idx:03d}-{k:02d}",
                        package=pkg,
                        prompt=f"{pkg} bileşeni {comp_idx} soru {k}",
                        gold_answer=f"altin-{pkg}-{comp_idx}-{k}",
                        scorer_type=scorer,  # type: ignore[arg-type]
                        template_id=f"tpl_{pkg}_{comp_idx:03d}",
                        source_group_id=f"grp_{pkg}_{comp_idx:03d}",
                        difficulty=diff,
                        rubric=rubric,
                        agent_spec=agent_spec,
                    )
                )
    return items


def _write_decision_csv(path: Path, decisions: list[tuple[int, str, str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["sira", "karar", "not"])
        for sira, karar, note in decisions:
            writer.writerow([sira, karar, note])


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


def test_export_blind_and_score_kappa_pass_and_fail(tmp_path: Path) -> None:
    """Tests export-blind xlsx/key output and score-kappa threshold pass/fail (xlsx + csv)."""
    pool = _synthetic_pool()
    input_path = tmp_path / "draft.jsonl"
    input_path.write_text("".join(it.model_dump_json() + "\n" for it in pool), encoding="utf-8")

    out_dir = tmp_path / "blind"
    rc_exp = review_cli.main(
        [
            "export-blind",
            "--input",
            str(input_path),
            "--out-dir",
            str(out_dir),
            "--n",
            "40",
            "--seed",
            "7",
            "--raters",
            "D1",
            "D2",
        ]
    )
    assert rc_exp == 0

    key_path = out_dir / "blind_key.jsonl"
    d1_path = out_dir / "blind_D1.xlsx"
    d2_path = out_dir / "blind_D2.xlsx"
    assert key_path.exists() and d1_path.exists() and d2_path.exists()

    key_rows = [json.loads(line) for line in key_path.read_text("utf-8").splitlines()]
    assert len(key_rows) == 40
    assert all(r["input_sha256"] for r in key_rows)

    wb = load_workbook(d1_path)
    sheet = wb["inceleme"]
    assert [cell.value for cell in sheet[1]] == review_cli.BLIND_HEADERS
    assert sheet.max_row == 41
    assert "bilgi" in wb.sheetnames
    extra_texts = [str(sheet.cell(row=r, column=6).value or "") for r in range(2, 42)]
    assert any("Kriter 1" in txt for txt in extra_texts)
    assert any("Araçlar:" in txt for txt in extra_texts)

    # Fill D1.xlsx with varied decisions and write matching D2 CSV with high kappa (>= 0.80).
    d1_labels = ["dogru" if i % 4 else "hatali" for i in range(40)]
    for row_idx, label in enumerate(d1_labels, start=2):
        sheet.cell(row=row_idx, column=7, value=label)
    wb.save(d1_path)
    wb.close()

    d2_csv = tmp_path / "d2.csv"
    d2_labels = list(d1_labels)
    d2_labels[0] = "belirsiz" if d2_labels[0] == "hatali" else "hatali"  # 39/40 agreement
    _write_decision_csv(
        d2_csv,
        [(r["sira"], lbl, "") for r, lbl in zip(key_rows, d2_labels, strict=True)],
    )

    report_ok_path = tmp_path / "kappa_ok.json"
    rc_ok = review_cli.main(
        [
            "score-kappa",
            "--key",
            str(key_path),
            "--rater-a",
            str(d1_path),
            "--rater-b",
            str(d2_csv),
            "--out",
            str(report_ok_path),
            "--threshold",
            "0.80",
        ]
    )
    assert rc_ok == 0
    rep_ok = json.loads(report_ok_path.read_text("utf-8"))
    assert rep_ok["passed"] is True
    assert rep_ok["cohen_kappa"] >= 0.80
    assert len(rep_ok["disagreements"]) == 1
    assert set(rep_ok["per_package"]) == {
        "agent",
        "classification",
        "comparison",
        "extraction",
        "numeric",
    }

    # Low-agreement D2 file must fail threshold (exit code 1).
    d2_bad_csv = tmp_path / "d2_bad.csv"
    flipped = ["hatali" if lbl == "dogru" else "dogru" for lbl in d1_labels[:25]] + d1_labels[25:]
    _write_decision_csv(
        d2_bad_csv,
        [(r["sira"], lbl, "fark") for r, lbl in zip(key_rows, flipped, strict=True)],
    )
    report_fail_path = tmp_path / "kappa_fail.json"
    rc_fail = review_cli.main(
        [
            "score-kappa",
            "--key",
            str(key_path),
            "--rater-a",
            str(d1_path),
            "--rater-b",
            str(d2_bad_csv),
            "--out",
            str(report_fail_path),
        ]
    )
    assert rc_fail == 1
    rep_fail = json.loads(report_fail_path.read_text("utf-8"))
    assert rep_fail["passed"] is False


def test_score_kappa_rejects_bad_labels_and_mismatched_rows(tmp_path: Path) -> None:
    """score-kappa rejects invalid decisions, duplicate indices, and missing rows."""
    key_path = tmp_path / "key.jsonl"
    key_rows = [
        {"sira": 1, "item_id": "i1", "package": "extraction"},
        {"sira": 2, "item_id": "i2", "package": "numeric"},
    ]
    key_path.write_text("".join(json.dumps(r) + "\n" for r in key_rows), encoding="utf-8")

    good_csv = tmp_path / "a.csv"
    _write_decision_csv(good_csv, [(1, "dogru", ""), (2, "hatali", "")])

    bad_label_csv = tmp_path / "bad_lbl.csv"
    _write_decision_csv(bad_label_csv, [(1, "gecersiz", ""), (2, "dogru", "")])
    with pytest.raises(ValueError, match="Invalid karar"):
        review_cli.score_kappa(key_path=key_path, rater_a_path=good_csv, rater_b_path=bad_label_csv)

    short_csv = tmp_path / "short.csv"
    _write_decision_csv(short_csv, [(1, "dogru", "")])
    with pytest.raises(ValueError, match="do not match blind key"):
        review_cli.score_kappa(key_path=key_path, rater_a_path=good_csv, rater_b_path=short_csv)

    dup_csv = tmp_path / "dup.csv"
    _write_decision_csv(dup_csv, [(1, "dogru", ""), (1, "hatali", "")])
    with pytest.raises(ValueError, match="Duplicate sira"):
        review_cli.score_kappa(key_path=key_path, rater_a_path=dup_csv, rater_b_path=good_csv)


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
