"""Tests for the gold audit and the two sensitivity scenarios built on it."""

from __future__ import annotations

import json
from typing import Any

import pytest
from scripts.gold_scenarios import (
    Answer,
    GoldAudit,
    SecondLook,
    audit_agent,
    audit_classification,
    audit_numeric,
    extraction_accepts,
    label_accepts,
    numeric_accepts,
    scenario_rows,
    tier_gaps,
)

from sayzek.scoring.state_match import first_step_accepts, parse_step


def _tool(name: str, required: list[str], optional: tuple[str, ...] = ()) -> dict[str, Any]:
    kinds = {"include_history": "boolean", "quantity": "integer"}
    return {
        "type": "function",
        "function": {
            "name": name,
            "parameters": {
                "type": "object",
                "properties": {
                    arg: {"type": kinds.get(arg, "string")} for arg in [*required, *optional]
                },
                "required": required,
            },
        },
    }


TOOLS = [
    _tool("lookup", ["order_id"], ("depo_kodu", "include_history")),
    _tool("cancel", ["order_id", "reason"]),
    _tool("reserve", ["part_id", "quantity"]),
    _tool("notify", ["order_id", "message"]),
    _tool("flag", ["unit_id", "breach_code"]),
]
LOOKUP = ("lookup", {"order_id": "1"})
CANCEL = ("cancel", {"order_id": "1", "reason": "müşteri talebi"})
NOTIFY = ("notify", {"order_id": "1", "message": "İptal edildi"})
RESERVE = ("reserve", {"part_id": "P-1", "quantity": 2})


def _calls(*steps: tuple[str, dict[str, Any]]) -> str:
    return json.dumps(
        [
            {
                "id": f"c{i}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
            }
            for i, (name, args) in enumerate(steps)
        ],
        ensure_ascii=False,
    )


def _agent_accepts(
    calls: str | None,
    accepted: list[tuple[str, dict[str, Any]]],
    trace: list[tuple[str, dict[str, Any]]],
) -> bool:
    return first_step_accepts(calls, accepted=accepted, trace=trace, tools=TOOLS)


def test_label_scoring_accepts_every_defensible_option_and_nothing_else() -> None:
    options = ["Uygun", "Kısmen Uygun", "Belirsiz"]
    assert label_accepts("2) Kısmen Uygun", options, ["Uygun", "Kısmen Uygun"])
    assert label_accepts("1", options, ["Uygun", "Kısmen Uygun"])
    assert not label_accepts("Belirsiz", options, ["Uygun", "Kısmen Uygun"])


def test_numeric_scoring_accepts_other_recorded_readings_within_the_official_tolerance() -> None:
    assert numeric_accepts("31200", ["32640", "31200"])
    assert numeric_accepts("31.250", ["32640", "31200"])
    assert not numeric_accepts("31200", ["32640"])


def test_free_text_arguments_do_not_have_to_match() -> None:
    other = ("cancel", {"order_id": "1", "reason": "vazgeçti"})
    assert _agent_accepts(_calls(other), [CANCEL], [CANCEL, NOTIFY])
    wrong_id = ("cancel", {"order_id": "2", "reason": "müşteri talebi"})
    assert not _agent_accepts(_calls(wrong_id), [CANCEL], [CANCEL, NOTIFY])


def test_the_first_call_must_be_an_accepted_first_step() -> None:
    assert _agent_accepts(_calls(LOOKUP), [CANCEL, LOOKUP], [CANCEL, NOTIFY])
    assert not _agent_accepts(_calls(LOOKUP), [CANCEL], [CANCEL, LOOKUP])
    assert not _agent_accepts(_calls(NOTIFY, CANCEL), [CANCEL], [CANCEL, NOTIFY])
    assert not _agent_accepts(None, [CANCEL], [CANCEL])
    assert not _agent_accepts("[]", [CANCEL], [CANCEL])


def test_optional_arguments_are_compared_only_when_both_sides_give_them() -> None:
    gold = ("lookup", {"order_id": "1", "depo_kodu": "D1", "include_history": True})
    assert _agent_accepts(_calls(LOOKUP), [gold], [gold])
    history = ("lookup", {"order_id": "1", "include_history": False})
    assert _agent_accepts(_calls(history), [gold], [gold])
    assert _agent_accepts(_calls(gold), [LOOKUP], [LOOKUP])
    other_depot = ("lookup", {"order_id": "1", "depo_kodu": "D2"})
    assert not _agent_accepts(_calls(other_depot), [gold], [gold])


def test_an_argument_the_task_does_not_give_may_have_any_value() -> None:
    accepted = ("flag", {"unit_id": "KON-112"})
    call = ("flag", {"unit_id": "KON-112", "breach_code": "TEMP_HIGH"})
    assert _agent_accepts(_calls(call), [accepted], [LOOKUP])
    # The tool requires the argument, so a call without it is still invalid.
    assert not _agent_accepts(_calls(accepted), [accepted], [LOOKUP])


def test_later_calls_match_distinct_gold_steps_in_any_order() -> None:
    trace = [CANCEL, RESERVE, NOTIFY]
    assert _agent_accepts(_calls(CANCEL, NOTIFY, RESERVE), [CANCEL], trace)
    assert not _agent_accepts(_calls(CANCEL, NOTIFY, NOTIFY), [CANCEL], trace)
    assert not _agent_accepts(_calls(CANCEL, CANCEL), [CANCEL], trace)
    assert not _agent_accepts(_calls(CANCEL, LOOKUP), [CANCEL], trace)
    three = ("reserve", {"part_id": "P-1", "quantity": 3})
    assert not _agent_accepts(_calls(CANCEL, three), [CANCEL], trace)
    # An accepted alternative may be followed by the gold's own first step.
    assert _agent_accepts(_calls(LOOKUP, CANCEL), [CANCEL, LOOKUP], trace)


def test_extraction_uses_the_official_threshold_and_then_the_recorded_verdicts() -> None:
    verdicts = {"satın alma müdürü kerem alpay": True, "derya sarp": False}
    accepts = extraction_accepts
    assert accepts("Kerem Alpay.", "Kerem Alpay", verdicts, gold_is_wrong=False)
    assert accepts("Satın Alma Müdürü Kerem Alpay", "Kerem Alpay", verdicts, gold_is_wrong=False)
    assert not accepts("Derya Sarp", "Kerem Alpay", verdicts, gold_is_wrong=False)
    with pytest.raises(ValueError, match="No verdict"):
        accepts("Selin Kaya", "Kerem Alpay", verdicts, gold_is_wrong=False)


def test_a_wrong_extraction_gold_accepts_only_answers_with_a_verdict() -> None:
    verdicts = {"16 şubat": False, "15 şubat": True}
    assert not extraction_accepts("16 Şubat", "16 Şubat", verdicts, gold_is_wrong=True)
    assert extraction_accepts("15 Şubat", "16 Şubat", verdicts, gold_is_wrong=True)
    with pytest.raises(ValueError, match="No verdict"):
        extraction_accepts("16 Şubat 2025", "16 Şubat", {"16 şubat": False}, gold_is_wrong=True)


OPTIONS = ["Uygun", "Kısmen Uygun", "Belirsiz"]


def test_classification_status_follows_the_fixed_rules() -> None:
    def audit(gold: str, answer: Answer, look: SecondLook | None = None) -> GoldAudit:
        return audit_classification("q", gold, OPTIONS, answer, look)

    same = audit("Uygun", Answer("1", (), ""))
    assert (same.status, same.accepted, same.blind) == ("verified", ["Uygun"], True)
    other_defensible = audit("Uygun", Answer("1", ("3",), ""))
    assert other_defensible.status == "ambiguous"
    assert other_defensible.accepted == ["Uygun", "Belirsiz"]
    gold_among_others = audit("Belirsiz", Answer("1", ("3",), "Altınını önceden görmüştüm"))
    assert gold_among_others.status == "ambiguous"
    assert gold_among_others.accepted == ["Belirsiz", "Uygun"]
    assert not gold_among_others.blind
    wrong = audit("Belirsiz", Answer("1", ("2",), ""), SecondLook("yanlis", "gerekçe"))
    assert wrong.status == "wrong"
    assert wrong.accepted == ["Uygun", "Kısmen Uygun"]
    unclear = audit("Belirsiz", Answer("1", (), ""), SecondLook("belirsiz", "gerekçe"))
    assert (unclear.status, unclear.accepted) == ("ambiguous", ["Belirsiz", "Uygun"])
    with pytest.raises(ValueError, match="second look"):
        audit("Belirsiz", Answer("1", (), ""))


def test_agent_status_follows_the_fixed_rules() -> None:
    lookup, cancel = 'lookup {"order_id":"1"}', 'cancel {"order_id":"1"}'

    def audit(answer: Answer, look: SecondLook | None = None) -> GoldAudit:
        return audit_agent("q", LOOKUP, answer, look)

    assert audit(Answer(lookup, (), "")).status == "verified"
    assert audit(Answer(lookup, (cancel,), "")).status == "ambiguous"
    among_others = audit(Answer(cancel, (lookup,), ""))
    assert among_others.status == "ambiguous"
    assert [parse_step(step) for step in among_others.accepted] == [
        LOOKUP,
        ("cancel", {"order_id": "1"}),
    ]
    wrong = audit(Answer(cancel, (), ""), SecondLook("yanlis", "gerekçe"))
    assert (wrong.status, [parse_step(s)[0] for s in wrong.accepted]) == ("wrong", ["cancel"])
    with pytest.raises(ValueError, match="second look"):
        audit(Answer(cancel, (), ""))


@pytest.mark.parametrize(
    ("status", "other", "expected", "accepted"),
    [
        ("verified", {}, "verified", ["10"]),
        ("verified", {"okuma": "12"}, "ambiguous", ["10", "12"]),
        ("decided", {"okuma": "12"}, "ambiguous", ["10", "12"]),
        # Stage 01 settled these with a written reason; the other value stays on record.
        ("corrected", {"okuma": "12"}, "verified", ["10", "12"]),
    ],
)
def test_numeric_status_comes_from_the_stage_one_audit(
    status: str, other: dict[str, str], expected: str, accepted: list[str]
) -> None:
    row = {"item_id": "q", "status": status, "new_gold": "10", "other_readings": other}
    result = audit_numeric(row)
    assert (result.status, result.accepted) == (expected, accepted)


def _official(item_id: str, scores: dict[str, list[float]]) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "package": "classification",
        "scorer_type": "label",
        "scorer_version": "v1.4",
        "agent_scoring": "first_step",
        "status": "labeled",
        "oracle_label": "large",
        "non_monotonic": False,
        "sufficient_by_tier": {"small": False, "medium": False, "large": True},
        "repeat_scores_by_tier": scores,
    }


def test_scenarios_relabel_every_question_or_only_the_verified_ones() -> None:
    zero, full = [0.0] * 3, [100.0] * 3
    official = [
        _official("a", {"small": zero, "medium": zero, "large": full}),
        _official("b", {"small": zero, "medium": zero, "large": full}),
        {"item_id": "c", "package": "comparison", "status": "deferred"},
    ]
    audits = {
        "a": GoldAudit("a", "classification", "verified", ["x"], "", True),
        "b": GoldAudit("b", "classification", "ambiguous", ["x", "y"], "", True),
    }
    accepted = {
        ("b", "small"): [True, False, True],
        ("a", "large"): [True] * 3,
        ("b", "large"): [True] * 3,
    }

    def verdict(item_id: str, tier: str, repeat: int) -> bool:
        return accepted.get((item_id, tier), [False] * 3)[repeat]

    tolerant = {r["item_id"]: r for r in scenario_rows("T", official, audits, verdict)}
    assert set(tolerant) == {"a", "b", "c"}
    assert tolerant["c"] == official[2]  # unscored questions stay as they are
    assert tolerant["a"]["oracle_label"] == "large"
    assert tolerant["b"]["oracle_label"] == "small"
    assert tolerant["b"]["repeat_scores_by_tier"]["small"] == [100.0, 0.0, 100.0]
    assert tolerant["b"]["sufficient_by_tier"] == {"small": True, "medium": False, "large": True}
    assert tolerant["b"]["non_monotonic"] is True
    assert tolerant["b"]["gold_scenario"] == "T"
    strict = scenario_rows("K", official, audits, verdict)
    assert [r["item_id"] for r in strict] == ["a", "c"]
    assert official[1]["oracle_label"] == "large"  # the official rows are not changed


def test_tier_gap_is_the_paired_share_of_right_answers_per_package() -> None:
    zero, full, half = [0.0] * 3, [100.0] * 3, [100.0, 0.0, 0.0]
    rows = [
        _official("a", {"small": zero, "medium": zero, "large": full}),
        _official("b", {"small": full, "medium": zero, "large": full}),
        _official("c", {"small": half, "medium": zero, "large": zero}),
        {"item_id": "d", "package": "comparison", "status": "deferred"},
    ]

    gaps = tier_gaps(rows, {"a": "t1", "b": "t1", "c": "t2", "d": "t3"})

    assert list(gaps) == ["classification"]
    gap = gaps["classification"]
    assert (gap["n"], gap["clusters"]) == (3, 2)
    assert gap["mean"] == pytest.approx(-22.22, abs=0.01)
    assert gap["low"] == pytest.approx(-50.0)
    assert gap["high"] == pytest.approx(33.33, abs=0.01)
