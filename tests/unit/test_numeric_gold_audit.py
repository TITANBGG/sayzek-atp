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
FIXED = RB / "train_val_1750_v1_draft4_numfix2.jsonl"
AUDIT = RB / "numeric_gold_audit_v1_draft4_numfix2.jsonl"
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
# The question allows several answers; the gold is the option applied from decision file 20.
DECIDED = {
    "018-01": ("20.1", "10", "11"),
    "024-06": ("20.2", "56", "-56"),
    "024-07": ("20.2", "40", "-40"),
    "039-03": ("20.3", "475.20", "756.80"),
    "039-04": ("20.3", "302.40", "327.60"),
    "039-05": ("20.3", "438.90", "617.10"),
    "051-06": ("20.4", "703.80", "1593"),
    "051-07": ("20.4", "1003.20", "2196"),
    "051-08": ("20.4", "1504.80", "3294"),
    "066-03": ("20.5", "16.60", "12.60"),
    "066-04": ("20.5", "3.67", "1.67"),
    "080-06": ("20.6", "30", "31"),
    "080-07": ("20.6", "91", "93"),
    "080-08": ("20.6", "46", "48"),
    "082-06": ("20.1", "15080", "320"),
    "082-07": ("20.1", "22830", "390"),
    "082-08": ("20.1", "19860", "300"),
}
# The question has no single answer until its text is fixed, so it leaves the dataset.
EXCLUDED = {
    "014-05": "20.8",
    "014-07": "20.8",
    "014-08": "20.8",
    "049-06": "20.9",
    "049-07": "20.9",
    "049-08": "20.9",
    "057-06": "20.10",
    "057-07": "20.10",
    "057-08": "20.10",
    "062-05": "20.11",
    "066-06": "20.7",
    "066-07": "20.7",
    "066-08": "20.7",
    "067-07": "20.12",
    "067-08": "20.12",
    "073-06": "20.13",
    "073-07": "20.13",
    "073-08": "20.13",
}
# Decision items whose stored gold fits no reading of the question at all.
FITS_NO_READING = {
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
    assert by_status["decided"] == set(DECIDED)
    assert by_status["excluded"] == set(EXCLUDED)
    assert len(by_status["verified"]) == 392 - 39 - 17 - 18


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
    assert set(CORRECTED) | FITS_NO_READING <= checked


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


@pytest.mark.parametrize("short_id", sorted(DECIDED))
def test_decided_gold_is_the_option_from_the_decision_file(
    short_id: str, records: dict[str, Any]
) -> None:
    record = records[short_id]
    assert (record.decision, record.old_gold, record.new_gold) == DECIDED[short_id]


def test_excluded_questions_have_no_gold(records: dict[str, Any]) -> None:
    assert {k: records[k].decision for k in EXCLUDED} == EXCLUDED
    assert all(records[k].new_gold is None for k in EXCLUDED)


def test_decisions_cover_only_questions_with_several_readings(records: dict[str, Any]) -> None:
    assert {k for k, r in records.items() if r.decision} == set(DECIDED) | set(EXCLUDED)
    for short_id in {*DECIDED, *EXCLUDED}:
        record = records[short_id]
        readings = {record.solution, *record.other_readings.values()}
        assert len(readings) > 1, short_id
        assert (record.old_gold not in readings) == (short_id in FITS_NO_READING), short_id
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


def test_new_dataset_differs_only_by_the_audit_outcomes() -> None:
    assert hashlib.sha256(SRC.read_bytes()).hexdigest() == SRC_SHA256
    assert b"\r" not in FIXED.read_bytes()
    rows = [json.loads(line) for line in SRC.read_text(encoding="utf-8").splitlines()]
    kept = [row for row in rows if _short(row["item_id"]) not in EXCLUDED]
    fixed = [json.loads(line) for line in FIXED.read_text(encoding="utf-8").splitlines()]
    assert (len(rows), len(fixed)) == (1768, 1750)
    changed = {}
    for old, new in zip(kept, fixed, strict=True):
        if old == new:
            continue
        changed[_short(old["item_id"])] = (old.pop("gold_answer"), new.pop("gold_answer"))
        assert old == new
    assert changed == CORRECTED | {k: (old, new) for k, (_, old, new) in DECIDED.items()}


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


# --- New oracle labels ------------------------------------------------------------

ANSWERS = {
    # Small tier answers the corrected value; the old gold called the item unsolvable.
    "rb1-num-050-06": {"small": "3 3 8", "medium": "5 2 3", "large": "3 3 3"},
    # Unchanged gold: medium is the cheapest sufficient tier before and after.
    "rb1-num-048-01": {"small": "34 34 35", "medium": "35 35 1", "large": "35 35 35"},
    # Decided gold 320: only the large tier answers it.
    "rb1-num-082-06": {"small": "300 300 300", "medium": "1 1 1", "large": "320 320 320"},
    # Excluded question: counted before, absent from the new labels.
    "rb1-num-049-06": {"small": "960000 960000 1", "medium": "1 1 1", "large": "1 1 1"},
}
OLD_LABELS = {
    "rb1-num-050-06": "unsolvable",
    "rb1-num-048-01": "medium",
    "rb1-num-082-06": "unsolvable",
    "rb1-num-049-06": "small",
}
OLD_SCORES = {
    "rb1-num-050-06": {"small": [0, 0, 0], "medium": [0, 0, 0], "large": [0, 0, 0]},
    "rb1-num-048-01": {"small": [0, 0, 100], "medium": [100, 100, 0], "large": [100, 100, 100]},
    "rb1-num-082-06": {"small": [0, 0, 0], "medium": [0, 0, 0], "large": [0, 0, 0]},
    "rb1-num-049-06": {"small": [100, 100, 0], "medium": [0, 0, 0], "large": [0, 0, 0]},
}
SPLITS = {item_id: "train" for item_id in ANSWERS} | {"rb1-num-050-06": "validation"}
# A row of another package must be copied as it is.
OTHER_ROW = {"item_id": "rb1-ext-001-01", "package": "extraction", "oracle_label": "small"}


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
    numeric = [
        {
            "item_id": item_id,
            "package": "numeric",
            "oracle_label": label,
            "non_monotonic": label == "small",  # small is enough, medium is not
            "sufficient_by_tier": {t: sum(s) >= 200 for t, s in OLD_SCORES[item_id].items()},
            "repeat_scores_by_tier": OLD_SCORES[item_id],
            "content_hashes_by_tier": {
                tier: [f"{item_id}/{tier}/{r}" for r in range(3)] for tier in ANSWERS[item_id]
            },
        }
        for item_id, label in OLD_LABELS.items()
    ]
    return [OTHER_ROW, *numeric]


def _relabel_records(records: dict[str, Any]) -> list[Any]:
    return [records[_short(item_id)] for item_id in ANSWERS]


def test_relabel_rewrites_only_rows_with_a_new_gold(records: dict[str, Any]) -> None:
    from scripts.fix_numeric_golds import relabel

    rows, _ = relabel(_relabel_records(records), _outputs(), _official())

    old = {row["item_id"]: row for row in _official()}
    new = {row["item_id"]: row for row in rows}
    assert list(new) == [item_id for item_id in old if item_id != "rb1-num-049-06"]
    assert new["rb1-ext-001-01"] == OTHER_ROW
    assert new["rb1-num-048-01"] == old["rb1-num-048-01"]
    assert new["rb1-num-050-06"] == old["rb1-num-050-06"] | {
        "oracle_label": "small",
        "non_monotonic": True,
        "sufficient_by_tier": {"small": True, "medium": False, "large": True},
        "repeat_scores_by_tier": {
            "small": [100, 100, 0],
            "medium": [0, 0, 100],
            "large": [100, 100, 100],
        },
    }
    assert new["rb1-num-082-06"]["oracle_label"] == "large"


def test_label_effect_compares_before_and_after(records: dict[str, Any]) -> None:
    from scripts.fix_numeric_golds import relabel

    _, effect = relabel(_relabel_records(records), _outputs(), _official())

    assert effect["transitions"] == {"unsolvable -> large": 1, "unsolvable -> small": 1}
    assert effect["excluded_old_labels"] == {"small": 1}
    assert effect["changed_labels"][0] == {
        "item_id": "rb1-num-050-06",
        "split": "validation",
        "old_gold": "9",
        "new_gold": "3",
        "before": "unsolvable",
        "after": "small",
    }
    views = effect["views"]["all"]
    assert {name: view["n"] for name, view in views.items()} == {
        "before": 4,
        "after": 3,
        "undecided_before": 2,
        "undecided_after": 2,
    }
    assert views["before"]["labels"] == {"small": 1, "medium": 1, "large": 0, "unsolvable": 2}
    assert views["after"]["labels"] == {"small": 1, "medium": 1, "large": 1, "unsolvable": 0}
    assert views["after"]["mean_score"]["large"] == pytest.approx(100)
    assert views["undecided_after"]["labels"]["large"] == 0
    assert effect["views"]["validation"]["after"]["n"] == 1


def test_relabel_needs_the_official_labels_reproduced(records: dict[str, Any]) -> None:
    from scripts.fix_numeric_golds import relabel

    for field, wrong in (
        ("oracle_label", "large"),
        ("repeat_scores_by_tier", OLD_SCORES["rb1-num-048-01"]),
    ):
        official = _official()
        official[1][field] = wrong
        with pytest.raises(ValueError, match="official label not reproduced for rb1-num-050-06"):
            relabel(_relabel_records(records), _outputs(), official)


def test_relabel_rejects_outputs_of_another_run(records: dict[str, Any]) -> None:
    from scripts.fix_numeric_golds import relabel

    outputs = _outputs()
    outputs[0]["content_hash"] = "other-run"
    with pytest.raises(ValueError, match="content hash mismatch for rb1-num-050-06/small"):
        relabel(_relabel_records(records), outputs, _official())


def test_labels_command_writes_a_new_directory_once(
    records: dict[str, Any], tmp_path: Path
) -> None:
    from scripts.fix_numeric_golds import main

    def write(name: str, rows: list[Any]) -> Path:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        return path

    audit = write("audit.jsonl", [r.model_dump() for r in _relabel_records(records)])
    labels = write("oracle_labels.jsonl", _official())
    write("outputs/train.jsonl", [r for r in _outputs() if r["split"] == "train"])
    write("outputs/validation.jsonl", [r for r in _outputs() if r["split"] == "validation"])
    out_dir = tmp_path / "labels"
    args = ["labels", "--audit", str(audit), "--labels", str(labels)]
    args += ["--outputs-dir", str(tmp_path / "outputs"), "--out-dir", str(out_dir)]

    assert main(args) == 0
    effect = json.loads((out_dir / "label_effect.json").read_text(encoding="utf-8"))
    assert effect["transitions"] == {"unsolvable -> large": 1, "unsolvable -> small": 1}
    lines = (out_dir / "oracle_labels.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["oracle_label"] for line in lines] == [
        "small",
        "small",
        "medium",
        "large",
    ]
    assert main(args) == 1
