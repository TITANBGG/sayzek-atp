"""TDD tests for the large-tier truncation analysis script (offline, train+val only)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

TIERS = ("small", "medium", "large")


def _label(
    item_id: str,
    *,
    package: str = "numeric",
    large_scores: tuple[float, float, float] = (0.0, 0.0, 0.0),
    large_trunc: tuple[bool, bool, bool] = (False, False, False),
    small_ok: bool = False,
    medium_ok: bool = False,
    status: str = "labeled",
) -> dict[str, Any]:
    large_ok = sum(s >= 100.0 for s in large_scores) >= 2
    label = (
        "small" if small_ok else "medium" if medium_ok else "large" if large_ok else "unsolvable"
    )
    return {
        "item_id": item_id,
        "package": package,
        "status": status,
        "oracle_label": label if status == "labeled" else None,
        "sufficient_by_tier": {"small": small_ok, "medium": medium_ok, "large": large_ok},
        "repeat_scores_by_tier": {"large": list(large_scores)},
        "repeat_flags_by_tier": {
            "large": [{"repeat_idx": i, "is_truncated": t} for i, t in enumerate(large_trunc)]
        },
    }


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"large_scores": (100.0, 100.0, 0.0), "large_trunc": (False, False, True)}, "harmless"),
        ({"large_scores": (100.0, 0.0, 0.0), "large_trunc": (False, True, False)}, "decisive"),
        ({"large_scores": (0.0, 0.0, 0.0), "large_trunc": (True, False, False)}, "independent"),
        ({"large_scores": (0.0, 0.0, 0.0), "large_trunc": (False, False, False)}, None),
        ({"status": "deferred", "large_trunc": (True, False, False)}, "deferred"),
    ],
)
def test_truncation_effect_categories(kwargs: dict[str, Any], expected: str | None) -> None:
    from scripts.large_truncation_report import truncation_effect

    assert truncation_effect(_label("x", **kwargs)) == expected


def test_truncation_effect_uses_em_f1_threshold_for_extraction() -> None:
    from scripts.large_truncation_report import truncation_effect

    row = _label("x", package="extraction", large_trunc=(True, False, False))
    row["repeat_scores_by_tier"]["large"] = [0.0, 85.0, 90.0]
    row["sufficient_by_tier"]["large"] = True
    assert truncation_effect(row) == "harmless"


def test_optimistic_label_upper_bound() -> None:
    from scripts.large_truncation_report import optimistic_label

    decisive = _label("a", large_scores=(100.0, 0.0, 0.0), large_trunc=(False, True, False))
    assert optimistic_label(decisive) == "large"
    nonmono = _label(
        "b", large_scores=(0.0, 0.0, 0.0), large_trunc=(True, True, False), small_ok=True
    )
    assert optimistic_label(nonmono) == "small"


def _outputs() -> list[dict[str, Any]]:
    rows = []
    for item_id, trunc in (("n-1", (True, True, True)), ("e-1", ())):
        for i in range(3):
            is_trunc = bool(trunc) and trunc[i]
            rows.append(
                {
                    "item_id": item_id,
                    "split": "train",
                    "tier": "large",
                    "repeat_idx": i,
                    "response_text": "" if is_trunc else "42",
                    "tool_calls_json": None,
                    "finish_reason": "length" if is_trunc else "stop",
                    "tokens_out": 4096 if is_trunc else 100 * (i + 1),
                    "latency_ms": 180000.0 if is_trunc else 10000.0,
                    "created_at": "2026-12-10T00:00:00+00:00",
                }
            )
        rows.append({**rows[-1], "tier": "small", "finish_reason": "length"})
    return rows


def test_summarize_counts_only_large_tier() -> None:
    from scripts.large_truncation_report import summarize

    items = {
        "n-1": {"package": "numeric", "difficulty": "hard"},
        "e-1": {"package": "extraction", "difficulty": "easy"},
    }
    labels = [
        _label("n-1", large_trunc=(True, True, True)),
        _label("e-1", package="extraction", large_scores=(100.0, 100.0, 100.0)),
    ]
    summary = summarize(items, labels, _outputs(), max_tokens=4096)

    assert summary["calls"] == 6
    assert summary["truncated"] == 3
    assert summary["truncated_empty"] == 3
    assert summary["truncated_at_budget"] == 3
    assert summary["by_package"]["numeric"] == {"truncated": 3, "calls": 3}
    assert summary["by_package"]["extraction"] == {"truncated": 0, "calls": 3}
    assert summary["items_by_truncated_repeats"] == {"3": 1}
    assert summary["effect"] == {"decisive": 1}  # all 3 truncated: a bigger budget could flip it
    assert summary["decisive_label_transitions"] == {"unsolvable->large": 1}
    assert summary["non_monotonic_resolved"] == 0
    assert summary["finished_repeat_success"] == {
        "truncated_items": {"correct": 0, "finished": 0},
        "all_labeled_items": {"correct": 3, "finished": 3},
    }
    assert summary["output_tokens"] == {"truncated": 3 * 4096, "total": 3 * 4096 + 600}
    assert summary["median_latency_s"] == {"truncated": 180.0, "finished": 10.0}


def test_cli_writes_summary_json(tmp_path: Path) -> None:
    from scripts.large_truncation_report import main

    items_dir = tmp_path / "items"
    items_dir.mkdir()
    (items_dir / "train.jsonl").write_text(
        json.dumps({"item_id": "n-1", "package": "numeric", "difficulty": "hard"})
        + "\n"
        + json.dumps({"item_id": "e-1", "package": "extraction", "difficulty": "easy"})
        + "\n",
        encoding="utf-8",
    )
    (items_dir / "validation.jsonl").write_text("", encoding="utf-8")
    outputs_dir = tmp_path / "outputs"
    outputs_dir.mkdir()
    (outputs_dir / "train.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in _outputs()), encoding="utf-8"
    )
    (outputs_dir / "validation.jsonl").write_text("", encoding="utf-8")
    labels = tmp_path / "oracle_labels.jsonl"
    labels.write_text(
        json.dumps(_label("n-1", large_trunc=(True, True, True)))
        + "\n"
        + json.dumps(_label("e-1", package="extraction", large_scores=(100.0, 100.0, 100.0)))
        + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "out" / "summary.json"
    argv = ["--release-dir", str(tmp_path), "--labels", str(labels), "--out", str(out)]

    assert main(argv) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["truncated"] == 3
    assert main(argv) == 1  # never overwrites


def test_non_monotonic_resolved_only_when_truncation_explains_flag() -> None:
    from scripts.large_truncation_report import non_monotonic_resolved

    # small and medium sufficient, large fails only because two repeats were truncated
    resolved = _label(
        "a",
        large_scores=(0.0, 0.0, 0.0),
        large_trunc=(True, True, False),
        small_ok=True,
        medium_ok=True,
    )
    assert non_monotonic_resolved(resolved) is True
    # small sufficient, medium not: still non-monotonic whatever large does
    stays = _label(
        "b", large_scores=(0.0, 0.0, 0.0), large_trunc=(True, True, False), small_ok=True
    )
    assert non_monotonic_resolved(stays) is False
    # nothing truncated
    assert non_monotonic_resolved(_label("c", small_ok=True, medium_ok=True)) is False
