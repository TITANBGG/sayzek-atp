"""Tests for the plan behind `make reproduce` (`scripts/reproduce.py`)."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

import pytest
import yaml
from scripts import reproduce

REPO_ROOT = Path(__file__).resolve().parents[2]
PLAN = REPO_ROOT / "configs" / "reproduce" / "faz1-trainval.yaml"

# Copies its input into a table and leaves a note of what was there when it started.
STEP = """
import sys
from pathlib import Path

source, target = Path(sys.argv[1]), Path(sys.argv[2])
if "--fail" in sys.argv:
    sys.exit("the step broke")
target.parent.mkdir(parents=True, exist_ok=True)
target.write_bytes(source.read_bytes())
"""


@pytest.fixture
def plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "copy_step.py").write_text(STEP, "utf-8")
    table = b"policy,macro\nB0,77.72\nB1,88.09\n"
    (tmp_path / "input.csv").write_bytes(table)
    (tmp_path / "published").mkdir()
    (tmp_path / "published" / "t.csv").write_bytes(table)
    return {
        "published_tables": "published",
        "produced_tables": "{out}/tables",
        "environment": {},
        "variables": {"mid": "{out}/mid.csv"},
        "inputs": {"input.csv": hashlib.sha256(table).hexdigest()},
        "steps": {
            "second": {"after": ["first"], "run": "copy_step {mid} {out}/tables/t.csv"},
            "first": {"run": "copy_step input.csv {mid}"},
        },
    }


def _run(plan: dict[str, Any]) -> int:
    Path("plan.yaml").write_text(yaml.safe_dump(plan, sort_keys=False), "utf-8")
    return reproduce.main(["--plan", "plan.yaml", "--out-dir", "out"])


def test_same_tables_end_with_success(plan: dict[str, Any]) -> None:
    assert _run(plan) == 0
    assert Path("out/tables/t.csv").read_bytes() == Path("input.csv").read_bytes()


def test_missing_and_changed_inputs_are_all_named(
    plan: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    plan["inputs"]["absent.jsonl"] = "0" * 64
    Path("input.csv").write_text("policy,macro\n", "utf-8")
    with caplog.at_level(logging.ERROR):
        assert _run(plan) == 1
    assert "absent.jsonl" in caplog.text and "missing" in caplog.text
    # The real hash is said too, so a plan can be filled in from the message.
    assert f"changed input: input.csv ({reproduce.input_sha256(Path('input.csv'))})" in caplog.text
    assert not Path("out").exists()  # nothing runs on wrong inputs


def test_windows_line_ends_do_not_count_as_a_change(plan: dict[str, Any]) -> None:
    for path in (Path("input.csv"), Path("published/t.csv")):
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert _run(plan) == 0


def test_a_different_cell_is_named_and_fails(
    plan: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    Path("published/t.csv").write_text("policy,macro\nB0,77.72\nB1,88.10\n", "utf-8")
    with caplog.at_level(logging.ERROR):
        assert _run(plan) == 1
    assert "t.csv" in caplog.text
    assert "B1" in caplog.text and "macro" in caplog.text
    assert "88.10" in caplog.text and "88.09" in caplog.text


def test_a_different_figure_is_named_and_fails(
    plan: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    # Figures are compared as a whole; again only line ends may differ.
    Path("figure.svg").write_bytes(b"<svg>\n<text>1</text>\n</svg>\n")
    plan["inputs"]["figure.svg"] = reproduce.input_sha256(Path("figure.svg"))
    plan["steps"]["draw"] = {
        "after": ["second"],
        "run": "copy_step figure.svg {out}/tables/figure.svg",
    }
    published = Path("published/figure.svg")
    published.write_bytes(b"<svg>\r\n<text>1</text>\r\n</svg>\r\n")
    assert _run(plan) == 0

    Path("out").rename("first-out")
    published.write_bytes(b"<svg>\n<text>2</text>\n</svg>\n")
    with caplog.at_level(logging.ERROR):
        assert _run(plan) == 1
    assert "figure.svg" in caplog.text


def test_a_missing_or_unpublished_table_fails(
    plan: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    Path("published/t.csv").rename("published/other.csv")
    with caplog.at_level(logging.ERROR):
        assert _run(plan) == 1
    assert "other.csv" in caplog.text and "t.csv" in caplog.text


def test_a_broken_step_fails_with_its_own_message(
    plan: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    plan["steps"]["first"]["run"] += " --fail"
    with caplog.at_level(logging.ERROR):
        assert _run(plan) == 1
    assert "first" in caplog.text and "the step broke" in caplog.text
    assert not Path("out/tables").exists()


def test_an_existing_output_folder_is_not_reused(plan: dict[str, Any]) -> None:
    Path("out").mkdir()
    with pytest.raises(SystemExit, match="out"):
        _run(plan)


def test_published_plan_reads_only_train_and_validation_files() -> None:
    plan = yaml.safe_load(PLAN.read_text("utf-8"))
    paths = list(plan["inputs"])
    assert paths
    for path in paths:
        assert "/test/" not in path and not path.endswith("/test.jsonl")
        if path.startswith("data/routebench/") and path.endswith(".jsonl"):
            assert Path(path).name.startswith("train_val_"), path
    commands = " ".join(step["run"] for step in plan["steps"].values())
    assert "v1_draft4.jsonl" not in commands.replace("train_val_1768_v1_draft4.jsonl", "")


def test_published_plan_matches_the_tracked_inputs() -> None:
    plan = yaml.safe_load(PLAN.read_text("utf-8"))
    tracked = [path for path in plan["inputs"] if path.startswith("data/")]
    assert tracked
    for path in tracked:
        assert reproduce.input_sha256(REPO_ROOT / path) == plan["inputs"][path], path


def test_default_plan_makes_the_tables_that_the_readme_links_to() -> None:
    plan = yaml.safe_load((REPO_ROOT / reproduce.DEFAULT_PLAN).read_text("utf-8"))
    report = Path(plan["published_tables"]).parent / "README.md"
    assert f"[RQ1 tabloları]({report.as_posix()})" in (REPO_ROOT / "README.md").read_text("utf-8")
