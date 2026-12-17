"""TDD tests for the classification gold-error candidate finder (offline analysis script)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from sayzek.sim.b0_b1 import RouteItem

OPTIONS = ["Uygun", "Kısmen Uygun", "Uygun Değil"]
PROMPT = (
    "Metni sınıflandır.\n"
    "Seçenekler: 1) Uygun  2) Kısmen Uygun  3) Uygun Değil\n"
    "Yalnızca etiketi yaz."
)
TIERS = ("small", "medium", "large")


def _item(item_id: str, gold: str) -> RouteItem:
    return RouteItem(
        item_id=item_id,
        package="classification",
        prompt=PROMPT,
        gold_answer=gold,
        scorer_type="label",
        template_id="tpl-1",
        source_group_id="grp-1",
        difficulty="medium",
        review_status="draft",
    )


def _label(item_id: str, answers: dict[str, list[str]]) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "package": "classification",
        "oracle_label": "unsolvable",
        "non_monotonic": False,
        "content_hashes_by_tier": {
            t: [f"{item_id}-{t}-{i}" for i in range(len(answers[t]))] for t in TIERS
        },
    }


def _outputs(item_id: str, answers: dict[str, list[str]]) -> list[dict[str, Any]]:
    return [
        {
            "item_id": item_id,
            "split": "train",
            "tier": t,
            "repeat_idx": i,
            "response_text": text,
            "finish_reason": "length" if text == "" else "stop",
            "content_hash": f"{item_id}-{t}-{i}",
        }
        for t in TIERS
        for i, text in enumerate(answers[t])
    ]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Kısmen Uygun", "Kısmen Uygun"),
        ("kısmen uygun", "Kısmen Uygun"),
        ("2) Kısmen Uygun", "Kısmen Uygun"),
        ("3", "Uygun Değil"),
        ("1) Kısmen Uygun", None),
        ("Cevap: 2", None),
        ("", None),
        ("Kısmen Uygun çünkü metin eksik", None),
    ],
)
def test_answer_option_follows_v14_label_rule(answer: str, expected: str | None) -> None:
    from scripts.classification_gold_candidates import answer_option

    assert answer_option(answer, OPTIONS) == expected


def test_find_candidates_flags_shared_wrong_option_at_threshold() -> None:
    from scripts.classification_gold_candidates import find_candidates

    flagged = {
        "small": ["Uygun Değil", "3", "Uygun Değil"],
        "medium": ["3) Uygun Değil", "Uygun", "2"],
        "large": ["Uygun Değil", "", "Uygun"],
    }  # wrong option "Uygun Değil" gets 5 votes, gold "Kısmen Uygun" 1, one empty
    below = {
        "small": ["Uygun Değil", "Uygun Değil", "Kısmen Uygun"],
        "medium": ["Uygun Değil", "Kısmen Uygun", "Kısmen Uygun"],
        "large": ["Uygun Değil", "Kısmen Uygun", "Uygun"],
    }  # only 4 votes for the wrong option
    items = {"c-1": _item("c-1", "Kısmen Uygun"), "c-2": _item("c-2", "Kısmen Uygun")}
    labels = [_label("c-1", flagged), _label("c-2", below)]
    outputs = _outputs("c-1", flagged) + _outputs("c-2", below)

    found = find_candidates(items, labels, outputs, min_votes=5)

    assert [c.item_id for c in found] == ["c-1"]
    cand = found[0]
    assert cand.top_wrong == "Uygun Değil"
    assert cand.top_wrong_votes == 5
    assert cand.gold_votes == 1
    assert cand.unmatched == 1
    assert cand.truncated == 1
    assert cand.votes_by_tier["medium"] == ["Uygun Değil", "Uygun", "Kısmen Uygun"]
    assert cand.options == OPTIONS
    assert cand.split == "train"


def test_find_candidates_rejects_outputs_that_differ_from_labeling_run() -> None:
    from scripts.classification_gold_candidates import find_candidates

    answers = {t: ["Uygun", "Uygun", "Uygun"] for t in TIERS}
    items = {"c-1": _item("c-1", "Kısmen Uygun")}
    outputs = _outputs("c-1", answers)
    outputs[0]["content_hash"] = "tampered"
    with pytest.raises(ValueError, match="content hash"):
        find_candidates(items, [_label("c-1", answers)], outputs, min_votes=5)


def test_find_candidates_skips_non_classification_labels() -> None:
    from scripts.classification_gold_candidates import find_candidates

    answers = {t: ["Uygun", "Uygun", "Uygun"] for t in TIERS}
    label = _label("x-1", answers) | {"package": "numeric"}
    assert find_candidates({}, [label], [], min_votes=5) == []


def test_render_markdown_lists_each_candidate_with_decision_boxes() -> None:
    from scripts.classification_gold_candidates import find_candidates, render_markdown

    answers = {t: ["Uygun", "Uygun", "1"] for t in TIERS}
    items = {"c-1": _item("c-1", "Kısmen Uygun")}
    found = find_candidates(items, [_label("c-1", answers)], _outputs("c-1", answers), min_votes=5)
    md = render_markdown(found, prompts={"c-1": PROMPT})

    assert "### 1. `c-1`" in md
    assert "Seçenekler: 1) Uygun" in md
    assert "**Altın:** Kısmen Uygun" in md
    assert "**Ortak yanlış:** Uygun (9/9)" in md
    assert md.count("- [ ]") == 3


def test_cli_writes_jsonl_and_markdown(tmp_path: Path) -> None:
    from scripts.classification_gold_candidates import main

    answers = {t: ["Uygun", "Uygun", "Uygun"] for t in TIERS}
    data = tmp_path / "data.jsonl"
    data.write_text(_item("c-1", "Kısmen Uygun").model_dump_json() + "\n", encoding="utf-8")
    labels = tmp_path / "oracle_labels.jsonl"
    labels.write_text(json.dumps(_label("c-1", answers)) + "\n", encoding="utf-8")
    outputs_dir = tmp_path / "outputs"
    outputs_dir.mkdir()
    (outputs_dir / "train.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in _outputs("c-1", answers)), encoding="utf-8"
    )
    (outputs_dir / "validation.jsonl").write_text("", encoding="utf-8")
    out_dir = tmp_path / "out"

    code = main(
        [
            "--data",
            str(data),
            "--labels",
            str(labels),
            "--outputs-dir",
            str(outputs_dir),
            "--out-dir",
            str(out_dir),
        ]
    )

    assert code == 0
    rows = [json.loads(x) for x in (out_dir / "candidates.jsonl").read_text("utf-8").splitlines()]
    assert rows[0]["item_id"] == "c-1" and rows[0]["top_wrong_votes"] == 9
    assert "`c-1`" in (out_dir / "candidates.md").read_text("utf-8")
    argv = ["--data", str(data), "--labels", str(labels), "--outputs-dir", str(outputs_dir)]
    assert main([*argv, "--out-dir", str(out_dir)]) == 1  # never overwrites an existing dir
