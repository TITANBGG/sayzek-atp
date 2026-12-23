"""Tests for the input check and export of `make reproduce` (`scripts/l1_inputs.py`)."""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from scripts import l1_inputs
from tests.unit.test_faz1_val_analysis import _build


@pytest.fixture
def plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.chdir(tmp_path)
    _build(tmp_path)
    (tmp_path / "local" / "runs").mkdir(parents=True)
    (tmp_path / "store-v1").rename(tmp_path / "local" / "runs" / "store-v1")
    (tmp_path / "local" / "runs" / "labels.jsonl").write_text("{}\n", "utf-8")
    content = {
        "inputs": {"train_val.jsonl": "tracked by Git", "runs/labels.jsonl": "local"},
        "store": {
            "root": "runs/store-v1",
            "data": "train_val.jsonl",
            "experiments": {"exp.yaml": {"repeats": 3, "packages": ["numeric", "agent"]}},
            "models": "models.yaml",
            "records": 234,
            "sha256": "0" * 64,
        },
    }
    _save(content)
    return content


def _save(plan: dict[str, Any]) -> None:
    Path("plan.yaml").write_text(yaml.safe_dump(plan), "utf-8")


def _check(root: str = "local") -> int:
    return l1_inputs.main(["check-store", "--plan", "plan.yaml", "--root", root])


def test_store_check_covers_every_answer_of_the_listed_packages(
    plan: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO):
        assert _check() == 1  # the plan still holds a placeholder hash
        # 26 questions, three tiers, three repeats; no judge has scored the comparison package.
        assert "234 answers" in caplog.text
        plan["store"]["sha256"] = caplog.text.split("sha256 ")[1].split()[0]
        _save(plan)
        assert _check() == 0


def test_store_check_prints_the_values_for_a_plan_that_still_holds_todo(
    plan: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    """The runbook of the test day fills the plan from this output."""
    plan["store"] |= {"records": "TODO(test günü)", "sha256": "TODO(test günü)"}
    _save(plan)
    with caplog.at_level(logging.INFO):
        assert _check() == 1
    assert "234 answers, sha256 " in caplog.text
    assert "The plan expects TODO(test günü)" in caplog.text


def test_store_check_covers_every_experiment_with_its_own_repeats(plan: dict[str, Any]) -> None:
    # The second experiment has the same body, so it finds the first repeat of every answer.
    shutil.copyfile("exp.yaml", "second.yaml")
    plan["store"]["experiments"]["second.yaml"] = {
        "repeats": 1,
        "packages": ["numeric", "agent"],
    }
    answers = l1_inputs.needed_answers(plan, Path("local"))
    assert len(answers) == 234 + 78
    assert {row.repeat_idx for row in answers[234:]} == {0}


def test_an_experiment_may_hold_only_some_tiers_and_packages(plan: dict[str, Any]) -> None:
    """The thinking-off run asked comparison questions to the large tier only."""
    shutil.copyfile("exp.yaml", "second.yaml")
    part = {"repeats": 1, "tiers": ["large"], "packages": ["numeric"]}
    plan["store"]["experiments"]["second.yaml"] = part
    added = l1_inputs.needed_answers(plan, Path("local"))[234:]
    assert {(row.tier, row.repeat_idx) for row in added} == {("large", 0)}
    assert added and all(row.item_id.startswith("num-") for row in added)


def test_an_experiment_may_answer_another_question_file(plan: dict[str, Any]) -> None:
    shutil.copyfile("exp.yaml", "second.yaml")
    first = Path("train_val.jsonl").read_text("utf-8").split("\n")[0]
    Path("other.jsonl").write_text(first + "\n", "utf-8")
    plan["store"]["experiments"]["second.yaml"] = {"repeats": 1, "data": "other.jsonl"}
    added = l1_inputs.needed_answers(plan, Path("local"))[234:]
    assert [row.item_id for row in added] == [json.loads(first)["item_id"]] * 3


def test_a_mistyped_experiment_option_is_refused(plan: dict[str, Any]) -> None:
    plan["store"]["experiments"]["exp.yaml"] = {"repeats": 3, "tier": ["large"]}
    with pytest.raises(ValueError, match="tier"):
        l1_inputs.needed_answers(plan, Path("local"))


def test_without_a_package_list_every_question_counts(
    plan: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    plan["store"]["experiments"]["exp.yaml"] = 3
    _save(plan)
    with caplog.at_level(logging.ERROR):
        assert _check() == 1
    assert "cmp-00" in caplog.text


def test_joint_hash_sees_a_changed_answer_but_not_the_order(plan: dict[str, Any]) -> None:
    answers = l1_inputs.needed_answers(plan, Path("local"))
    digest = l1_inputs.answers_sha256(answers)
    changed = answers[0].model_copy(update={"response_text": "another answer"})
    assert l1_inputs.answers_sha256(answers[::-1]) == digest
    assert l1_inputs.answers_sha256([changed, *answers[1:]]) != digest


def test_store_check_names_a_missing_answer(
    plan: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    victim = next(Path("local/runs/store-v1").glob("*/*.parquet"))
    victim.unlink()
    with caplog.at_level(logging.ERROR):
        assert _check() == 1
    assert "Missing immutable store entry" in caplog.text


def test_export_copies_the_untracked_inputs_and_only_the_needed_answers(
    plan: dict[str, Any],
) -> None:
    stray = Path("local/runs/store-v1/ff/unrelated.parquet")
    stray.parent.mkdir(exist_ok=True)
    stray.write_bytes(b"another experiment")
    export = ["export", "--plan", "plan.yaml", "--root", "local", "--out-dir", "package"]
    assert l1_inputs.main(export) == 0

    copied = {p.relative_to("package").as_posix() for p in Path("package").rglob("*.*")}
    assert "runs/labels.jsonl" in copied
    assert "train_val.jsonl" not in copied
    answers = [path for path in copied if path.startswith("runs/store-v1/")]
    assert len([path for path in answers if path.endswith(".parquet")]) == 234
    assert not any("unrelated" in path for path in answers)

    # The package alone is enough for the check.
    shutil.rmtree("local")
    with pytest.raises(SystemExit, match="package"):
        l1_inputs.main(export)
    assert _check("package") == 1  # placeholder hash, but every answer is there
