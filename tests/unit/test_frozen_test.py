"""Freezing, opening and preparing the test split, on synthetic questions only."""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from pathlib import Path
from typing import Any

import pytest
from scripts.faz1_val_analysis import (
    build_store_context,
    load_embedding_cache,
    load_trainval_items,
    read_jsonl,
)
from scripts.faz1_val_analysis import main as analyse
from scripts.frozen_test import main
from tests.unit.test_faz1_val_analysis import (
    _TOOLS,
    JUDGED,
    Fixture,
    _build,
    _membership,
    _write_jsonl,
    store_answers,
)

from sayzek.config import load_yaml_config
from sayzek.sim import RouteItem
from sayzek.sim.b0_b1 import resolve_output_key

TAG = "prereg-rq1-2027-02-10"
TEST = Path("data/routebench/test/v1.jsonl")
LEDGER = Path("docs/reports/test-acilislari.csv")


def _args(options: dict[str, Any]) -> list[str]:
    return [str(part) for pair in options.items() for part in pair]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- experiments -------------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("test_run", "known_run", "tiers"),
    [
        ("test-think", "trainval-models-20261228", ("small", "medium", "large")),
        ("test-large-off", "trainval-large-off-20261228", ("large",)),
    ],
)
def test_the_test_is_asked_like_train_and_validation(
    test_run: str, known_run: str, tiers: tuple[str, ...]
) -> None:
    """The store key is the hash of the request, the seed and the model revision."""
    question = RouteItem.model_validate(_question(1))

    def keys(name: str) -> list[str]:
        path = ROOT / "configs" / "experiments" / f"routebench-v1-{name}.yaml"
        models = ROOT / load_yaml_config(path)["models_config"]
        run = build_store_context(path, models, Path("unused"))
        return [
            resolve_output_key(
                item=question,
                tier=run.tiers[tier],
                model_revision=run.tiers[tier].revision,
                repeat_idx=0,
                **{
                    **run.lookup_kwargs(),
                    "tier_sampling_params": run.tier_sampling_params.get(tier),
                },
            )
            for tier in tiers
        ]

    assert keys(test_run) == keys(known_run)
    config = load_yaml_config(ROOT / "configs" / "experiments" / f"routebench-v1-{test_run}.yaml")
    known = load_yaml_config(ROOT / "configs" / "experiments" / f"routebench-v1-{known_run}.yaml")
    assert config["data_path"] == TEST.as_posix()
    assert config["experiment_id"] == f"routebench-v1-{test_run}"
    assert config["collect"] == known["collect"]


def test_the_test_plan_uses_the_tiers_of_the_registered_test_run() -> None:
    """Decision 12: prices, labels and answers must all belong to the same middle tier."""
    plan = load_yaml_config(ROOT / "configs" / "reproduce" / "faz1-test.yaml")
    run = load_yaml_config(ROOT / "configs" / "experiments" / "routebench-v1-test-think.yaml")
    models = run["models_config"]
    assert models == "configs/models-2026-12-28.yaml"
    assert plan["store"]["models"] == models
    assert f"--models {models}" in plan["variables"]["routing"]
    assert f"--models {models}" in plan["steps"]["inputs"]["run"]
    train = "configs/experiments/routebench-v1-trainval-models-20261228.yaml"
    assert plan["store"]["experiments"][train]["repeats"] == 3
    assert not [
        path
        for path in plan["inputs"]
        if "numfix2-20261223/oracle" in path or "orta-katman" in path
    ]


# --- freeze ------------------------------------------------------------------------


def _question(number: int, **changes: Any) -> dict[str, Any]:
    return {
        "item_id": f"num-{number:02d}",
        "package": "numeric",
        "prompt": f"{number} artı bir kaç eder?",
        "gold_answer": str(number + 1),
        "scorer_type": "numeric",
        "template_id": f"tpl-{number}",
        "source_group_id": f"grp-{number}",
        **changes,
    }


class Parent:
    """A pinned version: questions 1-2 train, 3 validation, 4-6 test."""

    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "items").mkdir()
        _write_jsonl(root / "parent.jsonl", [_question(n) for n in range(1, 7)])
        _write_jsonl(root / "train_val.jsonl", [_question(n) for n in (1, 2, 3)])
        _write_jsonl(root / "items" / "train.jsonl", [_question(n) for n in (1, 2)])
        _write_jsonl(root / "items" / "validation.jsonl", [_question(3)])
        parts = {"train": (1, 2), "val": (3,), "test": (4, 5, 6)}
        pinned = {name: _membership([f"num-{n:02d}" for n in ids]) for name, ids in parts.items()}
        (root / "split.json").write_text(json.dumps({"membership_sha256": pinned}), "utf-8")
        self.out = root / "frozen" / "v1.jsonl"

    def freeze(self, *questions: dict[str, Any]) -> int:
        _write_jsonl(self.root / "questions.jsonl", list(questions))
        return main(
            [
                "freeze",
                *_args(
                    {
                        "--questions": self.root / "questions.jsonl",
                        "--parent": self.root / "parent.jsonl",
                        "--train-val": self.root / "train_val.jsonl",
                        "--release-items-dir": self.root / "items",
                        "--split-manifest": self.root / "split.json",
                        "--out": self.out,
                    }
                ),
            ]
        )


@pytest.fixture
def parent(tmp_path: Path) -> Parent:
    return Parent(tmp_path)


def test_freezing_writes_the_corrected_test_questions_once(
    parent: Parent, caplog: pytest.LogCaptureFixture
) -> None:
    fixed = _question(4, gold_answer="5,0")
    with caplog.at_level(logging.INFO):
        assert parent.freeze(fixed, _question(6)) == 0

    assert read_jsonl(parent.out) == [fixed, _question(6)]
    assert b"\r" not in parent.out.read_bytes()
    assert _sha256(parent.out) in caplog.text
    # What changed against the parent version is said, so a wrong file is noticed.
    assert "1 dropped, 0 with another prompt, 1 with another gold" in caplog.text
    with pytest.raises(PermissionError):
        parent.out.write_text("changed", "utf-8")
    with pytest.raises(FileExistsError):
        parent.freeze(_question(4))


@pytest.mark.parametrize(
    ("questions", "message"),
    [
        ([_question(4), _question(3)], "num-03"),
        ([_question(4), _question(99)], "num-99"),
        ([_question(4), _question(4)], "twice"),
        ([_question(4), _question(5, template_id="tpl-1")], "tpl-1"),
        ([_question(4), _question(5, source_group_id="grp-3")], "grp-3"),
        ([_question(4), _question(5, scorer_type="unknown")], "scorer_type"),
    ],
)
def test_nothing_is_frozen_when_a_question_does_not_belong_to_the_test(
    parent: Parent, questions: list[dict[str, Any]], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        parent.freeze(*questions)
    assert not parent.out.exists()


def _agent(number: int, trace: list[dict[str, Any]]) -> dict[str, Any]:
    return _question(
        number,
        package="agent",
        scorer_type="state_match",
        gold_answer=json.dumps({"expected_final_state": {}, "expected_tool_trace": trace}),
        agent_spec={"tools": _TOOLS},
    )


def _comparison(number: int, **changes: Any) -> dict[str, Any]:
    rubric = ["A daha ucuz", "B daha hızlı"]
    fields = {"scorer_type": "rubric", "rubric": rubric, "rubric_weights": [1, 0]}
    return _question(number, package="comparison", **{**fields, **changes})


_STEP = {"name": "step_one", "arguments": {"id": "1"}}


def _train_val(parent: Parent) -> None:
    """One question of every scorer that needs its own gold check."""
    others = [_question(1), _agent(2, [_STEP]), _comparison(3)]
    _write_jsonl(parent.root / "train_val.jsonl", others)


def test_sound_golds_of_every_kind_are_frozen(parent: Parent) -> None:
    _train_val(parent)

    assert parent.freeze(_question(4), _agent(5, [_STEP]), _comparison(6)) == 0


@pytest.mark.parametrize(
    "broken",
    [
        _question(5, gold_answer="bilinmiyor"),
        _agent(5, []),
        _agent(5, [{"name": "no_such_tool", "arguments": {}}]),
        _question(5, package="agent", scorer_type="state_match", agent_spec={"tools": _TOOLS}),
        _comparison(5, rubric_weights=[1]),
        _comparison(5, rubric_weights=[0, 0]),
        _comparison(5, rubric=["A daha\nucuz", "B daha hızlı"]),  # three lines in the sheet
    ],
)
def test_nothing_is_frozen_when_a_gold_does_not_pass_its_own_scorer(
    parent: Parent, broken: dict[str, Any]
) -> None:
    """Found after the opening, a broken gold would cost a second opening."""
    _train_val(parent)

    with pytest.raises(ValueError, match=r"scorer.*num-05"):
        parent.freeze(_question(4), broken)
    assert not parent.out.exists()


def test_a_field_that_train_and_validation_always_fill_may_not_be_empty(parent: Parent) -> None:
    """Without its weights a comparison question would silently be scored by another rule."""
    _train_val(parent)

    with pytest.raises(ValueError, match=r"num-06.*rubric_weights"):
        parent.freeze(_question(4), _comparison(6, rubric_weights=None))
    assert not parent.out.exists()


def test_the_test_part_is_checked_against_the_pinned_split(parent: Parent) -> None:
    _write_jsonl(parent.root / "parent.jsonl", [_question(n) for n in range(1, 8)])

    with pytest.raises(ValueError, match="test membership"):
        parent.freeze(_question(7))


# --- check and open ----------------------------------------------------------------


def _git(*args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    settings = [*identity, "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
    subprocess.run(["git", *settings, *args], check=True, capture_output=True)


def _commit(message: str) -> None:
    _git("add", "-A")
    _git("commit", "-q", "-m", message)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A small repository in which the test split may be opened."""
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.chdir(root)
    _write_repo(root, b'{"item_id": "num-04"}\n')
    return root


def _write_repo(root: Path, test_file: bytes) -> None:
    for folder in ("scripts", "docs/reports", "configs/reproduce", TEST.parent):
        (root / folder).mkdir(parents=True)
    TEST.write_bytes(test_file)
    Path(".gitattributes").write_text("*.jsonl text eol=lf\n", "utf-8")
    Path("scripts/policy.py").write_text("THRESHOLD = 1\n", "utf-8")
    Path("docs/plan.md").write_text("Plan\n", "utf-8")
    Path("PREREG.md").write_text(f"Ön kayıt etiketi: `{TAG}`\n", "utf-8")
    Path("README.md").write_text(
        "| Veri Kümesi | Sürüm | Tarih | SHA-256 |\n| :--- | :--- | :--- | :--- |\n"
        f"| TR-RouteBench (`test/`) | `v1` | `2027-02-10` | `{_sha256(TEST)}` |\n",
        "utf-8",
    )
    _git("init", "-q")
    _commit("frozen")
    _git("tag", "-a", TAG, "-m", "RQ1")


def test_an_opening_is_recorded_once_per_tag(repo: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert main(["check", "--tag", TAG]) == 0
    assert not LEDGER.exists()
    assert main(["open", "--tag", TAG]) == 0
    assert main(["open", "--tag", TAG]) == 0

    header, *rows = LEDGER.read_text("utf-8").splitlines()
    assert header == "opened_at_utc,tag,commit,test_sha256"
    assert len(rows) == 1
    assert rows[0].split(",")[1::2] == [TAG, _sha256(TEST)]
    assert "opening number" not in caplog.text


def test_a_second_tag_is_a_second_look(repo: Path, caplog: pytest.LogCaptureFixture) -> None:
    main(["open", "--tag", TAG])
    Path("scripts/policy.py").write_text("THRESHOLD = 2\n", "utf-8")
    Path("PREREG.md").write_text(f"`{TAG}` ve `{TAG}-b`\n", "utf-8")
    _commit("another policy")
    _git("tag", "-a", f"{TAG}-b", "-m", "RQ1 again")

    assert main(["open", "--tag", f"{TAG}-b"]) == 0
    assert len(LEDGER.read_text("utf-8").splitlines()) == 3
    assert "opening number 2" in caplog.text


def test_documents_and_reproduction_plans_may_change_after_the_tag(repo: Path) -> None:
    Path("docs/ölçüm notu.md").write_text("Koşu günlüğü\n", "utf-8")
    Path("configs/reproduce/test.yaml").write_text("inputs: {}\n", "utf-8")
    _commit("notes")
    Path("docs/plan.md").write_text("Uncommitted\n", "utf-8")

    assert main(["check", "--tag", TAG]) == 0


def _change_code_later() -> None:
    Path("scripts/policy.py").write_text("THRESHOLD = 2\n", "utf-8")
    _commit("tuned after the tag")


def _change_code_uncommitted() -> None:
    Path("scripts/policy.py").write_text("THRESHOLD = 2\n", "utf-8")


def _swap_test_file() -> None:
    TEST.write_bytes(b'{"item_id": "num-05"}\n')


def _forget_the_hash() -> None:
    Path("README.md").write_text("| TR-RouteBench (`test/`) | `v1` | TODO | TODO |\n", "utf-8")
    _commit("no hash")
    _git("tag", "-f", "-a", TAG, "-m", "moved")


def _forget_the_registration() -> None:
    Path("PREREG.md").write_text("Ön kayıt\n", "utf-8")
    _commit("no note")
    _git("tag", "-f", "-a", TAG, "-m", "moved")


def _use_a_plain_tag() -> None:
    _git("tag", "-d", TAG)
    _git("tag", TAG)


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (_change_code_later, "scripts/policy.py"),
        (_change_code_uncommitted, "scripts/policy.py"),
        (_swap_test_file, "README.md"),
        (_forget_the_hash, "README.md"),
        (_forget_the_registration, "PREREG.md"),
        (_use_a_plain_tag, "annotated"),
        (lambda: _git("tag", "-d", TAG), "no tag"),
        (TEST.unlink, "frozen"),
    ],
)
def test_the_test_stays_closed_without_a_valid_permit(
    repo: Path, caplog: pytest.LogCaptureFixture, damage: Any, message: str
) -> None:
    damage()
    assert main(["check", "--tag", TAG]) == 1
    assert main(["open", "--tag", TAG]) == 1
    assert message in caplog.text
    assert not LEDGER.exists()


# --- inputs ------------------------------------------------------------------------


class Day:
    """The day of the run: the validation questions of the fixture play the test."""

    def __init__(self, root: Path, fx: Fixture) -> None:
        self.fx = fx
        val = {it.item_id for it in fx.val}
        for item in fx.val:
            if item.scorer_type == "rubric":
                store_answers(fx, item, dict.fromkeys(("small", "medium", "large"), "A ucuz"))
        _write_repo(
            root,
            b"".join(line for line in fx.data.read_bytes().splitlines(True) if _id(line) in val),
        )
        # The train/val file of that day knows nothing about the test questions.
        self.folder = fx.data.parent / "day"
        (self.folder / "items").mkdir(parents=True)
        for name, ids in (("train", {it.item_id for it in fx.train}), ("validation", set())):
            rows = [row for row in read_jsonl(fx.data) if row["item_id"] in ids]
            _write_jsonl(self.folder / "items" / f"{name}.jsonl", rows)
        _write_jsonl(self.folder / "train_val.jsonl", read_jsonl(self.folder / "items/train.jsonl"))
        pinned = {"train": _membership([it.item_id for it in fx.train]), "val": _membership([])}
        (self.folder / "split.json").write_text(
            json.dumps({"seed": 42, "membership_sha256": pinned}), "utf-8"
        )
        _write_jsonl(
            self.folder / "labels.jsonl",
            [row for row in read_jsonl(fx.labels) if row["item_id"] not in val],
        )
        # One embedding run holds both parts, and here a prompt that neither of them has.
        extra = {"item_id": "x", "prompt_sha256": "0" * 64, "model": "e", "embedding": [0.0]}
        rows = [extra, *read_jsonl(fx.embeddings)]
        _write_jsonl(self.folder / "vectors.jsonl", rows)
        cache = {"model": "e", "complete": True, "items_embedded": len(rows), "mean_tokens": 100}
        cache["total_tokens"] = 99 * len(rows)
        (self.folder / "cache.json").write_text(json.dumps(cache), "utf-8")
        self.out = self.folder / "out"

    def inputs(self, *extra: str) -> int:
        options = {
            "--train-val": self.folder / "train_val.jsonl",
            "--release-items-dir": self.folder / "items",
            "--split-manifest": self.folder / "split.json",
            "--labels": self.folder / "labels.jsonl",
            "--embeddings": self.folder / "vectors.jsonl",
            "--embedding-manifest": self.folder / "cache.json",
            "--config": self.fx.config,
            "--models": self.fx.models,
            "--store": self.fx.store,
            "--out-dir": self.out,
        }
        return main(["inputs", *_args(options), *extra])

    def analysis_inputs(self) -> dict[str, Path]:
        return {
            "--data": self.out / "data.jsonl",
            "--release-items-dir": self.out / "items",
            "--split-manifest": self.out / "split_manifest.json",
            "--config": self.fx.config,
            "--models": self.fx.models,
            "--store": self.fx.store,
        }


def _id(line: bytes) -> str:
    return str(json.loads(line)["item_id"])


@pytest.fixture
def day(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Day:
    fx = _build(tmp_path)
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.chdir(root)
    return Day(root, fx)


def test_an_unrecorded_test_file_is_not_scored(day: Day) -> None:
    with pytest.raises(ValueError, match="open"):
        day.inputs()
    assert not day.out.exists()

    main(["open", "--tag", TAG])
    TEST.write_bytes(TEST.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="open"):
        day.inputs()


def test_test_questions_take_the_place_of_validation(day: Day) -> None:
    main(["open", "--tag", TAG])
    assert day.inputs() == 0

    train, evaluated = load_trainval_items(
        day.out / "data.jsonl", day.out / "items", day.out / "split_manifest.json"
    )
    assert train == day.fx.train
    assert evaluated == day.fx.val
    vectors, cache = load_embedding_cache(
        day.out / "embeddings.jsonl", day.out / "embedding_manifest.json", [*train, *evaluated]
    )
    assert len(vectors) == len(train) + len(evaluated)
    assert cache["mean_tokens"] == 100
    # The scored answers give the labels that the fixture states for these questions.
    stated = {row["item_id"]: row["oracle_label"] for row in read_jsonl(day.fx.labels)}
    written = {row["item_id"]: row["oracle_label"] for row in read_jsonl(day.out / "labels.jsonl")}
    assert written == stated
    # Training labels are copied, not recomputed.
    old = (day.folder / "labels.jsonl").read_text("utf-8").splitlines()
    assert (day.out / "labels.jsonl").read_text("utf-8").splitlines()[: len(old)] == old


def test_judge_scores_label_the_comparison_questions(day: Day) -> None:
    scores = [
        {"item_id": "cmp-01", "tier": tier, "repeat_idx": repeat, "score": score}
        for tier, values in JUDGED["cmp-01"][1].items()
        for repeat, score in enumerate(values)
    ]
    (day.folder / "scores.json").write_text(json.dumps(scores), "utf-8")
    main(["open", "--tag", TAG])
    assert day.inputs("--judge-scores", str(day.folder / "scores.json")) == 0

    row = next(r for r in read_jsonl(day.out / "labels.jsonl") if r["item_id"] == "cmp-01")
    assert (row["status"], row["oracle_label"]) == ("labeled", "small")


def test_the_analysis_gives_the_same_results_as_on_validation(day: Day, tmp_path: Path) -> None:
    main(["open", "--tag", TAG])
    day.inputs()
    inputs = {
        **day.analysis_inputs(),
        "--labels": day.out / "labels.jsonl",
        "--embeddings": day.out / "embeddings.jsonl",
        "--embedding-manifest": day.out / "embedding_manifest.json",
        "--out-dir": tmp_path / "on_test",
    }
    assert analyse(["routing", *_args(inputs)]) == 0
    assert analyse(day.fx.routing_args(tmp_path / "on_val")) == 0

    def report(name: str) -> Any:
        return json.loads((tmp_path / name / "router" / "router_val_metrics.json").read_text())

    on_test, on_val = report("on_test"), report("on_val")
    assert on_test["scenarios"] == on_val["scenarios"]
    assert on_test["source"]["test_split_read"] is True
    assert on_val["source"]["test_split_read"] is False
    text = (tmp_path / "on_test" / "router" / "README.md").read_text("utf-8")
    assert "Test bölümü okunmadı" not in text


def test_the_test_size_is_never_computed_from_the_test(day: Day, tmp_path: Path) -> None:
    main(["open", "--tag", TAG])
    day.inputs()

    inputs = {**day.analysis_inputs(), "--out-dir": tmp_path / "size"}
    with pytest.raises(ValueError, match="test split"):
        analyse(["test-size", *_args(inputs)])
    assert not (tmp_path / "size").exists()
