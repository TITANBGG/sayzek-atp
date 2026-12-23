"""TDD tests for Kart N2: rubric detail-bias weight rule, blind 60-item export, and metrics."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from sayzek.sim import RouteItem


def _make_cmp(
    item_id: str,
    *,
    question: str,
    gold_answer: str,
    rubric: list[str],
    difficulty: str = "easy",
    template_idx: int = 0,
    group_idx: int = 0,
) -> RouteItem:
    prompt = (
        f"Kaynak 1: A bilgisi.\nKaynak 2: B bilgisi.\n\nSoru: {question}\n"
        "Kaynakları karşılaştırarak yalnızca madde madde ve öz yanıtla."
    )
    return RouteItem(
        item_id=item_id,
        package="comparison",
        prompt=prompt,
        gold_answer=gold_answer,
        scorer_type="rubric",
        rubric=rubric,
        difficulty=difficulty,  # type: ignore[arg-type]
        template_id=f"tpl-{template_idx:03d}",
        source_group_id=f"grp-{group_idx:03d}",
    )


def test_rule_weights_cover_all_three_conditions_and_fallback() -> None:
    """Kart N §3 rule flags unrequested Kaynak refs, eliminated options, and diffs/periods."""
    from scripts.rubric_detail_bias_rule import evaluate_item_rubric_weights

    # 1. Unrequested Kaynak N meta-reference when question does not mention Kaynak.
    it_r1 = _make_cmp(
        "cmp-r1",
        question="Eski ve yeni yönetmeliklerde kesinti sınırı nedir?",
        gold_answer="- Eski: %10\n- Yeni: %15",
        rubric=[
            "Eski yönetmelikte kesinti sınırı %10'dur.",
            "Yeni yönetmelikte kesinti sınırı %15'tir.",
            "Kaynak 1 eski oranı, Kaynak 2 yeni oranı doğrular.",
        ],
    )
    ev1 = evaluate_item_rubric_weights(it_r1)
    assert ev1.flagged is True
    assert ev1.rubric_weights == (1, 1, 0)
    assert "unrequested_source_ref" in ev1.rules_triggered

    # If question explicitly asks about Kaynak, Rule 1 does NOT fire.
    it_r1_req = _make_cmp(
        "cmp-r1-req",
        question="Kaynak 1 ve Kaynak 2 arasındaki fark nedir?",
        gold_answer="- Fark %5'tir.",
        rubric=["Kaynak 1 ve Kaynak 2 verileri karşılaştırılır."],
    )
    ev1_req = evaluate_item_rubric_weights(it_r1_req)
    assert ev1_req.flagged is False
    assert ev1_req.rubric_weights == (1,)

    # 2. Eliminated option detail in single-winner superlative question.
    it_r2 = _make_cmp(
        "cmp-r2",
        question="Üç teklif arasında en düşük aylık kiralama bedelini hangi teklif sunmaktadır?",
        gold_answer="- Teklif B aylık 11.500 TL ile en düşüktür.",
        rubric=[
            "Teklif B'nin aylık kiralama bedeli 11.500 TL'dir.",
            "Teklif A'nın aylık kiralama bedeli 12.000 TL'dir.",
            "En düşük bedel Teklif B'dedir.",
        ],
    )
    ev2 = evaluate_item_rubric_weights(it_r2)
    assert ev2.flagged is True
    assert ev2.rubric_weights == (1, 0, 1)
    assert "eliminated_option_detail" in ev2.rules_triggered

    # Open explanation/comparison question must NOT trigger Rule 2.
    it_r2_open = _make_cmp(
        "cmp-r2-open",
        question="Teklif A ve Teklif B'yi maliyet açısından karşılaştırınız ve gerekçelendiriniz.",
        gold_answer="- Teklif B 11.500 TL ile daha uygundur.",
        rubric=[
            "Teklif B 11.500 TL'dir.",
            "Teklif A 12.000 TL'dir.",
        ],
        difficulty="hard",
    )
    ev2_open = evaluate_item_rubric_weights(it_r2_open)
    assert "eliminated_option_detail" not in ev2_open.rules_triggered

    # 3. Unrequested difference or redundant period check.
    it_r3 = _make_cmp(
        "cmp-r3",
        question="2025 ikinci çeyrek için iki şubenin gelirleri nedir?",
        gold_answer="- Kuzey: 100 TL\n- Güney: 120 TL",
        rubric=[
            "Kuzey geliri 100 TL'dir.",
            "Güney geliri 120 TL'dir.",
            "İki gelir arasındaki fark (20 TL) belirtilir.",
            "2025 ikinci çeyrek dönemi vurgulanır.",
        ],
    )
    ev3 = evaluate_item_rubric_weights(it_r3)
    assert ev3.flagged is True
    assert ev3.rubric_weights == (1, 1, 0, 0)
    assert "unrequested_diff_or_period" in ev3.rules_triggered

    # Fallback: if every criterion would get 0, the last criterion remains 1.
    it_all_zero = _make_cmp(
        "cmp-fallback",
        question="Yönetmelikte sınır nedir?",
        gold_answer="- %10",
        rubric=["Kaynak 1 bunu doğrular.", "Kaynak 2 bunu teyit eder."],
    )
    ev_fb = evaluate_item_rubric_weights(it_all_zero)
    assert ev_fb.rubric_weights == (0, 1)
    assert ev_fb.fallback_last_kept is True


@pytest.mark.parametrize(
    ("question", "criterion"),
    [
        ("Üç kaynağı teslimat süresi açısından inceleyin.", "Kaynak 1'de süre 72 saattir."),
        ("Hangi kaynaklar birbirine benzer?", "Kaynak 2 ve 3 benzerdir."),
        ("İki teklifi yöntem açısından karşılaştırın.", "Yöntemler arasındaki fark vurgulanır."),
        ("2025 planlarını kıyaslayınız.", "Kuzey'in 2025 yılı planının 20 olduğu belirtilir."),
    ],
)
def test_requested_sources_and_differences_are_not_flagged(question: str, criterion: str) -> None:
    from scripts.rubric_detail_bias_rule import evaluate_item_rubric_weights

    item = _make_cmp("cmp-req", question=question, gold_answer="- Yanıt", rubric=[criterion, "Ek."])
    assert evaluate_item_rubric_weights(item).rubric_weights == (1, 1)


def test_the_current_rule_is_rechecked_on_labelled_questions(tmp_path: Path) -> None:
    """The key holds the old predictions; a revised rule is applied to the questions again."""
    from scripts.rubric_detail_bias_rule import evaluate_val_once
    from scripts.rubric_detail_bias_rule import main as n2_main

    items = [
        _make_cmp(
            "a", question="Sınır nedir?", gold_answer="-", rubric=["X.", "Kaynak 1 doğrular."]
        ),
        _make_cmp("b", question="Sınır nedir?", gold_answer="-", rubric=["X.", "Y."]),
        _make_cmp("c", question="Sınır nedir?", gold_answer="-", rubric=["X.", "Z."]),
    ]
    item_file = tmp_path / "items.jsonl"
    item_file.write_text("".join(it.model_dump_json() + "\n" for it in items), encoding="utf-8")
    sheet = tmp_path / "sheet.csv"
    sheet.write_text("row_id,item_id,ayrinti_odulu_var\nN2-1,a,1\nN2-2,b,1\n", encoding="utf-8")
    out = tmp_path / "out.json"

    assert (
        n2_main(
            ["recheck", "--items", str(item_file), "--sheet", str(sheet), "--out-json", str(out)]
        )
        == 0
    )
    report = json.loads(out.read_text(encoding="utf-8"))
    assert (report["tp"], report["fn"], report["n_total"]) == (1, 1, 2)

    labels = tmp_path / "val.csv"
    labels.write_text("row_id,ayrinti_odulu_var\na,1\nb,0\nc,0\n", encoding="utf-8")
    val = evaluate_val_once(item_file, labels, confirm_single_val_pass=True, only_val_items=True)
    assert (val.tp, val.tn, val.n_total) == (1, 2, 3)


def test_export_blind_sheet_excludes_val_test_and_hides_rule_outputs(tmp_path: Path) -> None:
    """Export 30+30 train-only items, omit rule/tier/difficulty from blind CSV, separate key."""
    from scripts.rubric_detail_bias_rule import export_n2_blind_sheet

    from sayzek.sim import split_route_items

    # Create 200 distinct groups so train (50%) has >= 40 flagged and >= 40 unflagged items.
    items: list[RouteItem] = []
    for idx in range(200):
        diff = ("easy", "medium", "hard")[idx % 3]
        is_flagged_seed = idx % 2 == 0
        rubric = (
            [
                "Ana bilgi doğru verilir.",
                "Kaynak 1 bu bilgiyi doğrular.",
            ]
            if is_flagged_seed
            else [
                "Ana bilgi doğru verilir.",
                "İkinci bilgi doğru verilir.",
            ]
        )
        items.append(
            _make_cmp(
                f"cmp-{idx:03d}",
                question=f"Soru {idx} nedir?",
                gold_answer=f"- Yanıt {idx}",
                rubric=rubric,
                difficulty=diff,
                template_idx=idx,
                group_idx=idx,
            )
        )

    dataset_path = tmp_path / "dataset.jsonl"
    dataset_path.write_text("".join(it.model_dump_json() + "\n" for it in items), encoding="utf-8")
    splits = split_route_items(items, seed=42)
    train_ids = {it.item_id for it in splits.train}

    sheet_out = tmp_path / "blind.csv"
    key_out = tmp_path / "secret_key.csv"
    summary = export_n2_blind_sheet(
        dataset_path,
        sheet_out,
        key_out,
        seed=42,
        n_flagged=30,
        n_unflagged=30,
        owner_overlap_n=15,
    )

    assert summary.total_exported == 60
    assert summary.flagged_exported == 30
    assert summary.unflagged_exported == 30
    assert summary.owner_overlap_count == 15

    with sheet_out.open("r", encoding="utf-8", newline="") as fh:
        sheet_rows = list(csv.DictReader(fh))
    with key_out.open("r", encoding="utf-8", newline="") as fh:
        key_rows = list(csv.DictReader(fh))

    assert len(sheet_rows) == 60
    assert len(key_rows) == 60
    # Blind sheet MUST NOT expose rule outputs, difficulty, or tier.
    forbidden_cols = {
        "rule_flagged",
        "rubric_weights",
        "rules_triggered",
        "difficulty",
        "tier",
        "split",
    }
    assert forbidden_cols.isdisjoint(set(sheet_rows[0].keys()))
    assert all(row["ayrinti_odulu_var"] == "" for row in sheet_rows)

    # Every exported item must come strictly from train!
    assert all(row["item_id"] in train_ids for row in sheet_rows)
    assert [r["row_id"] for r in sheet_rows] == [r["row_id"] for r in key_rows]
    assert [r["item_id"] for r in sheet_rows] == [r["item_id"] for r in key_rows]
    assert sum(1 for r in key_rows if r["rule_flagged"] == "1") == 30
    assert sum(1 for r in key_rows if r["rule_flagged"] == "0") == 30
    assert sum(1 for r in key_rows if r["owner_overlap"] == "1") == 15


def test_evaluate_n2_labels_precision_recall_and_owner_agreement(tmp_path: Path) -> None:
    """Precision/recall/F1 and 15-item owner agreement are computed accurately."""
    from scripts.rubric_detail_bias_rule import evaluate_n2_labels

    sheet_path = tmp_path / "sheet.csv"
    key_path = tmp_path / "key.csv"
    owner_path = tmp_path / "owner.csv"

    # Construct 10 rows:
    # Rule=1 (6 rows): Human=1 on 5 (TP=5), Human=0 on 1 (FP=1) -> precision = 5/6
    # Rule=0 (4 rows): Human=1 on 1 (FN=1), Human=0 on 3 (TN=3) -> recall = 5/6
    rows = [
        ("N2-001", "cmp-1", "1", "1", "easy", "unrequested_source_ref", "1", "1"),
        ("N2-002", "cmp-2", "1", "1", "easy", "unrequested_source_ref", "1", "1"),
        ("N2-003", "cmp-3", "1", "1", "medium", "eliminated_option_detail", "1", "1"),
        ("N2-004", "cmp-4", "1", "1", "hard", "unrequested_diff_or_period", "1", "0"),
        ("N2-005", "cmp-5", "1", "1", "easy", "unrequested_source_ref", "0", ""),
        ("N2-006", "cmp-6", "1", "0", "hard", "unrequested_source_ref", "0", ""),
        ("N2-007", "cmp-7", "0", "1", "medium", "", "1", "1"),
        ("N2-008", "cmp-8", "0", "0", "easy", "", "1", "0"),
        ("N2-009", "cmp-9", "0", "0", "hard", "", "0", ""),
        ("N2-010", "cmp-10", "0", "0", "hard", "", "0", ""),
    ]

    with sheet_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["row_id", "item_id", "ayrinti_odulu_var"])
        w.writeheader()
        for rid, iid, _rf, hum, _diff, _rules, _ov, _own in rows:
            w.writerow({"row_id": rid, "item_id": iid, "ayrinti_odulu_var": hum})

    with key_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=[
                "row_id",
                "item_id",
                "split",
                "difficulty",
                "rule_flagged",
                "rubric_weights_json",
                "rules_triggered",
                "owner_overlap",
            ],
        )
        w.writeheader()
        for rid, iid, rf, _hum, diff, rules, ov, _own in rows:
            w.writerow(
                {
                    "row_id": rid,
                    "item_id": iid,
                    "split": "train",
                    "difficulty": diff,
                    "rule_flagged": rf,
                    "rubric_weights_json": json.dumps([1, 0] if rf == "1" else [1, 1]),
                    "rules_triggered": rules,
                    "owner_overlap": ov,
                }
            )

    with owner_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["row_id", "item_id", "ayrinti_odulu_var"])
        w.writeheader()
        for rid, iid, _rf, _hum, _diff, _rules, ov, own in rows:
            if ov == "1":
                w.writerow({"row_id": rid, "item_id": iid, "ayrinti_odulu_var": own})

    report = evaluate_n2_labels(sheet_path, key_path, second_labels_path=owner_path)
    assert report.tp == 5
    assert report.fp == 1
    assert report.fn == 1
    assert report.tn == 3
    assert report.precision == pytest.approx(5.0 / 6.0)
    assert report.recall == pytest.approx(5.0 / 6.0)
    assert report.f1 == pytest.approx(5.0 / 6.0)
    assert report.accuracy == pytest.approx(0.8)
    assert report.owner_overlap_n == 6
    assert report.owner_exact_agreement == pytest.approx(5.0 / 6.0)
    assert report.owner_cohen_kappa is not None

    # Invalid/blank label must raise ValueError.
    bad_sheet = tmp_path / "bad.csv"
    bad_sheet.write_text("row_id,item_id,ayrinti_odulu_var\nN2-001,cmp-1,\n", encoding="utf-8")
    with pytest.raises(ValueError):
        evaluate_n2_labels(bad_sheet, key_path)


def test_evaluate_val_once_and_cli_roundtrip(tmp_path: Path) -> None:
    """`evaluate_val_once` requires explicit confirmation flag and scores val comparison items."""
    from scripts.rubric_detail_bias_rule import evaluate_val_once
    from scripts.rubric_detail_bias_rule import main as n2_main

    from sayzek.sim import split_route_items

    items: list[RouteItem] = []
    for idx in range(200):
        rubric = (
            ["Ana bilgi.", "Kaynak 1 bunu doğrular."]
            if idx % 2 == 0
            else ["Ana bilgi.", "Ek bilgi."]
        )
        items.append(
            _make_cmp(
                f"cmp-{idx:03d}",
                question=f"Soru {idx} nedir?",
                gold_answer=f"- Yanıt {idx}",
                rubric=rubric,
                difficulty=("easy", "medium", "hard")[idx % 3],
                template_idx=idx,
                group_idx=idx,
            )
        )
    dataset_path = tmp_path / "ds.jsonl"
    dataset_path.write_text("".join(it.model_dump_json() + "\n" for it in items), encoding="utf-8")

    splits = split_route_items(items, seed=42)
    val_cmp = [it for it in splits.val if it.package == "comparison"]
    val_csv = tmp_path / "val_labels.csv"
    with val_csv.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["row_id", "ayrinti_odulu_var"])
        w.writeheader()
        for it in val_cmp:
            idx_num = int(it.item_id.split("-")[1])
            w.writerow(
                {"row_id": it.item_id, "ayrinti_odulu_var": "1" if idx_num % 2 == 0 else "0"}
            )

    with pytest.raises(ValueError, match="confirm_single_val_pass"):
        evaluate_val_once(dataset_path, val_csv, confirm_single_val_pass=False)

    val_rep = evaluate_val_once(dataset_path, val_csv, confirm_single_val_pass=True)
    assert val_rep.n_total == len(val_cmp)
    assert val_rep.precision == pytest.approx(1.0)
    assert val_rep.recall == pytest.approx(1.0)

    sheet_out = tmp_path / "cli_sheet.csv"
    key_out = tmp_path / "cli_key.csv"
    assert (
        n2_main(
            [
                "export",
                "--dataset",
                str(dataset_path),
                "--out",
                str(sheet_out),
                "--key-out",
                str(key_out),
            ]
        )
        == 0
    )
    # Fill human labels matching rule_flagged for CLI score smoke check.
    with sheet_out.open("r", encoding="utf-8", newline="") as fh:
        srows = list(csv.DictReader(fh))
    with key_out.open("r", encoding="utf-8", newline="") as fh:
        krows = {r["row_id"]: r for r in csv.DictReader(fh)}
    for r in srows:
        r["ayrinti_odulu_var"] = krows[r["row_id"]]["rule_flagged"]
    with sheet_out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(srows[0].keys()))
        w.writeheader()
        w.writerows(srows)

    out_json = tmp_path / "score.json"
    assert (
        n2_main(
            ["score", "--sheet", str(sheet_out), "--key", str(key_out), "--out-json", str(out_json)]
        )
        == 0
    )
    score_data = json.loads(out_json.read_text(encoding="utf-8"))
    assert score_data["precision"] == pytest.approx(1.0)
