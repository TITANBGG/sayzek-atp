"""TDD tests for Kart B: agent `state_match` scorer and oracle integration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sayzek.sim import RouteItem, score_item
from sayzek.store import OutputRecord

REPO_ROOT = Path(__file__).resolve().parents[2]
SMOKE_DATASET = REPO_ROOT / "data" / "routebench" / "smoke_train_50_v1_draft2.jsonl"


def _sample_tools() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "abone_dogrula",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "abone_no": {"type": "string"},
                        "aktif": {"type": "boolean"},
                        "adet": {"type": "integer"},
                    },
                    "required": ["abone_no"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "tarife_sorgula",
                "parameters": {
                    "type": "object",
                    "properties": {"abone_no": {"type": "string"}},
                    "required": ["abone_no"],
                    "additionalProperties": False,
                },
            },
        },
    ]


def _sample_gold() -> str:
    return json.dumps(
        {
            "expected_final_state": {
                "abone_dogrulandi": True,
                "abone_no": "A-1023",
                "mevcut_tarife": "T-200",
                "bakiye": 200.0,
                "etiketler": ["aktif", "bireysel"],
                "detay": {"il": "İzmir", "kod": None},
            },
            "expected_tool_trace": [
                {"name": "abone_dogrula", "arguments": {"abone_no": "A-1023"}},
                {"name": "tarife_sorgula", "arguments": {"abone_no": "A-1023"}},
            ],
        },
        ensure_ascii=False,
    )


def test_invalid_tool_calls_schema_always_scores_zero() -> None:
    """Invalid OpenAI `tool_calls` or JSON schema violation yields 0.0 even with matching text."""
    from sayzek.scoring.state_match import evaluate_state_match, state_match_score

    tools = _sample_tools()
    gold = _sample_gold()
    matching_state = json.dumps(json.loads(gold)["expected_final_state"], ensure_ascii=False)

    invalid_payloads: list[str] = [
        "{not-json",
        json.dumps({"not": "a_list"}),
        json.dumps(
            [{"id": "1", "type": "function", "function": {"name": "unknown_fn", "arguments": "{}"}}]
        ),
        # Missing required argument
        json.dumps(
            [
                {
                    "id": "1",
                    "type": "function",
                    "function": {"name": "abone_dogrula", "arguments": "{}"},
                }
            ]
        ),
        # Wrong argument type (string instead of integer)
        json.dumps(
            [
                {
                    "id": "1",
                    "type": "function",
                    "function": {
                        "name": "abone_dogrula",
                        "arguments": json.dumps({"abone_no": "A-1023", "adet": "iki"}),
                    },
                }
            ]
        ),
        # Non-string `arguments` object violates OpenAI schema
        json.dumps(
            [
                {
                    "id": "1",
                    "type": "function",
                    "function": {"name": "abone_dogrula", "arguments": {"abone_no": "A-1023"}},
                }
            ]
        ),
        # Malformed JSON inside arguments string
        json.dumps(
            [
                {
                    "id": "1",
                    "type": "function",
                    "function": {"name": "abone_dogrula", "arguments": "{bad"},
                }
            ]
        ),
    ]

    for bad_tc in invalid_payloads:
        res = evaluate_state_match(matching_state, gold, tools=tools, tool_calls_json=bad_tc)
        assert res.score == 0.0
        assert res.matched is False
        assert res.schema_valid is False
        assert state_match_score(matching_state, gold, tools=tools, tool_calls_json=bad_tc) == 0.0

    # Also test invalid tool_calls embedded directly in prediction JSON and without tools list.
    bad_embedded = json.dumps(
        {"tool_calls": {"not": "list"}, "final_state": json.loads(matching_state)}
    )
    assert evaluate_state_match(bad_embedded, gold, tools=tools).schema_valid is False
    assert state_match_score(bad_embedded, gold, tools=tools) == 0.0

    bad_no_tools = json.dumps([{"function": {"name": "abone_dogrula", "arguments": "[]"}}])
    res_no_tools = evaluate_state_match("", gold, tools=None, tool_calls_json=bad_no_tools)
    assert res_no_tools.score == 0.0
    assert res_no_tools.schema_valid is False


def test_exact_and_partial_final_state_scoring() -> None:
    """Exact state JSON yields 100.0; any partial/missing/extra/type mismatch yields 0.0."""
    from sayzek.scoring.state_match import evaluate_state_match, state_match_score

    tools = _sample_tools()
    gold = _sample_gold()
    expected = json.loads(gold)["expected_final_state"]

    # Direct state object, wrapped `final_state`, numeric 200 vs 200.0, NFD Turkish string.
    exact_wrapped = json.dumps({"final_state": {**expected, "bakiye": 200}}, ensure_ascii=False)
    res_exact = evaluate_state_match(exact_wrapped, gold, tools=tools)
    assert res_exact.score == 100.0
    assert res_exact.matched is True
    assert res_exact.mode == "state"
    assert res_exact.schema_valid is True

    # Gold answer JSON itself (`expected_final_state` + `expected_tool_trace`) scores 100.0.
    assert state_match_score(gold, gold, tools=tools) == 100.0

    # Partial: missing key
    missing_key = dict(expected)
    missing_key.pop("mevcut_tarife")
    assert state_match_score(json.dumps(missing_key), gold, tools=tools) == 0.0

    # Partial: extra key
    extra_key = {**expected, "extra": 1}
    assert state_match_score(json.dumps(extra_key), gold, tools=tools) == 0.0

    # Partial: wrong value
    wrong_val = {**expected, "mevcut_tarife": "T-999"}
    assert state_match_score(json.dumps(wrong_val), gold, tools=tools) == 0.0

    # Strict bool vs int (True != 1)
    bool_as_int = {**expected, "abone_dogrulandi": 1}
    assert state_match_score(json.dumps(bool_as_int), gold, tools=tools) == 0.0

    # Wrong list length
    short_list = {**expected, "etiketler": ["aktif"]}
    assert state_match_score(json.dumps(short_list), gold, tools=tools) == 0.0

    # Matching final_state + mismatched expected_tool_trace -> 0.0
    bad_trace_wrap = json.dumps(
        {
            "expected_final_state": expected,
            "expected_tool_trace": [{"name": "abone_dogrula", "arguments": {}}],
        }
    )
    assert state_match_score(bad_trace_wrap, gold, tools=tools) == 0.0


def test_single_turn_tool_calls_trace_exact_vs_partial() -> None:
    """Valid `tool_calls_json` scores 100.0 only when full ordered trace+args match exactly."""
    from sayzek.scoring.state_match import evaluate_state_match, state_match_score

    tools = _sample_tools()
    gold = _sample_gold()

    exact_calls = json.dumps(
        [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "abone_dogrula", "arguments": '{"abone_no": "A-1023"}'},
            },
            {
                "id": "c2",
                "type": "function",
                "function": {"name": "tarife_sorgula", "arguments": '{"abone_no": "A-1023"}'},
            },
        ]
    )
    res_exact = evaluate_state_match("", gold, tools=tools, tool_calls_json=exact_calls)
    assert res_exact.score == 100.0
    assert res_exact.matched is True
    assert res_exact.mode == "tool_trace"
    assert res_exact.schema_valid is True

    # Partial trace (only first step) -> 0.0
    partial_calls = json.dumps(
        [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "abone_dogrula", "arguments": '{"abone_no": "A-1023"}'},
            }
        ]
    )
    res_partial = evaluate_state_match("", gold, tools=tools, tool_calls_json=partial_calls)
    assert res_partial.score == 0.0
    assert res_partial.matched is False
    assert res_partial.schema_valid is True
    assert res_partial.mode == "tool_trace"

    # Plain prose / empty / invalid reference -> 0.0
    assert state_match_score("İşlem tamamlandı.", gold, tools=tools) == 0.0
    assert state_match_score("", "not-json") == 0.0


def test_score_item_and_smoke_agent_items_integration() -> None:
    """`score_item` handles `state_match` and scores all 10 smoke `agent` items cleanly."""
    from sayzek.sim.b0_b1 import extract_item_tools, load_route_items

    smoke_agents = [it for it in load_route_items(SMOKE_DATASET) if it.package == "agent"]
    assert len(smoke_agents) == 10

    for item in smoke_agents:
        assert item.scorer_type == "state_match"
        assert score_item(item, item.gold_answer) == 100.0
        assert score_item(item, "tamam", tool_calls_json=None) == 0.0
        assert (
            score_item(
                item, "", tool_calls_json='[{"function":{"name":"nonexistent","arguments":"{}"}}]'
            )
            == 0.0
        )
        # Smoke item's own gold expected_tool_trace as schema-valid tool_calls scores 100.0.
        gold_obj = json.loads(item.gold_answer)
        trace_calls = json.dumps(
            [
                {
                    "id": f"call-{idx}",
                    "type": "function",
                    "function": {
                        "name": step["name"],
                        "arguments": json.dumps(step["arguments"], ensure_ascii=False),
                    },
                }
                for idx, step in enumerate(gold_obj["expected_tool_trace"])
            ],
            ensure_ascii=False,
        )
        assert extract_item_tools(item) is not None
        assert score_item(item, "", tool_calls_json=trace_calls) == 100.0


def test_baseline_lookup_passes_tool_calls_json_to_score_item() -> None:
    """Offline `_score_for_item` passes `record.tool_calls_json` for `state_match` scoring."""
    from sayzek.sim.baselines import _score_for_item

    item = RouteItem(
        item_id="a1",
        package="agent",
        prompt="aboneyi doğrula",
        gold_answer=_sample_gold(),
        scorer_type="state_match",
        agent_spec={"tools": _sample_tools()},
        template_id="t1",
        source_group_id="g1",
    )
    exact_calls = json.dumps(
        [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "abone_dogrula", "arguments": '{"abone_no": "A-1023"}'},
            },
            {
                "id": "c2",
                "type": "function",
                "function": {"name": "tarife_sorgula", "arguments": '{"abone_no": "A-1023"}'},
            },
        ]
    )
    rec = OutputRecord(
        content_hash="h" * 64,
        item_id="a1",
        tier="small",
        model_name="m-s",
        model_revision="m-s@v",
        sampling_params_json="{}",
        repeat_idx=0,
        response_text="",
        tokens_in=10,
        tokens_out=5,
        latency_ms=10.0,
        schema_version=2,
        tool_calls_json=exact_calls,
    )
    assert _score_for_item(item, "small", 0, rec, None) == 100.0


def test_first_step_prefix_match_all_required_cases() -> None:
    """Kart G: `first_step` prefix rule covers all 7 synthetic `agent_spec` cases."""
    from sayzek.scoring.state_match import (
        evaluate_first_step_match,
        evaluate_state_match,
        first_step_match_score,
        state_match_score,
    )

    tools = _sample_tools()
    gold = _sample_gold()
    matching_state = json.dumps(json.loads(gold)["expected_final_state"], ensure_ascii=False)

    # 1. Correct single first call (prefix k=1) -> 100.0
    one_call = json.dumps(
        [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "abone_dogrula", "arguments": '{"abone_no": "A-1023"}'},
            }
        ]
    )
    res_one = evaluate_first_step_match("", gold, tools=tools, tool_calls_json=one_call)
    assert res_one.score == 100.0
    assert res_one.matched is True
    assert res_one.schema_valid is True
    assert res_one.mode == "first_step"
    assert first_step_match_score("", gold, tools=tools, tool_calls_json=one_call) == 100.0
    # Full trace scorer remains unchanged (0.0 for partial k=1 trace).
    assert state_match_score("", gold, tools=tools, tool_calls_json=one_call) == 0.0
    assert (
        evaluate_state_match("", gold, tools=tools, tool_calls_json=one_call).mode == "tool_trace"
    )

    # 2. Correct two-call prefix (prefix k=2) -> 100.0
    two_calls = json.dumps(
        [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "abone_dogrula", "arguments": '{"abone_no": "A-1023"}'},
            },
            {
                "id": "c2",
                "type": "function",
                "function": {"name": "tarife_sorgula", "arguments": '{"abone_no": "A-1023"}'},
            },
        ]
    )
    assert first_step_match_score("", gold, tools=tools, tool_calls_json=two_calls) == 100.0

    # 3. Correct first call + wrong second parallel call -> 0.0
    wrong_second = json.dumps(
        [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "abone_dogrula", "arguments": '{"abone_no": "A-1023"}'},
            },
            {
                "id": "c2",
                "type": "function",
                "function": {"name": "abone_dogrula", "arguments": '{"abone_no": "A-1023"}'},
            },
        ]
    )
    res_wrong_second = evaluate_first_step_match(
        "", gold, tools=tools, tool_calls_json=wrong_second
    )
    assert res_wrong_second.score == 0.0
    assert res_wrong_second.matched is False
    assert res_wrong_second.schema_valid is True

    # 4. Wrong argument on first call -> 0.0
    wrong_arg = json.dumps(
        [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "abone_dogrula", "arguments": '{"abone_no": "B-9999"}'},
            }
        ]
    )
    assert first_step_match_score("", gold, tools=tools, tool_calls_json=wrong_arg) == 0.0

    # 5. Response with no tool calls (plain text, empty list, or even matching state text) -> 0.0
    assert first_step_match_score("İşlem tamam", gold, tools=tools, tool_calls_json=None) == 0.0
    assert first_step_match_score(matching_state, gold, tools=tools, tool_calls_json="[]") == 0.0
    assert first_step_match_score(matching_state, gold, tools=tools) == 0.0

    # 6. Invalid schema (unknown tool, missing required arg, malformed JSON) -> 0.0
    bad_unknown = json.dumps(
        [{"id": "c1", "type": "function", "function": {"name": "yok_tool", "arguments": "{}"}}]
    )
    res_bad = evaluate_first_step_match("", gold, tools=tools, tool_calls_json=bad_unknown)
    assert res_bad.score == 0.0
    assert res_bad.schema_valid is False

    bad_missing = json.dumps(
        [{"id": "c1", "type": "function", "function": {"name": "abone_dogrula", "arguments": "{}"}}]
    )
    assert (
        evaluate_first_step_match("", gold, tools=tools, tool_calls_json=bad_missing).schema_valid
        is False
    )
    assert (
        evaluate_first_step_match("", gold, tools=tools, tool_calls_json="{bad").schema_valid
        is False
    )

    # 7. List longer than expected_tool_trace -> 0.0
    too_long = json.dumps(
        [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "abone_dogrula", "arguments": '{"abone_no": "A-1023"}'},
            },
            {
                "id": "c2",
                "type": "function",
                "function": {"name": "tarife_sorgula", "arguments": '{"abone_no": "A-1023"}'},
            },
            {
                "id": "c3",
                "type": "function",
                "function": {"name": "tarife_sorgula", "arguments": '{"abone_no": "A-1023"}'},
            },
        ]
    )
    res_long = evaluate_first_step_match("", gold, tools=tools, tool_calls_json=too_long)
    assert res_long.score == 0.0
    assert res_long.matched is False
    assert res_long.schema_valid is True
