"""Unit tests for the extended 5-package RouteItem schema and scorer guards."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sayzek.sim.b0_b1 import RouteItem, load_route_items, score_item
from sayzek.store import compute_output_key

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "data" / "schema" / "route_item.schema.json"
PILOT_PATH = REPO_ROOT / "data" / "pilot" / "route_pilot.jsonl"


def _base_item(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "item_id": "rb1-ext-001-01",
        "package": "extraction",
        "prompt": "Metin: Kurgu şirketi kuruldu.\nSoru: Ne zaman?",
        "gold_answer": "2026",
        "scorer_type": "em_f1",
        "template_id": "rb1_ext_t001",
        "source_group_id": "rb1_ext_g001",
    }
    payload.update(overrides)
    return payload


def test_pilot_items_remain_valid_under_extended_schema() -> None:
    """All Faz 0 micro-pilot items must validate cleanly with the extended schema."""
    items = load_route_items(PILOT_PATH)
    assert len(items) == 100
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    allowed_scorers = set(schema["properties"]["scorer_type"]["enum"])
    assert {"em_f1", "numeric", "label", "rubric", "state_match"} <= allowed_scorers


def test_schema_allows_a_weight_for_every_rubric_line() -> None:
    """`rubric_scores.py` reads the weights from the data; the schema forbids unknown fields."""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert schema["additionalProperties"] is False
    assert "rubric_weights" not in schema["required"]
    weights, none = schema["properties"]["rubric_weights"]["anyOf"]
    assert weights["items"] == {"type": "integer", "minimum": 0}
    assert none == {"type": "null"}


def test_five_package_items_and_optional_metadata_validate() -> None:
    """All 5 RouteBench scorer types and optional metadata fields validate via RouteItem."""
    cases = [
        _base_item(package="extraction", scorer_type="em_f1"),
        _base_item(
            item_id="rb1-cmp-001-01",
            package="comparison",
            scorer_type="rubric",
            template_id="rb1_cmp_t001",
            source_group_id="rb1_cmp_g001",
            rubric=["Kaynak 1 fiyatını belirtir", "Kaynak 2 teslimat süresini belirtir"],
            generator_model="deepseek-v4.1-flash@deepseek/deepseek-v4.1-flash",
            review_status="draft",
        ),
        _base_item(
            item_id="rb1-num-001-01",
            package="numeric",
            scorer_type="numeric",
            gold_answer="420",
            template_id="rb1_num_t001",
            source_group_id="rb1_num_g001",
        ),
        _base_item(
            item_id="rb1-cls-001-01",
            package="classification",
            scorer_type="label",
            gold_answer="olumlu",
            template_id="rb1_cls_t001",
            source_group_id="rb1_cls_g001",
        ),
        _base_item(
            item_id="rb1-agn-001-01",
            package="agent",
            scorer_type="state_match",
            template_id="rb1_agn_t001",
            source_group_id="rb1_agn_g001",
            agent_spec={
                "tools": [
                    {"name": "stok_sorgula", "description": "Stok kontrolü", "parameters": {}}
                ],
                "initial_state": {"stok": 5},
                "expected_tool_trace": [{"name": "stok_sorgula", "arguments": {"urun": "A1"}}],
                "expected_final_state": {"durum": "onaylandi"},
            },
            review_status="verified",
        ),
    ]
    for raw in cases:
        item = RouteItem.model_validate(raw)
        assert item.template_id and item.source_group_id


def test_json_schema_declares_optional_routebench_fields() -> None:
    """JSON Schema keeps additionalProperties=false and declares the 4 optional fields."""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert schema["additionalProperties"] is False
    props = schema["properties"]
    for key in ("rubric", "agent_spec", "generator_model", "review_status"):
        assert key in props
        assert key not in schema["required"]
    assert props["review_status"]["anyOf"] or props["review_status"].get("enum")


def test_score_item_rubric_raises_and_state_match_scores_offline() -> None:
    """score_item refuses rubric (ADR-010) and routes state_match to exact scorer (Kart B)."""
    cmp_item = RouteItem.model_validate(
        _base_item(package="comparison", scorer_type="rubric", gold_answer="aynı")
    )
    agn_item = RouteItem.model_validate(
        _base_item(
            package="agent",
            scorer_type="state_match",
            gold_answer='{"expected_final_state": {"durum": "tamam"}}',
        )
    )
    with pytest.raises(NotImplementedError):
        score_item(cmp_item, "aynı")
    assert score_item(agn_item, "tamam") == 0.0
    assert score_item(agn_item, '{"final_state": {"durum": "tamam"}}') == 100.0


def test_hard_gate_4_and_invalid_scorer_rejected() -> None:
    """Missing template_id/source_group_id or unknown scorer_type/review_status raises."""
    with pytest.raises(ValidationError):
        RouteItem.model_validate(_base_item(template_id=""))
    with pytest.raises(ValidationError):
        RouteItem.model_validate(_base_item(source_group_id=""))
    with pytest.raises(ValidationError):
        RouteItem.model_validate(_base_item(scorer_type="unknown_scorer"))
    with pytest.raises(ValidationError):
        RouteItem.model_validate(_base_item(review_status="approved"))


def test_store_key_ignores_routebench_metadata() -> None:
    """Adding rubric/agent_spec/generator_model/review_status does not alter output store key."""
    plain = RouteItem.model_validate(_base_item())
    annotated = RouteItem.model_validate(
        _base_item(
            rubric=["kriter 1"],
            agent_spec={"tools": []},
            generator_model="deepseek-v4.1-flash",
            review_status="draft",
        )
    )
    key_a = compute_output_key(
        prompt=plain.prompt,
        model_revision="gemma-4-31b@google/gemma-4-31b",
        sampling_params=plain.sampling_params,
        repeat_idx=plain.repeat_idx,
    )
    key_b = compute_output_key(
        prompt=annotated.prompt,
        model_revision="gemma-4-31b@google/gemma-4-31b",
        sampling_params=annotated.sampling_params,
        repeat_idx=annotated.repeat_idx,
    )
    assert key_a == key_b
