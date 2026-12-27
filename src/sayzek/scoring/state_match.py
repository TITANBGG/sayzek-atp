"""Deterministic `state_match` and Phase 1 `first_step` scorers for `agent` (Kart B/G, v1.3)."""

from __future__ import annotations

import json
import math
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field

from sayzek.cascade.tools import validate_tool_calls_against_schema

AgentScoringMode = Literal["first_step", "full_trace"]
Step = tuple[str, dict[str, Any]]

# Free text cannot be matched word for word; no task mentions include_history.
IGNORED_ARGUMENTS = frozenset(
    {
        *("aciklama", "body", "description", "gerekce", "iade_nedeni", "iptal_nedeni"),
        *("issue_description", "mesaj", "message", "neden", "note", "notes", "reason"),
        *("resolution_note", "scope", "subject", "include_history"),
    }
)


class StateMatchResult(BaseModel):
    """Structured `state_match` evaluation verdict for an `agent` item."""

    score: float
    matched: bool
    mode: Literal["state", "tool_trace", "first_step", "none"]
    schema_valid: bool
    reason: str
    schema_errors: list[str] = Field(default_factory=list)


def _json_exact_equal(actual: Any, expected: Any) -> bool:
    """Compare decoded JSON values strictly (distinguishing bools from ints, NFC strings)."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return math.isclose(float(actual), float(expected), rel_tol=1e-9, abs_tol=1e-9)
    if isinstance(actual, str) and isinstance(expected, str):
        return unicodedata.normalize("NFC", actual.strip()) == unicodedata.normalize(
            "NFC", expected.strip()
        )
    if isinstance(actual, list) and isinstance(expected, list):
        if len(actual) != len(expected):
            return False
        return all(_json_exact_equal(a, e) for a, e in zip(actual, expected, strict=True))
    if isinstance(actual, Mapping) and isinstance(expected, Mapping):
        if set(actual.keys()) != set(expected.keys()):
            return False
        return all(_json_exact_equal(actual[k], expected[k]) for k in expected)
    return actual is None and expected is None


def _parse_json_mapping(raw: str | Mapping[str, Any]) -> Mapping[str, Any] | None:
    if isinstance(raw, Mapping):
        return raw
    stripped = raw.strip()
    if not stripped.startswith("{"):
        return None
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return None
    return parsed if isinstance(parsed, Mapping) else None


def _extract_expected_trace(raw_trace: Any) -> list[tuple[str, dict[str, Any]]] | None:
    if not isinstance(raw_trace, list):
        return None
    steps: list[tuple[str, dict[str, Any]]] = []
    for entry in raw_trace:
        if not isinstance(entry, Mapping):
            return None
        name = entry.get("name")
        args = entry.get("arguments")
        if not isinstance(name, str) or not name or not isinstance(args, Mapping):
            return None
        steps.append((name, dict(args)))
    return steps


def _parse_reference(
    reference: str | Mapping[str, Any],
) -> tuple[Mapping[str, Any] | None, list[tuple[str, dict[str, Any]]] | None]:
    ref_obj = _parse_json_mapping(reference)
    if ref_obj is None:
        return None, None
    exp_state = ref_obj.get("expected_final_state")
    state_map = exp_state if isinstance(exp_state, Mapping) else None
    exp_trace = _extract_expected_trace(ref_obj.get("expected_tool_trace"))
    return state_map, exp_trace


def _parse_tool_calls_input(
    tool_calls_json: str | Sequence[Mapping[str, Any]] | None,
    pred_obj: Mapping[str, Any] | None,
) -> tuple[list[Any] | None, bool]:
    """Return `(raw_tool_calls, parse_ok)` from explicit `tool_calls_json` or embedded field."""
    if tool_calls_json is not None:
        if isinstance(tool_calls_json, str):
            try:
                parsed = json.loads(tool_calls_json)
            except ValueError:
                return None, False
            if not isinstance(parsed, list):
                return None, False
            return parsed, True
        return list(tool_calls_json), True
    if pred_obj is not None and "tool_calls" in pred_obj:
        embedded = pred_obj["tool_calls"]
        if not isinstance(embedded, list):
            return None, False
        return embedded, True
    return None, True


def _extract_actual_trace(raw_calls: Sequence[Any]) -> list[tuple[str, dict[str, Any]]] | None:
    """Decode OpenAI `tool_calls` entries, requiring valid function name and JSON object args."""
    steps: list[tuple[str, dict[str, Any]]] = []
    for call in raw_calls:
        if not isinstance(call, Mapping):
            return None
        fn = call.get("function")
        if not isinstance(fn, Mapping):
            return None
        name = fn.get("name")
        raw_args = fn.get("arguments")
        if not isinstance(name, str) or not name or not isinstance(raw_args, str):
            return None
        try:
            args = json.loads(raw_args)
        except ValueError:
            return None
        if not isinstance(args, Mapping):
            return None
        steps.append((name, dict(args)))
    return steps


def _traces_match(
    actual: Sequence[tuple[str, dict[str, Any]]],
    expected: Sequence[tuple[str, dict[str, Any]]],
) -> bool:
    if len(actual) != len(expected):
        return False
    return all(
        a_name == e_name and _json_exact_equal(a_args, e_args)
        for (a_name, a_args), (e_name, e_args) in zip(actual, expected, strict=True)
    )


def evaluate_state_match(
    prediction: str | Mapping[str, Any],
    reference: str | Mapping[str, Any],
    *,
    tools: Sequence[Mapping[str, Any]] | None = None,
    tool_calls_json: str | Sequence[Mapping[str, Any]] | None = None,
) -> StateMatchResult:
    """Score an `agent` response deterministically (100.0 on exact match, else 0.0).

    Enforces OpenAI `tool_calls` JSON Schema validation first when `tool_calls` are present:
    any schema violation yields `0.0` even if `prediction` text carries a matching state.
    """
    exp_state, exp_trace = _parse_reference(reference)
    if exp_state is None and not exp_trace:
        return StateMatchResult(
            score=0.0,
            matched=False,
            mode="none",
            schema_valid=True,
            reason="invalid_reference",
        )

    pred_obj = _parse_json_mapping(prediction)
    raw_calls, calls_ok = _parse_tool_calls_input(tool_calls_json, pred_obj)
    if not calls_ok:
        return StateMatchResult(
            score=0.0,
            matched=False,
            mode="tool_trace",
            schema_valid=False,
            reason="invalid_tool_calls_json",
        )

    if raw_calls:
        if tools:
            validation = validate_tool_calls_against_schema(
                {"choices": [{"message": {"tool_calls": raw_calls}}]},
                tools,
            )
            if not validation.valid:
                return StateMatchResult(
                    score=0.0,
                    matched=False,
                    mode="tool_trace",
                    schema_valid=False,
                    reason="tool_calls_schema_invalid",
                    schema_errors=[err.reason for err in validation.errors],
                )
        parsed_trace = _extract_actual_trace(raw_calls)
        if parsed_trace is None:
            return StateMatchResult(
                score=0.0,
                matched=False,
                mode="tool_trace",
                schema_valid=False,
                reason="tool_calls_schema_invalid",
            )
    else:
        parsed_trace = None

    if pred_obj is not None and exp_state is not None:
        actual_state: Mapping[str, Any] | None = None
        if isinstance(pred_obj.get("final_state"), Mapping):
            actual_state = pred_obj["final_state"]
        elif isinstance(pred_obj.get("expected_final_state"), Mapping):
            actual_state = pred_obj["expected_final_state"]
        elif "tool_calls" not in pred_obj and "expected_tool_trace" not in pred_obj:
            actual_state = pred_obj

        if actual_state is not None:
            state_ok = _json_exact_equal(actual_state, exp_state)
            trace_ok = True
            if "expected_tool_trace" in pred_obj and exp_trace is not None:
                pred_trace = _extract_expected_trace(pred_obj.get("expected_tool_trace"))
                trace_ok = pred_trace is not None and _traces_match(pred_trace, exp_trace)
            if state_ok and trace_ok:
                return StateMatchResult(
                    score=100.0,
                    matched=True,
                    mode="state",
                    schema_valid=True,
                    reason="exact_state_match",
                )
            return StateMatchResult(
                score=0.0,
                matched=False,
                mode="state",
                schema_valid=True,
                reason="partial_state_match",
            )

    if parsed_trace is not None and exp_trace is not None:
        if _traces_match(parsed_trace, exp_trace):
            return StateMatchResult(
                score=100.0,
                matched=True,
                mode="tool_trace",
                schema_valid=True,
                reason="exact_tool_trace_match",
            )
        return StateMatchResult(
            score=0.0,
            matched=False,
            mode="tool_trace",
            schema_valid=True,
            reason="partial_or_mismatched_tool_trace",
        )

    return StateMatchResult(
        score=0.0,
        matched=False,
        mode="none",
        schema_valid=True,
        reason="missing_tool_calls_and_state",
    )


def state_match_score(
    prediction: str | Mapping[str, Any],
    reference: str | Mapping[str, Any],
    *,
    tools: Sequence[Mapping[str, Any]] | None = None,
    tool_calls_json: str | Sequence[Mapping[str, Any]] | None = None,
) -> float:
    """Return 100.0 on schema-valid exact state/trace match, else 0.0."""
    return evaluate_state_match(
        prediction,
        reference,
        tools=tools,
        tool_calls_json=tool_calls_json,
    ).score


def evaluate_first_step_match(
    prediction: str | Mapping[str, Any],
    reference: str | Mapping[str, Any],
    *,
    tools: Sequence[Mapping[str, Any]] | None = None,
    tool_calls_json: str | Sequence[Mapping[str, Any]] | None = None,
) -> StateMatchResult:
    """Score single-turn `agent` first-step `tool_calls` via strict prefix matching (Karar 2a).

    Validates `tool_calls` against `tools` (when provided) and OpenAI call shape first.
    Scores `100.0` iff non-empty `tool_calls` has length `k <= len(expected_tool_trace)`
    and matches `expected_tool_trace[:k]` in tool name and exact arguments (`_json_exact_equal`).
    """
    _, exp_trace = _parse_reference(reference)
    if not exp_trace:
        return StateMatchResult(
            score=0.0,
            matched=False,
            mode="none",
            schema_valid=True,
            reason="invalid_reference",
        )

    pred_obj = _parse_json_mapping(prediction)
    raw_calls, calls_ok = _parse_tool_calls_input(tool_calls_json, pred_obj)
    if not calls_ok:
        return StateMatchResult(
            score=0.0,
            matched=False,
            mode="first_step",
            schema_valid=False,
            reason="invalid_tool_calls_json",
        )

    if not raw_calls:
        return StateMatchResult(
            score=0.0,
            matched=False,
            mode="first_step",
            schema_valid=True,
            reason="missing_tool_calls",
        )

    if tools:
        validation = validate_tool_calls_against_schema(
            {"choices": [{"message": {"tool_calls": raw_calls}}]},
            tools,
        )
        if not validation.valid:
            return StateMatchResult(
                score=0.0,
                matched=False,
                mode="first_step",
                schema_valid=False,
                reason="tool_calls_schema_invalid",
                schema_errors=[err.reason for err in validation.errors],
            )

    parsed_trace = _extract_actual_trace(raw_calls)
    if parsed_trace is None:
        return StateMatchResult(
            score=0.0,
            matched=False,
            mode="first_step",
            schema_valid=False,
            reason="tool_calls_schema_invalid",
        )

    k = len(parsed_trace)
    if k > len(exp_trace):
        return StateMatchResult(
            score=0.0,
            matched=False,
            mode="first_step",
            schema_valid=True,
            reason="tool_calls_longer_than_expected",
        )

    if _traces_match(parsed_trace, exp_trace[:k]):
        return StateMatchResult(
            score=100.0,
            matched=True,
            mode="first_step",
            schema_valid=True,
            reason="exact_first_step_prefix_match",
        )

    return StateMatchResult(
        score=0.0,
        matched=False,
        mode="first_step",
        schema_valid=True,
        reason="mismatched_first_step_prefix",
    )


def first_step_match_score(
    prediction: str | Mapping[str, Any],
    reference: str | Mapping[str, Any],
    *,
    tools: Sequence[Mapping[str, Any]] | None = None,
    tool_calls_json: str | Sequence[Mapping[str, Any]] | None = None,
) -> float:
    """Return 100.0 on schema-valid exact first-step prefix `tool_calls` match, else 0.0."""
    return evaluate_first_step_match(
        prediction,
        reference,
        tools=tools,
        tool_calls_json=tool_calls_json,
    ).score


def _step_matches(call: Step, expected: Step) -> bool:
    """Compare a schema-valid call: an argument given by one side only is optional or not given."""
    if call[0] != expected[0]:
        return False
    return all(
        _json_exact_equal(call[1][name], value)
        for name, value in expected[1].items()
        if name in call[1] and name not in IGNORED_ARGUMENTS
    )


def _take(pool: list[Step], call: Step) -> bool:
    """Remove the first gold step this call matches."""
    for index, step in enumerate(pool):
        if _step_matches(call, step):
            del pool[index]
            return True
    return False


def first_step_accepts(
    tool_calls_json: str | None,
    *,
    accepted: Sequence[Step],
    trace: Sequence[Step],
    tools: Sequence[Mapping[str, Any]],
) -> bool:
    """Accept a defensible first call followed only by distinct gold steps, in any order."""
    try:
        calls = json.loads(tool_calls_json) if tool_calls_json else []
    except ValueError:
        return False
    if not isinstance(calls, list) or not calls:
        return False
    response = {"choices": [{"message": {"tool_calls": calls}}]}
    if not validate_tool_calls_against_schema(response, tools).valid:
        return False
    steps = _extract_actual_trace(calls)
    if not steps or not any(_step_matches(steps[0], step) for step in accepted):
        return False
    pool = list(trace)
    _take(pool, steps[0])
    return all(_take(pool, step) for step in steps[1:])


def parse_step(text: str) -> Step:
    """Split `tool {json arguments}`."""
    name, _, arguments = text.partition(" ")
    parsed = json.loads(arguments)
    if not isinstance(parsed, dict):
        msg = f"Not a tool step: {text}"
        raise ValueError(msg)
    return name, parsed


def gold_trace(gold_answer: str) -> list[Step]:
    """Return the expected tool steps of an `agent` gold."""
    _, trace = _parse_reference(gold_answer)
    if not trace:
        msg = "The gold has no readable tool trace"
        raise ValueError(msg)
    return trace
