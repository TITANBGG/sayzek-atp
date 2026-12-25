"""Tests for ablation C, the router with the cascade (`scripts/router_cascade.py`)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from scripts.router_cascade import cascade_paths, cheapest_threshold
from tests.unit.test_faz1_val_analysis import _build
from tests.unit.test_rq1_table import ITEMS, _with_repeat_scores

CONFIDENCE = {
    ("a", "small"): 0.4,
    ("a", "medium"): 0.6,
    ("b", "small"): 0.9,
    ("b", "medium"): 0.4,
}


def test_the_cascade_starts_at_the_tier_of_the_router() -> None:
    starts = {"a": "small", "b": "medium"}
    assert cascade_paths(starts, CONFIDENCE, 0.7) == {
        "a": ["small", "medium", "large"],
        "b": ["medium", "large"],
    }
    # An answer exactly at the threshold is accepted, as in B4.
    assert cascade_paths(starts, CONFIDENCE, 0.4) == {"a": ["small"], "b": ["medium"]}


def test_the_cascade_never_asks_beyond_large() -> None:
    assert cascade_paths({"a": "large"}, CONFIDENCE, 0.99) == {"a": ["large"]}


def test_threshold_is_the_cheapest_one_close_to_large() -> None:
    starts = {it.item_id: "small" for it in ITEMS}
    costs = {(i, t): c for i in "abcd" for t, c in (("small", 1.0), ("medium", 2.0), ("large", 9))}
    right = {(i, t): 100.0 for i in "abcd" for t in ("small", "medium", "large")}
    confidence = {
        **{(i, "small"): 0.99 for i in "abcd"},
        **{(i, "medium"): 0.99 for i in "abcd"},
        ("a", "small"): 0.65,
    }
    # The small answer to `a` is wrong and has little confidence: 0.70 is the first that helps.
    scores = {**right, ("a", "small"): 0.0}
    assert cheapest_threshold(ITEMS, starts, confidence, scores, costs) == 0.7
    assert cheapest_threshold(ITEMS, starts, confidence, right, costs) == 0.5


def test_report_covers_train_only_and_compares_with_the_rule(tmp_path: Path) -> None:
    from scripts.router_cascade import main

    fx = _build(tmp_path)
    _with_repeat_scores(fx)
    # A label row of a validation question that cannot be read as a score stops nothing: unused.
    val = {it.item_id for it in fx.val}
    rows = [json.loads(line) for line in fx.labels.read_text("utf-8").splitlines()]
    for row in rows:
        if row["item_id"] in val and "repeat_scores_by_tier" in row:
            row["repeat_scores_by_tier"] = {"small": ["val must stay unread"] * 3}
    fx.labels.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")

    out = tmp_path / "ablation"
    assert main([*fx.routing_args(out)[1:], "--folds", "2"]) == 0
    report = json.loads((out / "router_cascade.json").read_text("utf-8"))
    assert report["split"] == "train"
    assert len(report["folds"]) == 2
    policies = report["policies"]
    assert list(policies) == [
        "B1_large",
        "always_medium",
        "task_type_rule",
        "B4_cascade",
        "C_rule_cascade",
    ]
    assert policies["C_rule_cascade"]["cost_cr"] >= policies["task_type_rule"]["cost_cr"]
    gain = report["differences"]["C_minus_task_type_rule"]
    expected = policies["C_rule_cascade"]["macro"] - policies["task_type_rule"]["macro"]
    assert gain["mean"] == pytest.approx(expected)
    useful = gain["ci_low"] > 0.0 and (
        policies["C_rule_cascade"]["cost_cr"] < policies["always_medium"]["cost_cr"]
    )
    assert report["useful"] is useful
    with (out / "curve.csv").open(encoding="utf-8", newline="") as handle:
        curve = list(csv.DictReader(handle))
    assert [row["threshold"] for row in curve][:2] == ["0.50", "0.55"]
    assert len(curve) == 10
