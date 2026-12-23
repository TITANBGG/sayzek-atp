"""Tests for the audit of the comparison golds and rubric lines."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest
from scripts.comparison_audit import (
    ComparisonAudit,
    agreement,
    audit_question,
    build_records,
    carry_over,
    main,
    n2_label,
    rule_effect,
    short_answer_score,
    summarize,
)
from scripts.rubric_detail_bias_rule import evaluate_val_once

from sayzek.sim.b0_b1 import RouteItem

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs/reports/olcumler/2026-12-23-1.2-altin-kontrolu"
DATA = ROOT / "data/routebench/train_val_1750_v1_draft4_numfix2.jsonl"
AUDIT = ROOT / "data/routebench/comparison_audit_v1_draft4_numfix2.jsonl"


def _decision(codes: str, gold: str = "dogru", **extra: str) -> dict[str, str]:
    row = {"item_id": "q1", "altin": gold, "maddeler": codes, "sonuc_maddede_yok": "", "not": ""}
    return {**row, **extra}


def _record(codes: str, gold: str = "dogru", item_id: str = "q1") -> ComparisonAudit:
    n_lines = len(codes.replace("*", ""))
    return audit_question(_decision(codes, gold, item_id=item_id), n_lines, seen_before=False)


def _item(
    item_id: str,
    n_lines: int,
    difficulty: str = "easy",
    *,
    group: str | None = None,
    rubric: list[str] | None = None,
) -> RouteItem:
    row: dict[str, Any] = {
        "item_id": item_id,
        "package": "comparison",
        "prompt": f"[Kaynak 1 — A] Metin.\nSoru: Hangisi daha ucuz? {item_id}",
        "gold_answer": "- A",
        "scorer_type": "rubric",
        "template_id": "t",
        "source_group_id": group or item_id,
        "difficulty": difficulty,
        "rubric": rubric or [f"Madde {i}" for i in range(n_lines)],
    }
    return RouteItem.model_validate(row)


def _write_items(path: Path, items: list[RouteItem]) -> Path:
    path.write_text("".join(item.model_dump_json() + "\n" for item in items), encoding="utf-8")
    return path


def test_codes_become_classes_and_only_required_lines_keep_weight() -> None:
    record = audit_question(_decision("gdirty"), 6, seen_before=True)

    assert record.lines == (
        *("gerekli", "destek", "istenmeyen", "istenmeyen", "tartismali", "yanlis"),
    )
    assert record.weights == (1, 0, 0, 0, 0, 0)
    assert record.repeats_question == (4,)
    assert record.seen_before is True


def test_lines_to_reword_are_the_wrong_ones_and_those_that_punish_a_true_statement() -> None:
    record = _record("gg*gy")

    assert record.lines == ("gerekli", "gerekli", "gerekli", "yanlis")
    assert record.reword == (2, 4)


@pytest.mark.parametrize(
    ("gold", "expected_class", "main_result_wrong"),
    [
        ("dogru", "dogru", False),
        ("belirsiz", "belirsiz", False),
        ("yanlis", "yanlis", True),
        ("yanlis+", "yanlis", False),
    ],
)
def test_wrong_gold_keeps_whether_its_main_result_is_wrong(
    gold: str, expected_class: str, main_result_wrong: bool
) -> None:
    record = _record("gg", gold)

    assert record.gold == expected_class
    assert record.main_result_wrong is main_result_wrong


@pytest.mark.parametrize(
    ("decision", "n_lines", "message"),
    [
        (_decision("ggg"), 4, "3 codes for 4 rubric lines"),
        (_decision("gx"), 2, "Unreadable line codes"),
        (_decision("gg", "iyi"), 2, "Unknown gold class"),
    ],
)
def test_unusable_decisions_are_refused(
    decision: dict[str, str], n_lines: int, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        audit_question(decision, n_lines, seen_before=False)


def test_every_comparison_question_needs_exactly_one_decision() -> None:
    items = {"q1": _item("q1", 2), "q2": _item("q2", 2)}
    first, second = _decision("gg"), _decision("gd", item_id="q2")

    records = build_records([second, first], items, seen_before={"q2"})
    assert [(r.item_id, r.seen_before) for r in records] == [("q1", False), ("q2", True)]

    with pytest.raises(ValueError, match="q2"):
        build_records([first], items, seen_before=set())
    with pytest.raises(ValueError, match="Two decisions for q1"):
        build_records([first, first, second], items, seen_before=set())


def test_short_answer_meets_only_the_named_classes() -> None:
    record = _record("ggdi")

    assert short_answer_score(record, {"gerekli"}) == 50.0
    assert short_answer_score(record, {"gerekli", "destek"}) == 75.0


def test_repeated_question_lines_can_be_counted_as_met() -> None:
    record = _record("ggri")

    assert short_answer_score(record, {"gerekli"}) == 50.0
    assert short_answer_score(record, {"gerekli"}, repeats_met=True) == 75.0


def test_summary_counts_right_short_answers_that_fail() -> None:
    records = [
        _record("ggggi", item_id="q1"),  # 80 points, still passes
        _record("gggd", item_id="q2"),  # passes only with the supporting value
        _record("dii", item_id="q3"),  # no required line at all
        _record("gy", "yanlis", item_id="q4"),
    ]
    items = {r.item_id: _item(r.item_id, len(r.lines)) for r in records}
    items["q4"] = _item("q4", 2, "hard")

    total = summarize(records, items)["all"]
    assert total["questions"] == 4
    assert total["gold"] == {"dogru": 3, "yanlis": 1}
    assert total["lines"] == {"gerekli": 8, "destek": 2, "istenmeyen": 3, "yanlis": 1}
    assert total["fails"] == {"required": 3, "with_support": 2, "with_support_and_repeats": 2}
    assert total["fails_right_gold"] == {
        "required": 2,
        "with_support": 1,
        "with_support_and_repeats": 1,
    }
    assert total["no_required_line"] == 1
    assert total["reword_lines"] == 1

    by_difficulty = summarize(records, items)
    assert by_difficulty["easy"]["questions"] == 3
    assert by_difficulty["hard"]["fails"]["with_support"] == 1


def test_summary_tells_how_little_it_takes_to_fail() -> None:
    records = [
        _record("gggi", item_id="q1"),  # one unmet line of four: 75 points
        _record("ggggg", item_id="q2"),  # could miss one line and still pass
        _record("ggii", item_id="q3"),  # two unmet lines
    ]
    items = {r.item_id: _item(r.item_id, len(r.lines)) for r in records}

    total = summarize(records, items)["all"]

    assert total["one_miss_fails"] == 2
    assert total["fails"]["with_support"] == 2
    assert total["fails_by_one_line"] == 1


def test_summary_counts_a_question_that_needs_a_new_line_once() -> None:
    decisions = [
        _decision("di", item_id="q1", sonuc_maddede_yok="1"),  # both reasons
        _decision("di", item_id="q2"),  # no required line
        _decision("gg", "belirsiz", item_id="q3", sonuc_maddede_yok="1"),  # no line asks the result
        _decision("gg", "yanlis", item_id="q4"),
    ]
    items = {d["item_id"]: _item(d["item_id"], 2) for d in decisions}
    records = build_records(decisions, items, seen_before=set())

    total = summarize(records, items)["all"]

    assert (total["no_required_line"], total["result_in_no_line"]) == (2, 2)
    assert total["needs_new_line"] == 3
    assert total["defective_gold"] == 2


def test_carried_over_interval_resamples_source_groups_not_questions() -> None:
    # Every group holds one failing and one passing question, so any draw of groups gives 50 %.
    records = [_record(codes, item_id=f"{g}-{codes}") for g in "abcd" for codes in ("gi", "gg")]
    items = {r.item_id: _item(r.item_id, 2, group=r.item_id[0]) for r in records}

    result = carry_over(records, items, 260)

    assert result["groups"] == 4
    assert (result["share"], result["low"], result["high"]) == (0.5, 0.5, 0.5)
    assert (result["questions"], result["expected_low"], result["expected_high"]) == (260, 130, 130)


def test_rule_effect_counts_repaired_questions_and_lost_required_lines() -> None:
    source_line = "Kaynak 3'te de teyit edildiği belirtilir"
    records = [
        _record("gi", item_id="q1"),
        _record("gg", item_id="q2"),
        _record("gi", item_id="q3"),
    ]
    items = {
        "q1": _item("q1", 2, rubric=["A daha ucuzdur", source_line]),  # rule drops the right line
        "q2": _item("q2", 2, rubric=["A daha ucuzdur", source_line]),  # rule drops a required line
        "q3": _item("q3", 2, rubric=["A daha ucuzdur", "B daha pahalıdır"]),  # rule sees nothing
    }

    effect = rule_effect(records, items)

    assert effect["fails"]["with_support"] == 1
    assert effect["required_lines_dropped"] == 1


@pytest.mark.parametrize(("codes", "label"), [("gi", 1), ("gr", 1), ("gdty", 0)])
def test_n2_label_is_an_unasked_line(codes: str, label: int) -> None:
    assert n2_label(_record(codes)) == label


def test_validation_labels_fit_the_single_measurement_of_rule_n2(tmp_path: Path) -> None:
    items = [_item("q1", 2), _item("q2", 2)]
    data = _write_items(tmp_path / "validation.jsonl", items)
    audit = tmp_path / "audit.jsonl"
    rows = [_record("gi", item_id="q1"), _record("gg", item_id="q2"), _record("g", item_id="q3")]
    audit.write_text("".join(json.dumps(r.to_row()) + "\n" for r in rows), encoding="utf-8")
    out = tmp_path / "labels.csv"

    main(["labels", "--data", str(data), "--audit", str(audit), "--out", str(out)])

    report = evaluate_val_once(data, out, confirm_single_val_pass=True, only_val_items=True)
    assert (report.n_total, report.actual_positive) == (2, 1)


def test_agreement_uses_only_the_questions_with_an_older_label() -> None:
    records = [
        _record("gi", item_id="q1"),
        _record("gg", item_id="q2"),
        _record("gi", item_id="q3"),
    ]

    result = agreement(records, {"q1": 1, "q2": 1})

    assert result["questions"] == 2
    assert result["both_one"] == 1
    assert result["only_old"] == 1
    assert result["only_new"] == 0
    assert result["agreement"] == 0.5
    assert result["only_old_ids"] == ["q2"]


def test_committed_audit_is_the_frozen_decisions_checked_against_the_data(tmp_path: Path) -> None:
    out = tmp_path / "audit.jsonl"

    main(
        [
            "build",
            *("--data", str(DATA)),
            *("--decisions", str(REPORT / "karsilastirma_kararlar_claude.csv")),
            *("--answers", str(REPORT / "karsilastirma_okuma_claude.csv")),
            *("--out", str(out)),
        ]
    )

    rebuilt = out.read_text(encoding="utf-8").splitlines()
    assert rebuilt == AUDIT.read_text(encoding="utf-8").splitlines()
    assert len(rebuilt) == 392


def test_subsets_are_summarized_next_to_the_whole(tmp_path: Path) -> None:
    items = [_item("q1", 2), _item("q2", 2)]
    data = _write_items(tmp_path / "data.jsonl", items)
    part = _write_items(tmp_path / "part.jsonl", items[1:])
    audit = tmp_path / "audit.jsonl"
    rows = [_record("gg", item_id="q1"), _record("gi", item_id="q2")]
    audit.write_text("".join(json.dumps(r.to_row()) + "\n" for r in rows), encoding="utf-8")
    out = tmp_path / "summary.json"

    main(
        [
            "summary",
            *("--data", str(data)),
            *("--audit", str(audit)),
            *("--subset", f"dogrulama={part}"),
            *("--out", str(out)),
        ]
    )

    summary = json.loads(out.read_text(encoding="utf-8"))
    assert summary["tum"]["all"]["fails"]["required"] == 1
    assert summary["dogrulama"]["all"]["questions"] == 1
    assert summary["dogrulama"]["all"]["fails"]["required"] == 1


def test_questions_not_seen_in_earlier_work_are_summarized_apart(tmp_path: Path) -> None:
    data = _write_items(tmp_path / "data.jsonl", [_item("q1", 2), _item("q2", 2)])
    rows = [
        audit_question(_decision("gg", item_id="q1"), 2, seen_before=True),
        audit_question(_decision("gi", item_id="q2"), 2, seen_before=False),
    ]
    audit = tmp_path / "audit.jsonl"
    audit.write_text("".join(json.dumps(r.to_row()) + "\n" for r in rows), encoding="utf-8")
    out = tmp_path / "summary.json"

    main(
        [
            "summary",
            *("--data", str(data)),
            *("--audit", str(audit)),
            *("--carry-over-to", "10"),
            *("--out", str(out)),
        ]
    )

    summary = json.loads(out.read_text(encoding="utf-8"))
    assert summary["tum"]["all"]["questions"] == 2
    assert summary["gorulmemis"]["all"]["questions"] == 1
    assert summary["gorulmemis"]["all"]["fails"]["required"] == 1
    assert summary["aktarim"]["questions"] == 10


def test_rule_is_measured_only_on_the_named_questions(tmp_path: Path) -> None:
    source_line = "Kaynak 3'te de teyit edildiği belirtilir"
    items = [_item(i, 2, rubric=["A daha ucuzdur", source_line]) for i in ("q1", "q2")]
    data = _write_items(tmp_path / "data.jsonl", items)
    train = _write_items(tmp_path / "train.jsonl", items[:1])
    audit = tmp_path / "audit.jsonl"
    rows = [_record("gi", item_id="q1"), _record("gg", item_id="q2")]
    audit.write_text("".join(json.dumps(r.to_row()) + "\n" for r in rows), encoding="utf-8")
    out = tmp_path / "rule.json"

    main(
        [
            "rule",
            *("--data", str(data)),
            *("--audit", str(audit)),
            *("--measure-on", str(train)),
            *("--out", str(out)),
        ]
    )

    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["measured"]["n_total"] == 1
    assert result["measured"]["precision"] == 1.0
    assert result["effect"]["required_lines_dropped"] == 1


def test_old_labels_are_read_from_the_reviewed_sheet(tmp_path: Path) -> None:
    sheet = tmp_path / "old.csv"
    with sheet.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["row_id", "item_id", "ayrinti_odulu_var"])
        writer.writerow(["R1", "q1", "1"])
    audit = tmp_path / "audit.jsonl"
    audit.write_text(json.dumps(_record("gi").to_row()) + "\n", encoding="utf-8")
    out = tmp_path / "agreement.json"

    main(["agreement", "--audit", str(audit), "--old-labels", str(sheet), "--out", str(out)])

    assert json.loads(out.read_text(encoding="utf-8"))["agreement"] == 1.0
