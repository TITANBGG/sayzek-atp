"""Summarize large-tier truncation (`finish_reason == "length"`) and its effect on oracle labels.

Reads the train/validation release package (items + outputs) and an `oracle_labels.jsonl`
file; makes no model calls and never reads the test split. For each item with at least one
truncated large repeat, the effect on the large tier's sufficiency is classified as:

- `harmless`: large is sufficient anyway;
- `decisive`: large is insufficient, but would be sufficient if every truncated repeat had
  succeeded (an upper bound on what a larger thinking budget could change);
- `independent`: large is insufficient even then;
- `deferred`: the item is not labeled yet (e.g. `comparison`, ADR-010).
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

TIER = "large"
SPLIT_FILES: tuple[str, ...] = ("train.jsonl", "validation.jsonl")
# Mirrors the oracle sufficiency rule: binary scorers need 100, em_f1/rubric need >= 80.
THRESHOLD_80_PACKAGES: frozenset[str] = frozenset({"extraction", "comparison"})
MIN_CORRECT = 2
DEFAULT_MAX_TOKENS = 4096


def _correct(score: float, package: str) -> bool:
    threshold = 80.0 if package in THRESHOLD_80_PACKAGES else 100.0
    return score >= threshold - 1e-9


def _large_repeats(label: Mapping[str, Any]) -> list[tuple[bool, bool]]:
    """Return `(correct, truncated)` per large repeat, ordered by repeat index."""
    scores = label["repeat_scores_by_tier"][TIER]
    flags = sorted(label["repeat_flags_by_tier"][TIER], key=lambda f: int(f["repeat_idx"]))
    package = str(label["package"])
    return [
        (_correct(float(s), package), bool(f["is_truncated"]))
        for s, f in zip(scores, flags, strict=True)
    ]


def truncation_effect(label: Mapping[str, Any]) -> str | None:
    """Classify how large-tier truncation affects this item; `None` if nothing was truncated."""
    flags = label.get("repeat_flags_by_tier", {}).get(TIER, [])
    if not any(f["is_truncated"] for f in flags):
        return None
    if label.get("status") != "labeled":
        return "deferred"
    if label["sufficient_by_tier"][TIER]:
        return "harmless"
    optimistic = sum(ok or trunc for ok, trunc in _large_repeats(label))
    return "decisive" if optimistic >= MIN_CORRECT else "independent"


def optimistic_label(label: Mapping[str, Any]) -> str:
    """Oracle label if every truncated large repeat had been correct (upper bound)."""
    suff = label["sufficient_by_tier"]
    if suff["small"]:
        return "small"
    if suff["medium"]:
        return "medium"
    optimistic = sum(ok or trunc for ok, trunc in _large_repeats(label))
    return "large" if optimistic >= MIN_CORRECT else "unsolvable"


def _non_monotonic(sufficient: Sequence[bool]) -> bool:
    return any(sufficient[i] and not sufficient[i + 1] for i in range(len(sufficient) - 1))


def non_monotonic_resolved(label: Mapping[str, Any]) -> bool:
    """True if the item is non-monotonic but would not be had truncated repeats succeeded."""
    if truncation_effect(label) != "decisive":
        return False
    suff = label["sufficient_by_tier"]
    actual = [bool(suff["small"]), bool(suff["medium"]), bool(suff[TIER])]
    optimistic = [actual[0], actual[1], True]
    return _non_monotonic(actual) and not _non_monotonic(optimistic)


def _rate_table(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, dict[str, int]]:
    table: dict[str, dict[str, int]] = {}
    for row in rows:
        cell = table.setdefault(str(row[key]), {"truncated": 0, "calls": 0})
        cell["calls"] += 1
        cell["truncated"] += row["finish_reason"] == "length"
    return dict(sorted(table.items()))


def summarize(
    items: Mapping[str, Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    outputs: Sequence[Mapping[str, Any]],
    *,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> dict[str, Any]:
    """Return a JSON-serializable truncation summary for the large tier."""
    large = [
        {
            **row,
            "package": items[str(row["item_id"])]["package"],
            "difficulty": items[str(row["item_id"])].get("difficulty"),
            "day": str(row["created_at"])[:10],
        }
        for row in outputs
        if row["tier"] == TIER
    ]
    truncated = [r for r in large if r["finish_reason"] == "length"]
    finished = [r for r in large if r["finish_reason"] != "length"]
    per_item = Counter(str(r["item_id"]) for r in truncated)

    effect: Counter[str] = Counter()
    transitions: Counter[str] = Counter()
    resolved = 0
    success = {
        "truncated_items": {"correct": 0, "finished": 0},
        "all_labeled_items": {"correct": 0, "finished": 0},
    }
    for label in labels:
        if label.get("status") == "labeled":
            repeats = _large_repeats(label)
            groups = ["all_labeled_items"]
            if any(trunc for _, trunc in repeats):
                groups.append("truncated_items")
            for ok, trunc in repeats:
                for group in groups if not trunc else []:
                    success[group]["finished"] += 1
                    success[group]["correct"] += ok
        kind = truncation_effect(label)
        if kind is None:
            continue
        effect[kind] += 1
        if kind == "decisive":
            transitions[f"{label['oracle_label']}->{optimistic_label(label)}"] += 1
            resolved += non_monotonic_resolved(label)

    finished_tokens = sorted(int(r["tokens_out"]) for r in finished)
    return {
        "max_tokens": max_tokens,
        "calls": len(large),
        "truncated": len(truncated),
        "truncated_empty": sum(
            1 for r in truncated if not r.get("response_text") and not r.get("tool_calls_json")
        ),
        "truncated_at_budget": sum(1 for r in truncated if int(r["tokens_out"]) >= max_tokens),
        "by_package": _rate_table(large, "package"),
        "by_difficulty": _rate_table(large, "difficulty"),
        "by_split": _rate_table(large, "split"),
        "by_day_package": _rate_table(
            [{**r, "day_package": f"{r['day']}/{r['package']}"} for r in large], "day_package"
        ),
        "items_by_truncated_repeats": {
            str(k): v for k, v in sorted(Counter(per_item.values()).items())
        },
        "effect": dict(sorted(effect.items())),
        "decisive_label_transitions": dict(sorted(transitions.items())),
        "non_monotonic_resolved": resolved,
        "finished_repeat_success": success,
        "finished_tokens_out_histogram": {
            f"{lo}-{hi}": sum(1 for t in finished_tokens if lo <= t < hi)
            for lo, hi in ((0, 512), (512, 1024), (1024, 2048), (2048, 3072), (3072, max_tokens))
        },
        "output_tokens": {
            "truncated": sum(int(r["tokens_out"]) for r in truncated),
            "total": sum(int(r["tokens_out"]) for r in large),
        },
        "median_latency_s": {
            "truncated": (
                round(statistics.median(r["latency_ms"] for r in truncated) / 1000, 1)
                if truncated
                else None
            ),
            "finished": (
                round(statistics.median(r["latency_ms"] for r in finished) / 1000, 1)
                if finished
                else None
            ),
        },
    }


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--release-dir", type=Path, required=True, help="Train/val release package directory."
    )
    parser.add_argument("--labels", type=Path, required=True, help="oracle_labels.jsonl path.")
    parser.add_argument("--out", type=Path, required=True, help="New summary JSON path.")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint: write the summary JSON (never overwrites)."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    if args.out.exists():
        logger.error("Output file already exists: %s", args.out)
        return 1
    items = {
        str(row["item_id"]): row
        for name in SPLIT_FILES
        for row in _read_jsonl(args.release_dir / "items" / name)
    }
    outputs = [
        row for name in SPLIT_FILES for row in _read_jsonl(args.release_dir / "outputs" / name)
    ]
    summary = summarize(items, _read_jsonl(args.labels), outputs, max_tokens=args.max_tokens)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    logger.info(
        "Large truncation: %d/%d calls, effect=%s",
        summary["truncated"],
        summary["calls"],
        summary["effect"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
