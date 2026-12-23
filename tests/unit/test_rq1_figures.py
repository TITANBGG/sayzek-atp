"""Tests for the RQ1 quality-cost figures (`scripts/rq1_figures.py`)."""

from __future__ import annotations

import csv
from collections.abc import Sequence
from itertools import combinations
from math import dist
from pathlib import Path
from xml.etree import ElementTree

import pytest
from scripts import rq1_figures
from scripts.rq1_figures import LABELS, Frame, Point, place_labels, read_points
from scripts.rq1_table import ORDER, RULE, write_csv

REPO_ROOT = Path(__file__).resolve().parents[2]
PUBLISHED = REPO_ROOT / "docs/reports/olcumler/2026-12-23-1.4-temel-cizgiler/tablolar"

# policy: saving in price and in GPU-seconds, B1 - policy with its interval
POLICIES = {
    "B0_small": (98.0, 99.0, (10.0, 1.0, 19.0)),
    "B1_large": (0.0, 0.0, None),
    "B3c_two_stage": (72.0, 79.0, (-0.1, -5.0, 5.5)),
    "task_type_rule": (64.0, 74.0, (-1.0, -4.5, 2.0)),
    "task_type_rule_predicted": (63.9, 74.0, (-1.0, -4.5, 2.0)),
    "B4_cascade": (60.0, 87.0, (4.0, -2.0, 10.0)),
    "B6_oracle": (65.0, 68.0, (-7.0, -11.0, -4.0)),
}


@pytest.fixture
def tables(tmp_path: Path) -> Path:
    rows = [[name, 0.0, price] for name, (price, _, _) in POLICIES.items()]
    write_csv(tmp_path / "policies.csv", ["policy", "macro", "saving_vs_b1_pct"], rows)
    views = [[name, gpu] for name, (_, gpu, _) in POLICIES.items()]
    write_csv(tmp_path / "cost_views.csv", ["policy", "gpu_saving_vs_b1_pct"], views)
    differences = [
        [name, "b1_minus_policy", *bounds] for name, (*_, bounds) in POLICIES.items() if bounds
    ]
    differences.append(["B0_small", "policy_minus_task_type_rule", -11.0, -19.0, -3.0])
    header = ["policy", "comparison", "mean", "ci_low", "ci_high"]
    write_csv(tmp_path / "differences.csv", header, differences)
    write_csv(tmp_path / "summary.csv", ["quantity", "value"], [["questions", "239"]])
    return tmp_path


def _by_name(points: Sequence[Point]) -> dict[str, Point]:
    return {point.name: point for point in points}


def _misread(points: Sequence[Point], frame: Frame) -> list[str]:
    """Labels that a reader would tie to the wrong marker."""
    labels = place_labels(points, frame)
    found = []
    for label in labels:
        own: list[tuple[float, float]] = []
        others: list[tuple[float, float]] = []
        for point in points:
            named = LABELS[point.name] in label.text.split(" / ")
            (own if named else others).append(frame.center(point))
        line = label.leader()
        if line is None:
            # Without a line to its marker, a name belongs to the marker that is clearly nearest.
            nearest = min(label.box.distance(*place) for place in others)
            clear = min(label.box.distance(*place) for place in own) + 3.0 <= nearest
        else:
            # The names are drawn over the lines: a line under another name looks cut.
            hidden = any(other.box.crossed(line) for other in labels if other is not label)
            (x1, y1), (x2, y2) = line
            steps = [(x1 + (x2 - x1) * k / 50, y1 + (y2 - y1) * k / 50) for k in range(51)]
            clear = not hidden and all(
                dist(step, place) > 5.0 for step in steps for place in others
            )
        if not clear:
            found.append(label.text)
    return found


def test_points_show_the_cost_share_and_the_quality_against_b1(tables: Path) -> None:
    points = _by_name(read_points(tables, "price"))
    router = points["B3c_two_stage"]
    assert (router.cost, router.gain) == (pytest.approx(28.0), pytest.approx(0.1))
    # The table holds B1 - policy, the figure policy - B1: the interval turns around.
    assert (router.low, router.high) == (pytest.approx(-5.5), pytest.approx(5.0))
    assert (points["B1_large"].cost, points["B1_large"].gain) == (100.0, 0.0)
    assert points["B1_large"].low == points["B1_large"].high == 0.0


def test_rule_that_reads_the_label_is_not_drawn(tables: Path) -> None:
    points = _by_name(read_points(tables, "price"))
    assert RULE not in points
    assert set(points) == set(POLICIES) - {RULE}


def test_frontier_is_that_of_the_drawn_policies_without_the_oracle(tables: Path) -> None:
    def on_frontier(view: str) -> list[str]:
        return [point.name for point in read_points(tables, view) if point.on_frontier]

    # The cascade is worse and dearer than the router in price, but cheaper in GPU-seconds.
    assert on_frontier("price") == ["B0_small", "B3c_two_stage", "task_type_rule_predicted"]
    assert on_frontier("gpu") == [
        "B0_small",
        "B4_cascade",
        "B3c_two_stage",
        "task_type_rule_predicted",
    ]


def test_every_policy_of_the_table_has_a_turkish_label() -> None:
    assert set(LABELS) == set(ORDER) - {RULE}
    assert len(set(LABELS.values())) == len(LABELS)


def test_labels_avoid_each_other_and_the_markers() -> None:
    # Crowded as on the left edge of the real figure. The first two decide alike.
    points = [
        Point(name, cost, gain, gain, gain, on_frontier=False)
        for name, cost, gain in (
            ("B0_small", 10.0, 0.0),
            ("B3c_embedding_lr", 10.2, 0.0),
            ("always_medium", 11.0, -0.4),
            ("B3b_knn_embedding", 12.0, 0.4),
        )
    ]
    frame = rq1_figures.Frame.around(points)
    labels = place_labels(points, frame)
    boxes = [label.box for label in labels]
    markers = [frame.marker(point) for point in points]
    # Policies that share a marker share a label too.
    names = {"Hep küçük (B0) / Tek aşamalı (B3c)", "Hep orta", "kNN (B3b)"}
    assert {label.text for label in labels} == names
    assert not any(one.overlaps(other) for one, other in combinations(boxes, 2))
    assert not any(box.overlaps(marker) for box in boxes for marker in markers)


def test_a_label_far_from_its_marker_is_tied_to_it() -> None:
    names = [name for name in LABELS if name != "B1_large"][:9]
    points = [
        Point(name, 10.0 + 1.5 * place, 0.8 * (place % 3), -4.0, 6.0, on_frontier=False)
        for place, name in enumerate(names)
    ]
    labels = place_labels(points, rq1_figures.Frame.around(points))
    moved = [label for label in labels if label.origin is not None]
    assert 0 < len(moved) < len(labels)
    figure = rq1_figures.draw(points, rq1_figures.VIEWS["price"], "9")
    assert figure.count('class="leader"') == len(moved)


def test_names_of_a_row_of_markers_are_not_mixed_up() -> None:
    # Three policies of equal quality, closer to each other than their names are long.
    points = [
        Point(name, cost, 1.2, -2.5, 5.0, on_frontier=True)
        for name, cost in (
            ("task_type_rule_with_modes", 10.6),
            ("always_medium_thinking_on", 16.9),
            ("B0_small_thinking_on", 19.3),
        )
    ]
    points.append(Point("B3c_two_stage", 20.7, 0.1, -5.4, 5.2, on_frontier=False))
    assert _misread(points, Frame.around(points)) == []


def test_line_to_a_name_does_not_run_over_another_marker() -> None:
    # The marker in the middle: the shortest line to its name runs over a neighbour.
    points = [
        Point(name, cost, gain, gain, gain, on_frontier=False)
        for name, cost, gain in (
            ("B4_cascade", 37.5, 0.75),
            ("task_type_rule_predicted", 37.5, 1.0),
            ("B1_large_thinking_off", 38.0, 1.25),
        )
    ]
    assert _misread(points, Frame.around(points)) == []


@pytest.mark.parametrize("view", ["price", "gpu"])
def test_labels_of_the_published_tables_are_readable(view: str) -> None:
    points = read_points(PUBLISHED, view)
    frame = Frame.around(points)
    boxes = [label.box for label in place_labels(points, frame)]
    assert not any(one.overlaps(other) for one, other in combinations(boxes, 2))
    assert all(frame.contains(box) for box in boxes)
    assert _misread(points, frame) == []


def test_figures_are_valid_svg_and_depend_only_on_the_tables(tables: Path, tmp_path: Path) -> None:
    outputs = []
    for name in ("one", "two"):
        out = tmp_path / name
        assert rq1_figures.main(["--tables", str(tables), "--out-dir", str(out)]) == 0
        outputs.append({path.name: path.read_bytes() for path in sorted(out.iterdir())})
    assert outputs[0] == outputs[1]
    assert list(outputs[0]) == ["quality_cost_gpu.svg", "quality_cost_price.svg"]
    for content in outputs[0].values():
        root = ElementTree.fromstring(content)
        texts = ["".join(node.itertext()) for node in root.iter("{http://www.w3.org/2000/svg}text")]
        assert root.get("role") == "img"
        assert any("239 soru" in text for text in texts)
        assert any("−3 puan" in text for text in texts)
        assert LABELS["B3c_two_stage"] in texts


def test_gpu_figure_is_left_out_when_the_gpu_seconds_are_unknown(tables: Path) -> None:
    with (tables / "cost_views.csv").open(encoding="utf-8", newline="") as handle:
        names = [row["policy"] for row in csv.DictReader(handle)]
    (tables / "cost_views.csv").unlink()
    write_csv(
        tables / "cost_views.csv",
        ["policy", "gpu_saving_vs_b1_pct"],
        [[name, None] for name in names],
    )
    out = tables / "out"
    assert rq1_figures.main(["--tables", str(tables), "--out-dir", str(out)]) == 0
    assert [path.name for path in out.iterdir()] == ["quality_cost_price.svg"]
