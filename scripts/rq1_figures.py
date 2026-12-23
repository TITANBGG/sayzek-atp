"""Quality-cost figures of the RQ1 table, one per cost view.

Every policy is drawn by its cost as a share of B1 and its quality difference from B1, with the
registered 95% interval. The two dashed lines are the criteria of PREREG section 1: a policy
passes when its marker is left of the one and its whole interval above the other.

The figures are drawn from the published CSV tables as plain SVG text. The same tables give the
same bytes, so `make reproduce` checks the figures as well.
"""

from __future__ import annotations

import argparse
import csv
import logging
import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from scripts.faz1_val_analysis import MARGIN_POINTS
from scripts.rq1_table import (
    B1,
    B1_OFF,
    PREDICTED,
    RULE,
    RULE_WITH_MODES,
    SAVING_TARGET,
    SMALL_ON,
    frontier,
)

from sayzek.sim.baselines import ORACLE_REFERENCE_NAME

logger = logging.getLogger(__name__)

# The rule that reads the task type from the label is left out: its predicted twin is deployable.
LABELS = {
    "B0_small": "Hep küçük (B0)",
    SMALL_ON: "Hep küçük, düşünerek",
    "always_medium": "Hep orta",
    "always_medium_thinking_on": "Hep orta, düşünerek",
    B1: "Hep büyük (B1)",
    B1_OFF: "Hep büyük, düşünmeden",
    "B3a_routellm_bert": "RouteLLM (B3a)",
    "B3b_knn_embedding": "kNN (B3b)",
    "B3c_rule_router": "Anahtar kelime (B3c)",
    "B3c_embedding_lr": "Tek aşamalı (B3c)",
    "B3c_two_stage": "İki aşamalı (B3c)",
    PREDICTED: "Görev türü kuralı",
    RULE_WITH_MODES: "Görev türü kuralı, kip seçen",
    "B4_cascade": "Cascade (B4)",
    ORACLE_REFERENCE_NAME: "Oracle (B6)",
}


@dataclass(frozen=True)
class View:
    """Where a cost view is found and how its figure is titled."""

    table: str
    column: str
    title: str
    axis: str


VIEWS = {
    "price": View("policies.csv", "saving_vs_b1_pct", "fiyat görünümü", "Maliyet"),
    "gpu": View("cost_views.csv", "gpu_saving_vs_b1_pct", "GPU-saniye görünümü", "GPU-saniye"),
}

WIDTH, HEIGHT = 920, 600
LEFT, RIGHT, TOP, BOTTOM = 48, 24, 124, 56
RADIUS = 5
CHAR_WIDTH, TEXT_HEIGHT = 6.0, 14.0  # of 12 px text, on the wide side
BLUE, GRAY, INK, MUTED = "#257de0", "#8c8c8c", "#191919", "#666666"
GRID, AXIS, SURFACE = "#e7e7e7", "#c2c2c2", "#ffffff"


@dataclass(frozen=True)
class Point:
    """One policy: percent of the cost of B1, and points above B1 with the interval."""

    name: str
    cost: float
    gain: float
    low: float
    high: float
    on_frontier: bool


@dataclass(frozen=True)
class Box:
    """A rectangle in pixels."""

    left: float
    top: float
    right: float
    bottom: float

    def overlaps(self, other: Box) -> bool:
        """Whether the two share an area; touching edges do not count."""
        return (
            self.left < other.right
            and other.left < self.right
            and self.top < other.bottom
            and other.top < self.bottom
        )


@dataclass(frozen=True)
class Label:
    """A text and the area it covers, with its marker when it had to move away from it."""

    text: str
    anchor: str
    box: Box
    distance: int = 0
    origin: tuple[float, float] | None = None


@dataclass(frozen=True)
class Frame:
    """The plot area and its scales."""

    max_cost: float
    min_gain: float
    max_gain: float

    @classmethod
    def around(cls, points: Sequence[Point]) -> Frame:
        """Round limits that hold every interval, the cost of B1 and the quality margin."""
        lowest = min(-MARGIN_POINTS, *(point.low for point in points))
        highest = max(MARGIN_POINTS, *(point.high for point in points))
        dearest = max(100.0, *(point.cost for point in points))
        return cls(
            20.0 * math.ceil(dearest / 20.0),
            5.0 * math.floor(lowest / 5.0),
            5.0 * math.ceil(highest / 5.0),
        )

    def x(self, cost: float) -> float:
        return LEFT + (WIDTH - LEFT - RIGHT) * cost / self.max_cost

    def y(self, gain: float) -> float:
        share = (self.max_gain - gain) / (self.max_gain - self.min_gain)
        return TOP + (HEIGHT - TOP - BOTTOM) * share

    def marker(self, point: Point) -> Box:
        x, y, size = self.x(point.cost), self.y(point.gain), RADIUS + 2
        return Box(x - size, y - size, x + size, y + size)

    def whisker(self, point: Point) -> Box:
        x = self.x(point.cost)
        return Box(x - 1, self.y(point.high), x + 1, self.y(point.low))

    def contains(self, box: Box) -> bool:
        """Whether a box lies inside the plot area."""
        return (
            box.left >= LEFT
            and box.right <= WIDTH - RIGHT
            and box.top >= TOP
            and box.bottom <= HEIGHT - BOTTOM
        )

    def limits(self) -> list[Box]:
        """The dashed lines of the two criteria: quality margin and cost target."""
        x, y = self.x(100 * (1 - SAVING_TARGET)), self.y(-MARGIN_POINTS)
        return [
            Box(LEFT, y - 1, WIDTH - RIGHT, y + 1),
            Box(x - 1, TOP, x + 1, HEIGHT - BOTTOM),
        ]

    def notes(self) -> list[Label]:
        """The names of the two criteria, next to their lines."""
        quality = f"Kabul sınırı: {_tr(-MARGIN_POINTS, 0)} puan"
        cost = f"Maliyet hedefi: en çok %{100 * (1 - SAVING_TARGET):.0f}"
        margin, target = self.limits()
        top, left = margin.bottom + 3, target.right + 6
        right = left + CHAR_WIDTH * len(cost)
        return [
            Label(
                quality,
                "end",
                Box(margin.right - CHAR_WIDTH * len(quality), top, margin.right, top + TEXT_HEIGHT),
            ),
            Label(cost, "start", Box(left, TOP, right, TOP + TEXT_HEIGHT)),
        ]


def _tr(value: float, digits: int = 1) -> str:
    """A number as written in Turkish text."""
    return f"{round(value, digits) + 0.0:.{digits}f}".replace("-", "−").replace(".", ",")


# --- Points ------------------------------------------------------------------------


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_points(tables: Path, view: str) -> list[Point]:
    """Every drawn policy from cheap to dear; empty when a cost of the view is unknown."""
    source = VIEWS[view]
    savings = {
        row["policy"]: row[source.column]
        for row in _rows(tables / source.table)
        if row["policy"] != RULE
    }
    if "" in savings.values():
        return []
    costs = {name: 100.0 - float(saving) for name, saving in savings.items()}
    # The table holds B1 - policy, so the ends of the interval change places.
    gains = {B1: (0.0, 0.0, 0.0)}
    for row in _rows(tables / "differences.csv"):
        if row["comparison"] == "b1_minus_policy":
            gains[row["policy"]] = (
                -float(row["mean"]),
                -float(row["ci_high"]),
                -float(row["ci_low"]),
            )
    best, _ = frontier({name: {"macro": gains[name][0]} for name in costs}, costs)
    ordered = sorted(costs, key=lambda name: (costs[name], name))
    return [Point(name, costs[name], *gains[name], on_frontier=name in best) for name in ordered]


# --- Labels ------------------------------------------------------------------------


def _groups(points: Sequence[Point], frame: Frame) -> list[list[Point]]:
    """Policies whose markers lie on each other, the frontier first; a group gets one label."""
    groups: list[list[Point]] = []
    for point in sorted(points, key=lambda point: not point.on_frontier):
        for group in groups:
            across = abs(frame.x(group[0].cost) - frame.x(point.cost))
            if max(across, abs(frame.y(group[0].gain) - frame.y(point.gain))) < RADIUS:
                group.append(point)
                break
        else:
            groups.append([point])
    return groups


def _places(x: float, y: float, text: str) -> Iterator[Label]:
    """Places around a marker, the nearest ones first."""
    width = CHAR_WIDTH * len(text)
    for distance in (0, 10, 26, 42):
        for side, step in ((1, 1), (1, -1), (-1, 1), (-1, -1), (0, 1), (0, -1)):
            if distance == 0 and (side == 0 or step < 0):
                continue  # beside the marker there are only two places: right and left
            gap = 8 if distance else RADIUS + 5
            left = {1: x + gap, 0: x - width / 2, -1: x - gap - width}[side]
            top = y + (step * (distance + 6) if distance else 0) - TEXT_HEIGHT / 2
            anchor = {1: "start", 0: "middle", -1: "end"}[side]
            box = Box(left, top, left + width, top + TEXT_HEIGHT)
            yield Label(text, anchor, box, distance, (x, y) if distance > 10 else None)


def _curve(points: Sequence[Point], frame: Frame) -> list[list[Box]]:
    """The line between neighbours on the frontier as chains of small boxes."""
    corners = [(frame.x(p.cost), frame.y(p.gain)) for p in points if p.on_frontier]
    chains = []
    for (x1, y1), (x2, y2) in pairwise(corners):
        steps = [step / 40 for step in range(41)]
        dots = [(x1 + (x2 - x1) * step, y1 + (y2 - y1) * step) for step in steps]
        chains.append([Box(x - 1, y - 1, x + 1, y + 1) for x, y in dots])
    return chains


def place_labels(points: Sequence[Point], frame: Frame) -> list[Label]:
    """Name every marker where the name covers the least."""
    solid = [frame.marker(point) for point in points] + [note.box for note in frame.notes()]
    whiskers = [frame.whisker(point) for point in points]
    curve = _curve(points, frame)

    def covered(label: Label) -> float:
        def hits(boxes: Sequence[Box]) -> int:
            return sum(label.box.overlaps(box) for box in boxes)

        return (
            100.0 * (hits(solid) + (not frame.contains(label.box)))
            + 4.0 * hits(frame.limits())
            + 4.0 * sum(hits(chain) > 0 for chain in curve)
            + 2.0 * hits(whiskers)
            + label.distance / 3.0
        )

    placed = []
    for group in _groups(points, frame):
        text = " / ".join(LABELS[point.name] for point in group)
        x, y = frame.x(group[0].cost), frame.y(group[0].gain)
        placed.append(min(_places(x, y, text), key=covered))
        solid.append(placed[-1].box)
    return placed


# --- SVG ---------------------------------------------------------------------------


def _text(x: float, y: float, content: str, style: str = "", *, fill: str = MUTED) -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" fill="{fill}"{style}>{content}</text>'


def _label(label: Label, fill: str) -> str:
    """A label with a halo, so that it stays readable where it crosses a line."""
    box = label.box
    x = {"start": box.left, "middle": (box.left + box.right) / 2, "end": box.right}
    halo = f' stroke="{SURFACE}" stroke-width="4" stroke-linejoin="round" paint-order="stroke"'
    style = f'{halo} text-anchor="{label.anchor}"'
    return _text(x[label.anchor], box.top + 11, label.text, style, fill=fill)


def _line(x1: float, y1: float, x2: float, y2: float, style: str) -> str:
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" {style}/>'


def _mark(x: float, y: float, kind: str) -> str:
    """A dot with a ring in the surface color; the oracle is hollow."""
    if kind == "oracle":
        return (
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{RADIUS}" fill="{SURFACE}" '
            f'stroke="{MUTED}" stroke-width="2"/>'
        )
    color = BLUE if kind == "frontier" else GRAY
    return (
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{RADIUS + 1}" fill="{color}" '
        f'stroke="{SURFACE}" stroke-width="2"/>'
    )


def _kind(point: Point) -> str:
    if point.name == ORACLE_REFERENCE_NAME:
        return "oracle"
    return "frontier" if point.on_frontier else "other"


def _axes(frame: Frame, axis: str) -> Iterator[str]:
    right, bottom = WIDTH - RIGHT, HEIGHT - BOTTOM
    for step in range(round((frame.max_gain - frame.min_gain) / 5.0) + 1):
        gain = frame.min_gain + 5.0 * step
        y = frame.y(gain)
        yield _line(LEFT, y, right, y, f'stroke="{AXIS if gain == 0.0 else GRID}"')
        sign = "+" if gain > 0.0 else ""
        yield _text(LEFT - 8, y + 4, sign + _tr(gain, 0), ' text-anchor="end"')
    for step in range(round(frame.max_cost / 20.0) + 1):
        x = frame.x(20.0 * step)
        yield _line(x, bottom, x, bottom + 5, f'stroke="{AXIS}"')
        yield _text(x, bottom + 20, f"%{20 * step}", ' text-anchor="middle"')
    yield _text(LEFT - 32, TOP - 14, "B1'e göre kalite farkı, puan")
    yield _text(right, bottom + 42, f"{axis}, B1'in yüzdesi", ' text-anchor="end"')
    margin, target = frame.limits()
    dashed = f'stroke="{MUTED}" stroke-width="1.5" stroke-dasharray="6 4"'
    yield _line(LEFT, margin.top + 1, right, margin.top + 1, dashed)
    yield _line(target.left + 1, TOP, target.left + 1, bottom, dashed)
    for note in frame.notes():
        yield _label(note, MUTED)


def _legend() -> Iterator[str]:
    x = float(WIDTH - RIGHT)
    entries = (
        ("oracle", "Oracle, üst sınır"),
        ("other", "Eğrinin altında kalan"),
        ("frontier", "Eğriyi oluşturan"),
    )
    for kind, text in entries:
        x -= CHAR_WIDTH * len(text)
        yield _text(x, TOP - 14, text)
        yield _mark(x - 12, TOP - 18, kind)
        x -= 36


def draw(points: Sequence[Point], view: View, questions: str) -> str:
    """The figure of one cost view as SVG text."""
    frame = Frame.around(points)
    title = f"Kalite–maliyet eğrisi: {view.title}"
    notes = (
        f"{questions} soru, ilk yanıt. Dikey çizgiler %95 güven aralığı.",
        "İki ölçütü de karşılayan politikanın noktası maliyet çizgisinin solunda, "
        "aralığının tamamı kabul sınırının üstündedir.",
    )
    body = [
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{SURFACE}"/>',
        _text(LEFT - 32, 30, title, ' font-size="17" font-weight="600"', fill=INK),
        *(_text(LEFT - 32, 52 + 18 * line, note) for line, note in enumerate(notes)),
        *_legend(),
        *_axes(frame, view.axis),
    ]
    for point in points:
        x = frame.x(point.cost)
        color = {"frontier": BLUE, "other": GRAY, "oracle": MUTED}[_kind(point)]
        style = f'stroke="{color}" stroke-width="1.5" stroke-opacity="0.45"'
        body.append(_line(x, frame.y(point.high), x, frame.y(point.low), style))
    labels = place_labels(points, frame)
    for label in labels:
        if label.origin is not None:
            (x, y), box = label.origin, label.box
            end = min(max(x, box.left), box.right), min(max(y, box.top), box.bottom)
            body.append(_line(x, y, *end, f'class="leader" stroke="{MUTED}"'))
    curve = [point for point in points if point.on_frontier]
    path = " ".join(f"{frame.x(point.cost):.1f},{frame.y(point.gain):.1f}" for point in curve)
    body.append(
        f'<polyline points="{path}" fill="none" stroke="{BLUE}" stroke-width="2" '
        'stroke-linejoin="round" stroke-linecap="round"/>'
    )
    for point in sorted(points, key=lambda point: point.on_frontier):
        value = f"{_tr(point.gain)} [{_tr(point.low)}; {_tr(point.high)}]"
        body.append(
            f"<g><title>{LABELS[point.name]}: maliyet %{_tr(point.cost)}, fark {value}</title>"
            f"{_mark(frame.x(point.cost), frame.y(point.gain), _kind(point))}</g>"
        )
    body += [_label(label, INK) for label in labels]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'width="{WIDTH}" height="{HEIGHT}" role="img" font-size="12" '
        "font-family=\"system-ui, -apple-system, 'Segoe UI', sans-serif\">\n"
        f"<title>{title}</title>\n" + "\n".join(body) + "\n</svg>\n"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Draw one SVG per cost view from a folder of RQ1 tables."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--tables", type=Path, required=True, help="Folder of the RQ1 tables")
    parser.add_argument("--out-dir", type=Path, required=True, help="Folder of the figures")
    args = parser.parse_args(argv)
    questions = {row["quantity"]: row["value"] for row in _rows(args.tables / "summary.csv")}
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, view in VIEWS.items():
        points = read_points(args.tables, name)
        if not points:
            logger.warning("No %s figure: a cost of this view is unknown", name)
            continue
        path = args.out_dir / f"quality_cost_{name}.svg"
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(draw(points, view, questions["questions"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
