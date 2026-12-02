"""Unit tests for the deterministic Faz 0.9 micro-pilot builder."""

import json
from collections import Counter
from pathlib import Path

import pytest
from scripts.build_pilot import (
    LABEL_SETS,
    PACKAGE_SIZES,
    average_speed_kmh,
    build_pilot,
    discounted_total,
    main,
    original_value,
    production_total,
    to_jsonl,
)

from sayzek.sim.b0_b1 import RouteItem, score_item

REPO_ROOT = Path(__file__).resolve().parents[2]
PILOT_PATH = REPO_ROOT / "data" / "pilot" / "route_pilot.jsonl"


def test_discounted_total_matches_hand_calculation() -> None:
    """Successive discounts, then VAT, then quantity: 1000 → 900 → 810 → 972 → ×2."""
    assert discounted_total(1000.0, [10.0, 10.0], vat_pct=20.0, quantity=2) == pytest.approx(1944.0)
    assert discounted_total(250.0, [20.0]) == pytest.approx(200.0)


def test_production_total_handles_delay_and_maintenance() -> None:
    """A: 40/h for 8h minus 1h maintenance = 280; B: 25/h starting 2h late = 150."""
    assert production_total(40, 8) == 320
    assert production_total(40, 8, rate_b=25, delay_b_h=2, maintenance_a_h=1) == 430


def test_average_speed_is_total_distance_over_total_time() -> None:
    """60 km in 60 min + 120 km in 90 min → 180 km / 2.5 h = 72 km/h."""
    assert average_speed_kmh([(60.0, 60.0), (120.0, 90.0)]) == pytest.approx(72.0)


def test_original_value_inverts_successive_percent_changes() -> None:
    """+25% then -20% returns to the start, so the original of 500 is 500."""
    assert original_value(500.0, [25.0, -20.0]) == pytest.approx(500.0)
    assert original_value(1320.0, [10.0, 20.0]) == pytest.approx(1000.0)


def test_build_pilot_is_deterministic_and_complete() -> None:
    """Same seed → identical items; exactly 100 items with the declared package sizes."""
    first = build_pilot(seed=42)
    assert first == build_pilot(seed=42)
    assert len(first) == 100
    assert Counter(item["package"] for item in first) == Counter(PACKAGE_SIZES)
    assert len({item["item_id"] for item in first}) == 100
    assert len({item["prompt"] for item in first}) == 100


def test_every_item_matches_schema_and_its_gold_scores_full_marks() -> None:
    """Items validate as RouteItem and the gold answer scores 100 with its own scorer."""
    for raw in build_pilot(seed=42):
        item = RouteItem.model_validate(raw)
        assert score_item(item, item.gold_answer) == 100.0, item.item_id


def test_gold_answers_are_grounded_in_prompts() -> None:
    """Extraction golds appear verbatim in the passage; labels come from the offered set."""
    for item in build_pilot(seed=42):
        if item["scorer_type"] == "em_f1":
            assert item["gold_answer"] in item["prompt"], item["item_id"]
        elif item["scorer_type"] == "label":
            labels = LABEL_SETS[item["template_id"].rsplit("_v", 1)[0]]
            assert item["gold_answer"] in labels, item["item_id"]
            assert all(label in item["prompt"] for label in labels)
        else:
            assert "," not in item["gold_answer"]
            assert item["gold_answer"].count(".") <= 1


def test_items_carry_template_group_and_difficulty_metadata() -> None:
    """Hard Gate 4 fields are populated and several difficulty levels exist per package."""
    items = build_pilot(seed=42)
    for item in items:
        assert item["template_id"] and item["source_group_id"]
        assert item["difficulty"] in {"easy", "medium", "hard"}
        # Metadata must not leak into sampling params: they are part of the output store key.
        assert item["sampling_params"] == {}
    for package in PACKAGE_SIZES:
        levels = {i["difficulty"] for i in items if i["package"] == package}
        assert len(levels) >= 2, package


def test_committed_pilot_file_is_fresh() -> None:
    """data/pilot/route_pilot.jsonl must equal the builder output (no hand edits)."""
    assert PILOT_PATH.read_text(encoding="utf-8") == to_jsonl(build_pilot(seed=42))


def test_route_item_schema_accepts_optional_difficulty() -> None:
    """The JSON Schema and RouteItem both allow an optional design-difficulty tag."""
    schema = json.loads(
        (REPO_ROOT / "data" / "schema" / "route_item.schema.json").read_text("utf-8")
    )
    assert schema["properties"]["difficulty"]["enum"] == ["easy", "medium", "hard"]
    assert "difficulty" not in schema["required"]
    base = build_pilot(seed=42)[0]
    assert RouteItem.model_validate(base).difficulty == base["difficulty"]
    without = {k: v for k, v in base.items() if k != "difficulty"}
    assert RouteItem.model_validate(without).difficulty is None


def test_main_writes_file(tmp_path: Path) -> None:
    """CLI writes a JSONL file with one valid JSON object per line."""
    out = tmp_path / "pilot.jsonl"
    assert main(["--seed", "7", "--out", str(out)]) == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 100
    assert all(isinstance(json.loads(line), dict) for line in lines)
