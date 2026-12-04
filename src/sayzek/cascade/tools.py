"""Deterministic OpenAI `tool_calls` JSON Schema validator (Faz 1.5)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, Field


class ToolValidationError(BaseModel):
    """Single schema validation failure on a generated `tool_calls` entry."""

    tool_index: int
    tool_name: str | None = None
    reason: str


class ToolValidationResult(BaseModel):
    """Aggregate validation verdict for all `tool_calls` in a completion response."""

    valid: bool
    n_tool_calls: int = Field(default=0, ge=0)
    errors: list[ToolValidationError] = Field(default_factory=list)


def _matches_json_type(value: Any, json_type: str) -> bool:
    if json_type == "string":
        return isinstance(value, str)
    if json_type == "boolean":
        return isinstance(value, bool)
    if json_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if json_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if json_type == "array":
        return isinstance(value, list)
    if json_type == "object":
        return isinstance(value, Mapping)
    if json_type == "null":
        return value is None
    return True


def _validate_schema_value(
    value: Any,
    schema: Mapping[str, Any],
    *,
    path: str,
) -> list[str]:
    errors: list[str] = []
    expected_type = schema.get("type")
    if isinstance(expected_type, str):
        if not _matches_json_type(value, expected_type):
            errors.append(f"{path}: expected type {expected_type!r}, got {type(value).__name__}")
            return errors
    elif isinstance(expected_type, list):
        type_names = [str(t) for t in expected_type]
        if not any(_matches_json_type(value, t) for t in type_names):
            errors.append(f"{path}: expected one of {type_names!r}, got {type(value).__name__}")
            return errors

    enum_vals = schema.get("enum")
    if isinstance(enum_vals, list) and value not in enum_vals:
        errors.append(f"{path}: value {value!r} not in enum {enum_vals!r}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = schema.get("minimum")
        if isinstance(minimum, (int, float)) and value < float(minimum):
            errors.append(f"{path}: {value} < minimum {minimum}")
        maximum = schema.get("maximum")
        if isinstance(maximum, (int, float)) and value > float(maximum):
            errors.append(f"{path}: {value} > maximum {maximum}")

    if isinstance(value, str):
        min_len = schema.get("minLength")
        if isinstance(min_len, int) and len(value) < min_len:
            errors.append(f"{path}: length {len(value)} < minLength {min_len}")
        max_len = schema.get("maxLength")
        if isinstance(max_len, int) and len(value) > max_len:
            errors.append(f"{path}: length {len(value)} > maxLength {max_len}")

    if isinstance(value, Mapping):
        props = schema.get("properties")
        prop_map: Mapping[str, Any] = props if isinstance(props, Mapping) else {}
        req = schema.get("required")
        if isinstance(req, list):
            for req_key in req:
                if str(req_key) not in value:
                    errors.append(f"{path}: missing required key {req_key!r}")
        if schema.get("additionalProperties") is False:
            extras = sorted(str(k) for k in value if str(k) not in prop_map)
            if extras:
                errors.append(f"{path}: unexpected properties {extras!r}")
        for key, val in value.items():
            sub_schema = prop_map.get(str(key))
            if isinstance(sub_schema, Mapping):
                errors.extend(_validate_schema_value(val, sub_schema, path=f"{path}.{key}"))

    if isinstance(value, list):
        min_items = schema.get("minItems")
        if isinstance(min_items, int) and len(value) < min_items:
            errors.append(f"{path}: len {len(value)} < minItems {min_items}")
        max_items = schema.get("maxItems")
        if isinstance(max_items, int) and len(value) > max_items:
            errors.append(f"{path}: len {len(value)} > maxItems {max_items}")
        item_schema = schema.get("items")
        if isinstance(item_schema, Mapping):
            for idx, elem in enumerate(value):
                errors.extend(_validate_schema_value(elem, item_schema, path=f"{path}[{idx}]"))

    return errors


def _extract_tool_registry(tools: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    registry: dict[str, Mapping[str, Any]] = {}
    for entry in tools:
        fn = entry.get("function")
        spec = fn if isinstance(fn, Mapping) else entry
        name = spec.get("name")
        if isinstance(name, str) and name:
            params = spec.get("parameters")
            registry[name] = params if isinstance(params, Mapping) else {"type": "object"}
    return registry


def _required_tool_name(tool_choice: Any) -> tuple[bool, str | None]:
    if tool_choice == "required":
        return True, None
    if isinstance(tool_choice, Mapping) and tool_choice.get("type") == "function":
        fn = tool_choice.get("function")
        if isinstance(fn, Mapping) and isinstance(fn.get("name"), str):
            return True, str(fn["name"])
    return False, None


def validate_tool_calls_against_schema(
    response_json: Mapping[str, Any],
    tools: Sequence[Mapping[str, Any]],
    *,
    tool_choice: Any = None,
) -> ToolValidationResult:
    """Validate response `tool_calls` against OpenAI function schemas; never returns invalid OK."""
    registry = _extract_tool_registry(tools)
    choices = response_json.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], Mapping):
        return ToolValidationResult(
            valid=False,
            n_tool_calls=0,
            errors=[ToolValidationError(tool_index=-1, reason="Missing completion choices[0]")],
        )

    message = choices[0].get("message")
    if not isinstance(message, Mapping):
        return ToolValidationResult(
            valid=False,
            n_tool_calls=0,
            errors=[ToolValidationError(tool_index=-1, reason="Missing choices[0].message")],
        )

    raw_calls = message.get("tool_calls")
    must_call, forced_name = _required_tool_name(tool_choice)
    if raw_calls is None or (isinstance(raw_calls, list) and not raw_calls):
        if must_call:
            return ToolValidationResult(
                valid=False,
                n_tool_calls=0,
                errors=[
                    ToolValidationError(
                        tool_index=-1,
                        tool_name=forced_name,
                        reason="tool_choice required a tool call, got none",
                    )
                ],
            )
        return ToolValidationResult(valid=True, n_tool_calls=0)

    if tool_choice == "none":
        return ToolValidationResult(
            valid=False,
            n_tool_calls=len(raw_calls) if isinstance(raw_calls, list) else 0,
            errors=[
                ToolValidationError(
                    tool_index=0,
                    reason="tool_choice='none' forbids returning tool_calls",
                )
            ],
        )

    if not isinstance(raw_calls, list):
        return ToolValidationResult(
            valid=False,
            n_tool_calls=0,
            errors=[ToolValidationError(tool_index=-1, reason="`tool_calls` must be a list")],
        )

    errors: list[ToolValidationError] = []
    for idx, call in enumerate(raw_calls):
        if not isinstance(call, Mapping):
            errors.append(ToolValidationError(tool_index=idx, reason="tool_call must be an object"))
            continue
        fn = call.get("function")
        if not isinstance(fn, Mapping):
            errors.append(
                ToolValidationError(tool_index=idx, reason="tool_call missing `function` object")
            )
            continue
        name = fn.get("name")
        if not isinstance(name, str) or name not in registry:
            errors.append(
                ToolValidationError(
                    tool_index=idx,
                    tool_name=str(name) if name is not None else None,
                    reason=f"Unknown or undeclared tool {name!r}",
                )
            )
            continue
        if forced_name is not None and name != forced_name:
            errors.append(
                ToolValidationError(
                    tool_index=idx,
                    tool_name=name,
                    reason=f"Expected forced tool {forced_name!r}, got {name!r}",
                )
            )

        raw_args = fn.get("arguments")
        # OpenAI requires `function.arguments` to be a JSON-encoded string; an already-decoded
        # object is a schema violation and must escalate instead of passing through (AUD-SEC-03).
        parsed_args: Any
        if isinstance(raw_args, str):
            try:
                parsed_args = json.loads(raw_args)
            except json.JSONDecodeError as exc:
                errors.append(
                    ToolValidationError(
                        tool_index=idx,
                        tool_name=name,
                        reason=f"Invalid JSON in arguments: {exc.msg}",
                    )
                )
                continue
        else:
            errors.append(
                ToolValidationError(
                    tool_index=idx,
                    tool_name=name,
                    reason="`function.arguments` must be a JSON string",
                )
            )
            continue

        if not isinstance(parsed_args, Mapping):
            errors.append(
                ToolValidationError(
                    tool_index=idx,
                    tool_name=name,
                    reason="Parsed `arguments` must be a JSON object",
                )
            )
            continue

        schema_errors = _validate_schema_value(parsed_args, registry[name], path="arguments")
        for msg in schema_errors:
            errors.append(ToolValidationError(tool_index=idx, tool_name=name, reason=msg))

    return ToolValidationResult(valid=not errors, n_tool_calls=len(raw_calls), errors=errors)
