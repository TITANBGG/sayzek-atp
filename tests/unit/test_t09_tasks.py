"""Train-only sampling, deterministic state transitions and offline step inference."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from scripts.build_t09_pilot import PILOT, TRAIN, build, select, train_items

from sayzek.sim.agent_steps import infer_agent_step, step_report
from sayzek.sim.agent_tools import ToolEpisode, reference_call
from sayzek.sim.splits import connected_component_ids


@pytest.mark.parametrize(
    ("roles", "tools", "step"),
    [
        ([], None, "planning"),
        (["system", "user"], [], "planning"),
        (["tool", "tool"], [], "observation"),
        (["tool", "tool"], [{}], "tool_call"),
        (["user"], [{}], "tool_call"),
        (["tool", "assistant"], None, "query"),
    ],
)
def test_steps(roles: list[str], tools: list[dict[str, Any]] | None, step: str) -> None:
    messages = [{"role": r} for r in roles]
    assert infer_agent_step(messages, tools) == step
    assert step_report(messages, tools, "hint") == (step, "hint")
    assert step_report(messages, tools, "bad\nhint") == (step, None)


@given(
    st.lists(st.one_of(st.none(), st.text(), st.dictionaries(st.text(), st.integers()))),
    st.one_of(st.none(), st.lists(st.integers())),
)
def test_total(messages: list[Any], tools: list[Any] | None) -> None:
    step = infer_agent_step(messages, tools)
    assert step in {"planning", "observation", "tool_call", "query"}
    assert step == infer_agent_step(messages, tools)


def rows() -> list[dict[str, Any]]:
    return [json.loads(line) for line in PILOT.read_text("utf-8").splitlines()]


def test_freeze_and_components() -> None:
    assert hashlib.sha256(PILOT.read_bytes()).hexdigest() == (
        "ed60d1fa0ff2219342c22a61d6b40022b4d6aa7246fc21c54a15f5749fc158fb"
    )
    tasks = rows()
    assert {t["split"] for t in tasks} == {"train"}
    assert len({t["item_id"] for t in tasks}) == len({t["template_id"] for t in tasks}) == 20
    assert len({t["component_id"] for t in tasks}) == 20
    assert Counter(len(t["agent_spec"]["expected_tool_trace"]) for t in tasks) == {
        2: 5,
        3: 5,
        4: 7,
        5: 3,
    }
    source = [{**t, "agent_spec_json": json.dumps(t["agent_spec"])} for t in tasks]
    parsed = train_items(source)
    assert len(set(connected_component_ids(parsed).values())) == 20
    assert select(parsed) == select(list(reversed(parsed)))
    with pytest.raises(ValueError):
        select(parsed[:2])
    for partition in ("test", "validation", "val"):
        with pytest.raises(ValueError, match="train"):
            train_items([{**source[0], "split": partition}])


def test_real_source_when_available(tmp_path: Path) -> None:
    out = tmp_path / "sample.jsonl"
    # CI does not ship the local release. Reject any substitute, even a valid subset.
    with pytest.raises(ValueError, match="SHA"):
        build(PILOT, out)
    if TRAIN.exists():
        build(TRAIN, out)
        assert out.read_bytes() == PILOT.read_bytes()
        with pytest.raises(FileExistsError):
            build(TRAIN, out)


def test_all_reference_traces() -> None:
    for task in rows():
        spec = task["agent_spec"]
        left, right = ToolEpisode(spec), ToolEpisode(spec)
        for i, step in enumerate(spec["expected_tool_trace"]):
            call = reference_call(step, i)
            assert left.execute(call) == right.execute(call)
            assert left.errors == 0
            if not left.done:
                assert left.score() == 0
        assert left.done and left.state == spec["expected_final_state"]
        assert left.score() == 100


def test_errors_and_limit() -> None:
    spec = next(t["agent_spec"] for t in rows() if len(t["agent_spec"]["expected_tool_trace"]) == 2)
    env = ToolEpisode(spec)
    before = env.state.copy()
    first, last = spec["expected_tool_trace"]
    bad = reference_call(first, 0)
    bad["function"]["arguments"] = "not JSON"
    for call, reason in [
        (reference_call({**first, "name": "invented"}, 0), "unknown_tool"),
        (bad, "invalid_schema"),
        (reference_call(last, 0), "unexpected_call"),
        (reference_call(first, 0), ""),
    ]:
        result = env.execute(call)
        if reason:
            assert result["error"] == reason and env.state == before
        else:
            assert "error" not in result
            assert set(result).isdisjoint(set(spec["expected_final_state"]) - set(env.state))
    assert env.errors == 3 and env.exhausted and not env.done
    assert env.execute(reference_call(last, 1)) == {"error": "step_limit"}
    assert env.errors == 4 and env.score() == 0
    with pytest.raises(ValueError):
        ToolEpisode({**spec, "expected_final_state": {"unexplained": True}})
