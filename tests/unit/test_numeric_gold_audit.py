"""Regression tests for the numeric golds of the TR-RouteBench train/validation split.

`v1_draft4` stored wrong golds because the template formulas were never checked against the
question text. Every numeric question is now solved a second time, from its text, in
`scripts.numeric_gold_solutions`. These tests fail when a stored gold and that solution disagree
or when a new template has no second solution. The expected values below were written by hand.
Only train/validation data is read.
"""

from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from sayzek.scoring import numeric_tolerance_score
from sayzek.sim.b0_b1 import RouteItem, load_route_items
from sayzek.sim.routebench import format_gold_number

RB = Path(__file__).resolve().parents[2] / "data/routebench"
SRC = RB / "train_val_1768_v1_draft4.jsonl"
FIXED = RB / "train_val_1768_v1_draft4_numfix1.jsonl"
AUDIT = RB / "numeric_gold_audit_v1_draft4_numfix1.jsonl"
SRC_SHA256 = "4f365674ddfd74f37f4d3b08b28a9e3a6f33c4282af48560bfb4ebe4c582a10e"

CORRECTED = {
    "016-03": ("8", "-8"),
    "016-04": ("1", "-1"),
    "016-05": ("5.50", "-5.50"),
    "018-03": ("32", "400"),
    "018-04": ("29", "300"),
    "018-05": ("2", "100"),
    "018-06": ("49", "600"),
    "018-07": ("43", "400"),
    "018-08": ("24", "200"),
    "022-01": ("83.30", "83.33"),
    "022-06": ("3", "3.04"),
    "022-07": ("3.20", "3.24"),
    "022-08": ("8.10", "8.05"),
    "033-01": ("10900", "11100"),
    "033-07": ("273060", "280998"),
    "034-06": ("472", "468"),
    "034-07": ("664", "660"),
    "039-06": ("842.40", "725.40"),
    "039-07": ("642.60", "773.10"),
    "039-08": ("718.08", "753.28"),
    "042-06": ("844", "900"),
    "042-07": ("641", "675"),
    "042-08": ("1110", "1200"),
    "050-06": ("9", "3"),
    "050-07": ("11", "6"),
    "050-08": ("6", "5"),
    "065-06": ("93360", "81360"),
    "066-05": ("13", "12"),
    "067-06": ("9675", "9900"),
    "078-03": ("37", "72"),
    "078-04": ("26.90", "41.90"),
    "078-05": ("15.45", "25.45"),
    "080-01": ("9", "10"),
    "080-02": ("9", "10"),
    "082-01": ("9650", "170"),
    "082-02": ("19240", "280"),
    "082-03": ("14430", "180"),
    "082-04": ("22250", "240"),
    "082-05": ("16830", "240"),
}
# The ±1% scoring tolerance hid these four; comparing at two decimals finds them.
HIDDEN_BY_TOLERANCE = {"022-01", "022-08", "034-06", "034-07"}
# The stored gold fits no reading of the question; the right value depends on the reading.
PENDING_WRONG = {
    "014-07",
    "014-08",
    "039-03",
    "039-04",
    "039-05",
    "057-06",
    "057-07",
    "057-08",
    "066-03",
    "066-04",
    "066-06",
    "066-07",
    "066-08",
    "082-06",
    "082-07",
    "082-08",
}
# The question allows several answers and the stored gold is one of them.
PENDING_AMBIGUOUS = {
    "014-05",
    "018-01",
    "024-06",
    "024-07",
    "049-06",
    "049-07",
    "049-08",
    "051-06",
    "051-07",
    "051-08",
    "062-05",
    "067-07",
    "067-08",
    "073-06",
    "073-07",
    "073-08",
    "080-06",
    "080-07",
    "080-08",
}
# 212.5 and 237.5 works: the stored gold keeps the whole number.
WHOLE_COUNTS = {"008-01", "008-05"}


def _short(item_id: str) -> str:
    return item_id.removeprefix("rb1-num-")


@pytest.fixture(scope="module")
def numeric_items() -> dict[str, RouteItem]:
    return {_short(it.item_id): it for it in load_route_items(SRC) if it.scorer_type == "numeric"}


@pytest.fixture(scope="module")
def records(numeric_items: dict[str, RouteItem]) -> dict[str, Any]:
    from scripts.fix_numeric_golds import audit_numeric_golds

    return {_short(r.item_id): r for r in audit_numeric_golds(list(numeric_items.values()))}


def test_question_numbers_reads_turkish_formats() -> None:
    from scripts.numeric_gold_solutions import question_numbers

    text = "Puant (18:00-22:00) 2,80 TL/kWh; 6.000 kWh'yi aşarsa 20% ceza, fire %15,00 ve 7°C."
    assert question_numbers(text) == [Fraction(14, 5), 6000, 20, 15, 7]


def test_every_numeric_question_has_an_independent_solution(
    numeric_items: dict[str, RouteItem],
) -> None:
    from scripts.numeric_gold_solutions import SOLUTIONS, solve, variant_key

    assert len(numeric_items) == 392
    assert {variant_key(it) for it in numeric_items.values()} == set(SOLUTIONS)
    for item in numeric_items.values():
        solve(item)


def test_new_template_without_a_solution_is_rejected(numeric_items: dict[str, RouteItem]) -> None:
    from scripts.numeric_gold_solutions import solve

    unknown = numeric_items["016-03"].model_copy(update={"template_id": "rb1_num_t999"})
    with pytest.raises(ValueError, match="no independent solution for 999m"):
        solve(unknown)


@pytest.mark.parametrize("short_id", sorted(CORRECTED))
def test_known_wrong_gold_is_corrected(short_id: str, records: dict[str, Any]) -> None:
    record = records[short_id]
    assert record.status == "corrected"
    assert (record.old_gold, record.new_gold) == CORRECTED[short_id]
    assert record.note


def test_statuses_match_the_hand_written_lists(records: dict[str, Any]) -> None:
    by_status: dict[str, set[str]] = {}
    for short_id, record in records.items():
        by_status.setdefault(record.status, set()).add(short_id)
    assert by_status["corrected"] == set(CORRECTED)
    assert by_status["pending_wrong"] == PENDING_WRONG
    assert by_status["pending_ambiguous"] == PENDING_AMBIGUOUS
    assert len(by_status["verified"]) == 392 - 39 - 16 - 19


def test_verified_golds_equal_the_solution_exactly(records: dict[str, Any]) -> None:
    verified = {k: r for k, r in records.items() if r.status == "verified"}
    assert {k for k, r in verified.items() if r.old_gold != r.solution} == WHOLE_COUNTS
    assert all(r.new_gold == r.old_gold for r in verified.values())


def test_scoring_tolerance_hides_only_the_four_listed_errors(records: dict[str, Any]) -> None:
    hidden = {
        k for k in CORRECTED if numeric_tolerance_score(records[k].new_gold, records[k].old_gold)
    }
    assert hidden == HIDDEN_BY_TOLERANCE


def test_documented_faulty_formula_reproduces_the_stored_golds(
    numeric_items: dict[str, RouteItem],
) -> None:
    from scripts.fix_numeric_golds import DEFECTS
    from scripts.numeric_gold_solutions import question_numbers, variant_key

    checked = set()
    for short_id, item in numeric_items.items():
        defect = DEFECTS.get(variant_key(item))
        if defect is None:
            continue
        stored = format_gold_number(float(defect.faulty(*question_numbers(item.prompt))))
        assert stored == item.gold_answer, short_id
        checked.add(short_id)
    assert set(CORRECTED) | PENDING_WRONG <= checked


def test_corrected_answer_does_not_depend_on_the_reading(records: dict[str, Any]) -> None:
    """Only 082 medium has a second reading, and the question's wording rules it out."""
    disputed = {
        k
        for k in CORRECTED
        if any(
            not numeric_tolerance_score(value, records[k].new_gold)
            for value in records[k].other_readings.values()
        )
    }
    assert disputed == {"082-03", "082-04", "082-05"}


def test_pending_golds_stay_unchanged_and_really_depend_on_the_reading(
    records: dict[str, Any],
) -> None:
    for short_id in PENDING_WRONG | PENDING_AMBIGUOUS:
        record = records[short_id]
        readings = {record.solution, *record.other_readings.values()}
        assert record.new_gold == record.old_gold
        assert len(readings) > 1, short_id
        assert (record.old_gold in readings) == (short_id in PENDING_AMBIGUOUS), short_id
        assert record.note


@pytest.mark.parametrize(
    ("short_id", "gold"),
    [
        ("048-01", "36"),  # no defect is documented for this template
        ("016-03", "9"),  # the documented defect gives 8, so this would be another error
        ("008-01", "213"),  # 212.5 works: only the stored whole number 212 is accepted
    ],
)
def test_undocumented_mismatch_stops_the_audit(
    short_id: str, gold: str, numeric_items: dict[str, RouteItem]
) -> None:
    from scripts.fix_numeric_golds import audit_numeric_golds

    broken = numeric_items[short_id].model_copy(update={"gold_answer": gold})
    with pytest.raises(ValueError, match=f"rb1-num-{short_id}: gold {gold}, solution"):
        audit_numeric_golds([broken])


def test_fixed_dataset_changes_only_the_corrected_golds() -> None:
    assert hashlib.sha256(SRC.read_bytes()).hexdigest() == SRC_SHA256
    assert b"\r" not in FIXED.read_bytes()
    old_lines = SRC.read_text(encoding="utf-8").splitlines()
    new_lines = FIXED.read_text(encoding="utf-8").splitlines()
    changed = {}
    for old_line, new_line in zip(old_lines, new_lines, strict=True):
        if old_line == new_line:
            continue
        old, new = json.loads(old_line), json.loads(new_line)
        changed[_short(old["item_id"])] = (old.pop("gold_answer"), new.pop("gold_answer"))
        assert old == new
    assert changed == CORRECTED


def test_committed_files_equal_a_fresh_build(tmp_path: Path) -> None:
    from scripts.fix_numeric_golds import main

    dst, audit = tmp_path / "data.jsonl", tmp_path / "audit.jsonl"
    args = ["build", "--src", str(SRC), "--dst", str(dst), "--audit-out", str(audit)]
    assert main(args) == 0
    assert dst.read_bytes() == FIXED.read_bytes()
    assert audit.read_bytes() == AUDIT.read_bytes()


def test_build_refuses_to_overwrite_the_source(tmp_path: Path) -> None:
    from scripts.fix_numeric_golds import main

    src = tmp_path / "data.jsonl"
    src.write_bytes(SRC.read_bytes())
    args = ["build", "--src", str(src), "--dst", str(src), "--audit-out", str(tmp_path / "a")]
    assert main(args) == 1
    assert hashlib.sha256(src.read_bytes()).hexdigest() == SRC_SHA256


# --- Effect on oracle labels ------------------------------------------------------

ANSWERS = {
    # Small tier answers the corrected value; the old gold called the item unsolvable.
    "rb1-num-050-06": {"small": "3 3 8", "medium": "5 2 3", "large": "3 3 3"},
    # Unchanged gold: medium is the cheapest sufficient tier before and after.
    "rb1-num-048-01": {"small": "34 34 35", "medium": "35 35 1", "large": "35 35 35"},
    # Pending question: counted with the old gold, dropped in the "without_pending" view.
    "rb1-num-082-06": {"small": "300 300 300", "medium": "1 1 1", "large": "320 320 320"},
}
SPLITS = {"rb1-num-050-06": "validation", "rb1-num-048-01": "train", "rb1-num-082-06": "train"}


def _outputs() -> list[dict[str, Any]]:
    return [
        {
            "item_id": item_id,
            "split": SPLITS[item_id],
            "tier": tier,
            "repeat_idx": repeat,
            "response_text": text,
            "content_hash": f"{item_id}/{tier}/{repeat}",
        }
        for item_id, tiers in ANSWERS.items()
        for tier, answers in tiers.items()
        for repeat, text in enumerate(answers.split())
    ]


def _official() -> list[dict[str, Any]]:
    labels = {
        "rb1-num-050-06": "unsolvable",
        "rb1-num-048-01": "medium",
        "rb1-num-082-06": "unsolvable",
    }
    return [
        {
            "item_id": item_id,
            "package": "numeric",
            "oracle_label": label,
            "content_hashes_by_tier": {
                tier: [f"{item_id}/{tier}/{r}" for r in range(3)] for tier in ANSWERS[item_id]
            },
        }
        for item_id, label in labels.items()
    ]


def _effect_records(records: dict[str, Any]) -> list[Any]:
    return [records[_short(item_id)] for item_id in ANSWERS]


def test_label_effect_compares_before_and_after(records: dict[str, Any]) -> None:
    from scripts.fix_numeric_golds import label_effect

    effect = label_effect(_effect_records(records), _outputs(), _official())

    assert effect["transitions"] == {"unsolvable -> small": 1}
    assert effect["changed_labels"] == [
        {
            "item_id": "rb1-num-050-06",
            "split": "validation",
            "old_gold": "9",
            "new_gold": "3",
            "before": "unsolvable",
            "after": "small",
        }
    ]
    everything = effect["views"]["all"]["all_items"]
    assert everything["n"] == 3
    assert everything["before"]["labels"] == {"small": 0, "medium": 1, "large": 0, "unsolvable": 2}
    assert everything["after"]["labels"] == {"small": 1, "medium": 1, "large": 0, "unsolvable": 1}
    assert everything["after"]["mean_score"]["large"] == pytest.approx(200 / 3)
    without_pending = effect["views"]["all"]["without_pending"]
    assert without_pending["n"] == 2
    assert without_pending["after"]["labels"]["unsolvable"] == 0
    assert effect["views"]["validation"]["all_items"]["n"] == 1


def test_label_effect_needs_the_official_labels_reproduced(records: dict[str, Any]) -> None:
    from scripts.fix_numeric_golds import label_effect

    official = _official()
    official[0]["oracle_label"] = "large"
    with pytest.raises(ValueError, match="official label not reproduced for rb1-num-050-06"):
        label_effect(_effect_records(records), _outputs(), official)


def test_label_effect_rejects_outputs_of_another_run(records: dict[str, Any]) -> None:
    from scripts.fix_numeric_golds import label_effect

    outputs = _outputs()
    outputs[0]["content_hash"] = "other-run"
    with pytest.raises(ValueError, match="content hash mismatch for rb1-num-050-06/small"):
        label_effect(_effect_records(records), outputs, _official())


def test_labels_command_writes_a_new_directory_once(
    records: dict[str, Any], tmp_path: Path
) -> None:
    from scripts.fix_numeric_golds import main

    def write(name: str, rows: list[Any]) -> Path:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        return path

    audit = write("audit.jsonl", [r.model_dump() for r in _effect_records(records)])
    labels = write("oracle_labels.jsonl", _official())
    write("outputs/train.jsonl", [r for r in _outputs() if r["split"] == "train"])
    write("outputs/validation.jsonl", [r for r in _outputs() if r["split"] == "validation"])
    out_dir = tmp_path / "effect"
    args = ["labels", "--audit", str(audit), "--labels", str(labels)]
    args += ["--outputs-dir", str(tmp_path / "outputs"), "--out-dir", str(out_dir)]

    assert main(args) == 0
    effect = json.loads((out_dir / "label_effect.json").read_text(encoding="utf-8"))
    assert effect["transitions"] == {"unsolvable -> small": 1}
    assert main(args) == 1
