"""Tests for the candidate data version and for scoring with several accepted answers."""

from __future__ import annotations

import json
from typing import Any

import pytest
from scripts.build_draft5 import comparison_question, scored_question
from scripts.comparison_audit import ComparisonAudit
from scripts.comparison_fixes import Fix
from scripts.gold_scenarios import GoldAudit, Status

from sayzek.sim.b0_b1 import RouteItem, score_item

SCORERS = {
    "extraction": "em_f1",
    "numeric": "numeric",
    "classification": "label",
    "agent": "state_match",
    "comparison": "rubric",
}
READ = {"name": "oku", "arguments": {"no": "7"}}
MARK = {"name": "isaretle", "arguments": {"no": "7", "kod": "K"}}


def _row(package: str, gold: str, prompt: str = "soru", **extra: Any) -> dict[str, Any]:
    return {
        "item_id": "x",
        "package": package,
        "prompt": prompt,
        "gold_answer": gold,
        "scorer_type": SCORERS[package],
        "template_id": "t",
        "source_group_id": "g",
        **extra,
    }


def _audit(package: str, status: Status, *accepted: str) -> GoldAudit:
    return GoldAudit("x", package, status, list(accepted), "", blind=True)


def _score(row: dict[str, Any], text: str, calls: list[dict[str, Any]] | None = None) -> float:
    raw = None
    if calls is not None:
        raw = json.dumps(
            [
                {
                    "id": str(n),
                    "type": "function",
                    "function": {
                        "name": call["name"],
                        "arguments": json.dumps(call["arguments"]),
                    },
                }
                for n, call in enumerate(calls)
            ]
        )
    return score_item(RouteItem.model_validate(row), text, tool_calls_json=raw)


def test_every_accepted_label_counts() -> None:
    row = _row("classification", "Kabul", "Seçenekler: 1) Kabul  2) Red  3) Bekle\nMetin: ...")
    new = scored_question(row, _audit("classification", "ambiguous", "Kabul", "Red"), "")
    assert new["gold_answer"] == "Kabul"
    assert [_score(new, text) for text in ("Kabul", "Red", "3")] == [100.0, 100.0, 0.0]
    assert _score(row, "Red") == 0.0  # the old data version is scored as before


def test_wrong_label_gold_is_replaced() -> None:
    row = _row("classification", "Kabul", "Seçenekler: 1) Kabul  2) Red\nMetin: ...")
    new = scored_question(row, _audit("classification", "wrong", "Red"), "Red")
    assert new["gold_answer"] == "Red"
    assert _score(new, "Kabul") == 0.0


def test_every_accepted_number_counts() -> None:
    new = scored_question(_row("numeric", "10"), _audit("numeric", "ambiguous", "10", "12"), "")
    assert [_score(new, text) for text in ("10", "12", "14")] == [100.0, 100.0, 0.0]


def test_extraction_follows_the_content_rule_not_the_recorded_answers() -> None:
    row = _row("extraction", "15 iş günü", "Metin: Süre 15 iş günüdür.\nSoru: Süre kaç iş günü?")
    new = scored_question(row, _audit("extraction", "verified", "15 iş günü", "on beş"), "")
    assert new["accepted_answers"] == ["15 iş günü"]
    assert [_score(new, text) for text in ("15", "20 iş günü")] == [100.0, 0.0]
    assert _score(row, "15") < 80.0


def test_wrong_extraction_gold_needs_a_right_answer() -> None:
    row, audit = _row("extraction", "14 Mart"), _audit("extraction", "wrong", "19 Mart'ta")
    assert scored_question(row, audit, "19 Mart")["accepted_answers"] == ["19 Mart"]
    with pytest.raises(ValueError, match="no right answer"):
        scored_question(row, audit, "")


def test_wrong_agent_gold_starts_with_the_accepted_step() -> None:
    tools = [
        {
            "type": "function",
            "function": {
                "name": step["name"],
                "parameters": {
                    "type": "object",
                    "properties": {arg: {"type": "string"} for arg in step["arguments"]},
                    "required": list(step["arguments"]),
                },
            },
        }
        for step in (READ, MARK)
    ]
    row = _row(
        "agent",
        json.dumps({"expected_tool_trace": [READ, MARK]}),
        agent_spec={"tools": tools},
    )
    new = scored_question(row, _audit("agent", "wrong", 'isaretle {"no":"7"}'), "")
    assert json.loads(new["gold_answer"])["expected_tool_trace"] == [MARK, READ]
    assert _score(new, "", [MARK, READ]) == 100.0
    assert _score(new, "", [READ, MARK]) == 0.0
    assert _score(new, "") == 0.0

    added = scored_question(row, _audit("agent", "wrong", 'kontrol {"no":"7"}'), "")
    steps = json.loads(added["gold_answer"])["expected_tool_trace"]
    assert [step["name"] for step in steps] == ["kontrol", "oku", "isaretle"]


def test_comparison_lines_get_new_texts_and_weights() -> None:
    record = ComparisonAudit(
        "x",
        "yanlis",
        True,
        ("gerekli", "istenmeyen", "yanlis"),
        (1, 0, 0),
        (),
        (3,),
        False,
        "",
        False,
    )
    fixes = [
        Fix("x", "altin", None, "yanlis_altin", "eski", "yeni"),
        Fix("x", "degistir", 3, "yanlis_madde", "c", "C"),
    ]
    new = comparison_question(_row("comparison", "eski", rubric=["a", "b", "c"]), record, fixes)
    assert (new["gold_answer"], new["rubric"]) == ("yeni", ["a", "b", "C"])
    assert new["rubric_weights"] == [1, 0, 1]
    assert "accepted_answers" not in new


def test_accepted_answers_do_not_apply_to_rubrics() -> None:
    with pytest.raises(ValueError, match="does not apply"):
        _score(_row("comparison", "a", rubric=["a"], accepted_answers=["a"]), "a")
