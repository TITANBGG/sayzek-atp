"""Tests for the latency of the policies from stored answers (`scripts/latency_table.py`)."""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pytest
from scripts.latency_table import P95, main, verdict, weighted_percentile
from tests.unit.test_faz1_val_analysis import _build
from tests.unit.test_rq1_table import _with_repeat_scores


def test_weights_move_the_percentile() -> None:
    values = np.array([3.0, 1.0, 2.0, 4.0])
    assert weighted_percentile(values, np.ones(4), 0.5) == 2.0
    assert weighted_percentile(values, np.ones(4), P95) == 4.0
    # The slowest request is so rare that it lies beyond the 95th percentile.
    assert weighted_percentile(values, np.array([1.0, 1.0, 1.0, 0.1]), P95) == 3.0
    assert weighted_percentile(values, np.array([0.0, 1.0, 0.0, 0.0]), P95) == 1.0


def test_verdict_needs_the_whole_interval_on_one_side() -> None:
    assert verdict(-2.0, 0.0) == "holds"
    assert verdict(0.1, 3.0) == "fails"
    assert verdict(-1.0, 1.0) == "unclear"


def test_table_adds_up_the_calls_and_the_embedding(tmp_path: Path) -> None:
    from scripts.faz1_val_analysis import main as routing_main

    fx = _build(tmp_path)
    _with_repeat_scores(fx)
    routing = tmp_path / "routing"
    assert routing_main(fx.routing_args(routing)) == 0
    out = tmp_path / "latency"
    args = [*fx.routing_args(out)[1:], "--routing-dir", str(routing), "--resamples", "50"]
    assert main(args) == 0
    with (out / "latency.csv").open(encoding="utf-8", newline="") as handle:
        rows = {(row["policy"], row["group"]): row for row in csv.DictReader(handle)}
    # Every stored answer took 0.1 s.
    large = rows["B1_large", "all"]
    assert (large["requests"], large["p50_s"], large["p95_s"]) == ("30", "0.10", "0.10")
    assert large["verdict"] == ""
    assert rows["task_type_rule", "all"]["verdict"] == "holds"
    # The embedding makes the request slower than the large model of this fixture.
    embedded = rows["B3c_two_stage", "all"]
    assert (embedded["p95_s"], embedded["verdict"]) == ("0.45", "fails")
    cascade = rows["B4_cascade", "all"]
    assert cascade["requests"] == "10"
    parts = [
        int(rows["B4_cascade", group]["requests"])
        for group in ("not_escalated", "escalated")
        if ("B4_cascade", group) in rows
    ]
    assert sum(parts) == 10
    if ("B4_cascade", "escalated") in rows:
        assert float(rows["B4_cascade", "escalated"]["p50_s"]) >= 0.2
    assert ("B1_large", "not_escalated") not in rows


def test_the_opened_test_split_is_not_needed(tmp_path: Path) -> None:
    fx = _build(tmp_path)
    text = fx.manifest.read_text("utf-8")
    fx.manifest.write_text(text.rstrip()[:-1] + ', "evaluated_split": "test"}', "utf-8")
    with pytest.raises(ValueError, match="test split"):
        main([*fx.routing_args(tmp_path / "x")[1:], "--routing-dir", str(tmp_path)])
