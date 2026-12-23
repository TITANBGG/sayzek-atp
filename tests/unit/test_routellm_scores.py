"""Tests for the RouteLLM scoring kit (`scripts/routellm_scores.py`)."""

from __future__ import annotations

import ast
import hashlib
import json
import math
from pathlib import Path

import pytest
from scripts import routellm_scores
from scripts.routellm_scores import export_kit, score_questions, strong_win_rate


def _rows(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def test_win_rate_is_the_share_of_the_first_label() -> None:
    """RouteLLM adds label 1 (tie) and label 2 (weak model wins) and subtracts them from one."""
    assert strong_win_rate([math.log(6), math.log(3), math.log(1)]) == pytest.approx(0.6)
    assert strong_win_rate([1000.0, 0.0, 0.0]) == pytest.approx(1.0)


def test_kit_holds_only_ids_and_prompts(tmp_path: Path) -> None:
    data = tmp_path / "data.jsonl"
    data.write_text(
        json.dumps({"item_id": "a", "prompt": "Kaç?", "gold_answer": "GİZLİ"}, ensure_ascii=False)
        + "\n",
        "utf-8",
    )
    kit = tmp_path / "kit"
    export_kit(data, kit)
    assert _rows(kit / "questions.jsonl") == [{"item_id": "a", "prompt": "Kaç?"}]
    assert (kit / "routellm_scores.py").read_bytes() == Path(routellm_scores.__file__).read_bytes()
    with pytest.raises(FileExistsError):
        export_kit(data, kit)


def test_scores_keep_the_prompt_hash_and_count_truncated_prompts(tmp_path: Path) -> None:
    questions = tmp_path / "questions.jsonl"
    questions.write_text(
        "".join(
            json.dumps({"item_id": i, "prompt": p}) + "\n" for i, p in (("a", "x"), ("b", "y"))
        ),
        "utf-8",
    )

    def classify(prompt: str) -> tuple[list[float], int]:
        return ([0.0, 0.0, 0.0], 900 if prompt == "y" else 12)

    manifest = score_questions(questions, tmp_path / "out", classify)
    rows = _rows(tmp_path / "out" / "routellm_scores.jsonl")
    assert [row["item_id"] for row in rows] == ["a", "b"]
    assert rows[0]["prompt_sha256"] == hashlib.sha256(b"x").hexdigest()
    assert rows[0]["win_rate"] == pytest.approx(1 / 3)
    assert manifest["questions"] == 2
    assert manifest["truncated"] == 1
    assert manifest["questions_sha256"] == hashlib.sha256(questions.read_bytes()).hexdigest()


def test_a_prompt_may_hold_unicode_line_breaks(tmp_path: Path) -> None:
    """`str.splitlines` would cut the JSON line at U+2028 and stop the run on Kaggle."""
    prompt = "Kaç?\u2028İki\x85üç?"
    data = tmp_path / "data.jsonl"
    data.write_text(
        json.dumps({"item_id": "a", "prompt": prompt}, ensure_ascii=False) + "\n", "utf-8"
    )
    seen: list[str] = []

    def classify(text: str) -> tuple[list[float], int]:
        seen.append(text)
        return [0.0, 0.0, 0.0], 3

    export_kit(data, tmp_path / "kit")
    score_questions(tmp_path / "kit" / "questions.jsonl", tmp_path / "out", classify)
    assert seen == [prompt]


def test_script_runs_alone_on_kaggle() -> None:
    """Only the standard library may be imported at the top; the rest comes from Kaggle."""
    tree = ast.parse(Path(routellm_scores.__file__).read_text("utf-8"))
    imported = {
        name.split(".")[0]
        for node in tree.body
        for name in (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else []
        )
    }
    assert not imported & {"sayzek", "scripts", "numpy", "torch", "transformers"}
