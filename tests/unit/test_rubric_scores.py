"""The step from blind judge verdicts to scores of the official comparison answers."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from scripts.export_comparison_labeling_sheet import (
    decode_blind_sheet,
    export_comparison_labeling_sheet,
)
from scripts.faz1_val_analysis import build_store_context, read_jsonl
from scripts.rubric_scores import main
from scripts.run_comparison_judge import run_judge
from tests.unit.test_comparison_judge_runner import config
from tests.unit.test_faz1_val_analysis import Fixture, _build, _logprobs, _write_jsonl

from sayzek.scoring.judge import JudgeRawResponse
from sayzek.sim.b0_b1 import RouteItem, resolve_output_key
from sayzek.store import OutputRecord

TIERS = ("small", "medium", "large")
# Rubric lines that an answer meets; the fake judge reads them from the answer.
ANSWERS = {"small": "MET 1", "medium": "MET 2", "large": "MET 1 2"}
FULL = {"small": 50.0, "medium": 50.0, "large": 100.0}


class ReadingJudge:
    """Accepts the lines that are named after `MET`; an empty answer gets every line."""

    async def complete(
        self, system_prompt: str, user_prompt: str, *, model_id: str
    ) -> JudgeRawResponse:
        await asyncio.sleep(0)
        _, named, rest = user_prompt.rpartition("MET ")
        met = rest.split("\n")[0].split() if named else ["1", "2"]
        criteria = [{"index": n, "score": int(str(n) in met)} for n in (1, 2)]
        return JudgeRawResponse(
            text=json.dumps({"criteria": criteria}),
            returned_model="pinned",
            tokens_in=20,
            tokens_out=10,
        )


class Case:
    """A stored run of two comparison questions, its blind sheet and the verdicts."""

    def __init__(
        self,
        tmp_path: Path,
        answers: dict[str, str],
        *,
        tiers: Sequence[str] = TIERS,
        stored_as: Mapping[str, str] | None = None,
        **fields: Any,
    ) -> None:
        self.root = tmp_path
        self.fx: Fixture = _build(tmp_path)
        rows = read_jsonl(self.fx.data)
        for row in rows:
            if row["scorer_type"] == "rubric":
                row.update({"rubric": ["fiyat", "süre"], **fields})
        _write_jsonl(self.fx.data, rows)
        self.items = [RouteItem.model_validate(r) for r in rows if r["scorer_type"] == "rubric"]
        ctx = build_store_context(self.fx.config, self.fx.models, self.fx.store)
        for item in self.items:
            for tier in tiers:
                for repeat in range(3):
                    info = ctx.tiers[tier]
                    key = resolve_output_key(
                        item=item,
                        tier=info,
                        model_revision=info.revision,
                        repeat_idx=repeat,
                        **{
                            **ctx.lookup_kwargs(),
                            "tier_sampling_params": ctx.tier_sampling_params.get(tier),
                        },
                    )
                    ctx.store.put(
                        OutputRecord(
                            content_hash=key,
                            item_id=item.item_id,
                            tier=(stored_as or {}).get(tier, tier),
                            model_name=info.name,
                            model_revision=info.revision,
                            sampling_params_json="{}",
                            repeat_idx=repeat,
                            response_text=answers[tier],
                            tokens_in=60,
                            tokens_out=20,
                            latency_ms=100.0,
                            schema_version=2,
                            logprobs_json=_logprobs(-0.1),
                            finish_reason="stop",
                        )
                    )
        self.sheet, self.key = tmp_path / "blind.csv", tmp_path / "key.csv"
        export_comparison_labeling_sheet(
            self.fx.data,  # with the questions of all packages
            self.fx.store,
            self.sheet,
            self.key,
            config_path=self.fx.config,
            models_path=self.fx.models,
            require_complete=True,
            tiers=tiers,
        )
        asyncio.run(run_judge(self.sheet, config(), ReadingJudge(), tmp_path / "judge"))
        self.judge_dir = tmp_path / "judge" / "test"

    def run(self, out: str = "scores.json", *extra: str) -> list[dict[str, Any]]:
        path = self.root / out
        args = {
            "--data": self.fx.data,
            "--config": self.fx.config,
            "--models": self.fx.models,
            "--store": self.fx.store,
            "--sheet": self.sheet,
            "--key": self.key,
            "--judge-dir": self.judge_dir,
            "--out": path,
        }
        assert main([*(str(part) for pair in args.items() for part in pair), *extra]) == 0
        loaded: list[dict[str, Any]] = json.loads(path.read_text("utf-8"))
        return loaded


def _by_tier(rows: list[dict[str, Any]]) -> dict[str, float]:
    found = {(row["tier"], row["score"]) for row in rows}
    assert len(found) == len(TIERS), "every question and repeat has the same answer here"
    return dict(found)


def test_an_answer_belongs_to_the_tier_that_asks_for_it(tmp_path: Path) -> None:
    """The middle tier of owner decision 12, option A, reads answers collected as `small`."""
    assert _by_tier(Case(tmp_path, ANSWERS, stored_as={"medium": "small"}).run()) == FULL


def test_every_official_answer_gets_the_share_of_the_lines_it_meets(tmp_path: Path) -> None:
    rows = Case(tmp_path, ANSWERS).run()

    assert [(r["item_id"], r["tier"], r["repeat_idx"]) for r in rows] == [
        (item, tier, repeat)
        for item in ("cmp-00", "cmp-01")
        for tier in TIERS
        for repeat in range(3)
    ]
    assert _by_tier(rows) == FULL


def test_weights_of_the_data_are_applied_after_the_judge(tmp_path: Path) -> None:
    case = Case(tmp_path, ANSWERS, rubric_weights=[1, 0])

    assert _by_tier(case.run()) == {"small": 100.0, "medium": 0.0, "large": 100.0}
    assert "rubric_weights" not in case.sheet.read_text("utf-8")


def test_an_empty_answer_scores_zero_whatever_the_judge_says(tmp_path: Path) -> None:
    case = Case(tmp_path, {**ANSWERS, "large": " \n"})
    verdicts = read_jsonl(case.judge_dir / "scores.jsonl")
    assert max(row["overall_score"] for row in verdicts) == 100.0

    assert _by_tier(case.run()) == {**FULL, "large": 0.0}


def test_a_missing_verdict_is_never_filled_in(tmp_path: Path) -> None:
    case = Case(tmp_path, ANSWERS)
    path = case.judge_dir / "scores.jsonl"
    rows = read_jsonl(path)
    _write_jsonl(path, rows[1:])

    with pytest.raises(ValueError, match=f"1 answers without a verdict.*{rows[0]['row_id']}"):
        case.run()


def _give_up_on(case: Case, row_ids: set[str]) -> None:
    """Move these rows to the ones that stayed unreadable in all attempts of the judge."""
    rows = read_jsonl(case.judge_dir / "scores.jsonl")
    _write_jsonl(case.judge_dir / "scores.jsonl", [r for r in rows if r["row_id"] not in row_ids])
    lost = [
        {**row, "status": "invalid", "criteria": [], "overall_score": None}
        for row in rows
        if row["row_id"] in row_ids
    ]
    assert len(lost) == len(row_ids)
    _write_jsonl(case.judge_dir / "invalid.jsonl", lost)


def test_a_question_with_an_unreadable_verdict_keeps_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The judge gave no valid reply for one answer: its question leaves in all tiers."""
    monkeypatch.setattr("scripts.rubric_scores.MAX_LOST_SHARE", 0.5)
    case = Case(tmp_path, ANSWERS)
    first = read_jsonl(case.judge_dir / "scores.jsonl")[0]
    _give_up_on(case, {first["row_id"]})
    old, new = case.fx.labels, tmp_path / "new_labels.jsonl"

    rows = case.run("scores.json", "--labels", str(old), "--labels-out", str(new))

    (kept,) = {"cmp-00", "cmp-01"} - {first["item_id"]}
    assert {row["item_id"] for row in rows} == {kept}
    assert len(rows) == 9
    before, after = (p.read_text("utf-8").splitlines() for p in (old, new))
    changed = {json.loads(a)["item_id"] for a, b in zip(after, before, strict=True) if a != b}
    assert changed == {kept}


def test_an_empty_answer_needs_no_verdict(tmp_path: Path) -> None:
    """A judge may well refuse to grade nothing; the answer scores zero either way."""
    case = Case(tmp_path, {**ANSWERS, "large": ""})
    rows = decode_blind_sheet(case.sheet, case.key)
    _give_up_on(case, {row["row_id"] for row in rows if not row["yanit"]})

    assert _by_tier(case.run()) == {**FULL, "large": 0.0}


def test_too_many_unreadable_verdicts_stop_the_step(tmp_path: Path) -> None:
    case = Case(tmp_path, ANSWERS)
    _give_up_on(case, {read_jsonl(case.judge_dir / "scores.jsonl")[0]["row_id"]})

    with pytest.raises(ValueError, match="1 of 2 questions"):
        case.run()


def test_a_partial_sheet_does_not_pass_as_the_whole_run(tmp_path: Path) -> None:
    """One question fewer in the sheet: its answers were never judged."""
    case = Case(tmp_path, ANSWERS)
    rows = read_jsonl(case.fx.data)
    rows.append({**rows[-1], "item_id": "cmp-77", "prompt": "Başka bir soru"})
    _write_jsonl(case.fx.data, rows)

    with pytest.raises(ValueError, match="9 answers are not in the sheet.*cmp-77"):
        case.run()


def test_a_run_of_one_tier_is_scored_on_its_own(tmp_path: Path) -> None:
    """The thinking-off answers exist for the large tier only."""
    case = Case(tmp_path, ANSWERS, tiers=("large",))

    with pytest.raises(ValueError, match="12 answers are not in the sheet"):
        case.run()
    rows = case.run("large.json", "--tiers", "large")
    assert {(row["tier"], row["score"]) for row in rows} == {("large", 100.0)}
    assert len(rows) == 6


def test_labels_need_the_answers_of_every_tier(tmp_path: Path) -> None:
    case = Case(tmp_path, ANSWERS)
    labels = ["--labels", str(case.fx.labels), "--labels-out", str(tmp_path / "n")]

    with pytest.raises(SystemExit):
        case.run("scores.json", "--tiers", "large", *labels)
    assert not (tmp_path / "scores.json").exists()


def test_verdicts_on_other_rubric_lines_are_refused(tmp_path: Path) -> None:
    case = Case(tmp_path, ANSWERS)
    rows = read_jsonl(case.fx.data)
    for row in rows:
        if row["item_id"] == "cmp-01":
            row["rubric"] = ["fiyat", "teslim süresi"]
    _write_jsonl(case.fx.data, rows)

    with pytest.raises(ValueError, match="cmp-01 was judged on other rubric lines"):
        case.run()


def test_verdicts_belong_to_the_answers_of_the_given_run(tmp_path: Path) -> None:
    """The store also holds answers with another thinking mode; those must not slip in."""
    case = Case(tmp_path, ANSWERS)
    lines = case.key.read_text("utf-8").splitlines(keepends=True)
    fields = lines[1].split(",")
    fields[6] = "0" * 64
    case.key.write_text("".join([lines[0], ",".join(fields), *lines[2:]]), "utf-8")

    with pytest.raises(ValueError, match=f"{fields[0]} is not an answer of this run"):
        case.run()


def test_verdicts_of_another_sheet_are_refused(tmp_path: Path) -> None:
    case = Case(tmp_path, ANSWERS)
    case.sheet.write_bytes(case.sheet.read_bytes() + b"\r\n")

    with pytest.raises(ValueError, match="another sheet"):
        case.run()


def test_waiting_label_rows_are_filled_by_the_official_rule(tmp_path: Path) -> None:
    """Two of three repeats at 80 or more; every other row of the file stays as it is."""
    case = Case(tmp_path, {**ANSWERS, "medium": "MET 1 2"})
    old, new = case.fx.labels, tmp_path / "new_labels.jsonl"
    case.run("scores.json", "--labels", str(old), "--labels-out", str(new))

    before, after = (p.read_text("utf-8").splitlines() for p in (old, new))
    changed = {json.loads(a)["item_id"] for a, b in zip(after, before, strict=True) if a != b}
    assert changed == {"cmp-00", "cmp-01"}
    row = next(json.loads(line) for line in after if "cmp-01" in line)
    assert (row["status"], row["oracle_label"]) == ("labeled", "medium")
    assert row["scorer_type"] == "rubric"
    assert row["repeat_scores_by_tier"]["small"] == [50.0, 50.0, 50.0]
    assert row["sufficient_by_tier"] == {"small": False, "medium": True, "large": True}


def test_a_question_that_already_has_a_label_is_not_relabelled(tmp_path: Path) -> None:
    case = Case(tmp_path, ANSWERS)
    rows = read_jsonl(case.fx.labels)
    for row in rows:
        row["status"] = "labeled"
    _write_jsonl(case.fx.labels, rows)

    with pytest.raises(ValueError, match="cmp-00 does not wait for a judge score"):
        case.run("s.json", "--labels", str(case.fx.labels), "--labels-out", str(tmp_path / "n"))


def test_scores_are_never_overwritten(tmp_path: Path) -> None:
    case = Case(tmp_path, ANSWERS)
    case.run()

    with pytest.raises(FileExistsError):
        case.run()
