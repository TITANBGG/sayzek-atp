"""Turn blind judge verdicts into scores of the official comparison answers.

The judge says for every rubric line whether an answer meets it and sees neither the model nor the
weights. This step joins the verdicts with the secret key, applies the weights of the data
(`rubric_weights`, equal ones without that field) and writes the list that
`label_oracle.py --score-overrides` reads. A missing verdict stops the step, and so does one that
belongs to other texts than those of the data and the run: no score is ever filled in. A question
with an answer that the judge could not score in all its attempts stays unscored in every tier; an
empty answer needs no verdict, it always scores zero.

`label_oracle.py` checks the split against the file that also holds the test questions. Where that
file must stay closed, `--labels` and `--labels-out` label the waiting comparison rows of an
existing label file by the same official rule and copy every other row unchanged.

Rules: docs/superpowers/specs/2026-12-23-comparison-scores-design.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.export_comparison_labeling_sheet import decode_blind_sheet, format_rubric_items
from scripts.faz1_val_analysis import StoreContext, build_store_context, read_jsonl

from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.scoring.judge import rubric_score
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.collect import parse_tiers_arg
from sayzek.sim.oracle_pipeline import build_oracle_labels

logger = logging.getLogger(__name__)

# Share of the questions that may stay unscored; the limit of ADR-010 for unreadable verdicts.
MAX_LOST_SHARE = 0.05


def read_verdicts(judge_dir: Path, sheet: Path) -> dict[str, list[int] | None]:
    """Which rubric lines every judged row meets; `None` where the judge gave no valid reply."""
    manifest = json.loads((judge_dir / "manifest.json").read_text(encoding="utf-8"))
    if manifest["input_sha256"] != hashlib.sha256(sheet.read_bytes()).hexdigest():
        msg = f"The verdicts in {judge_dir} belong to another sheet"
        raise ValueError(msg)
    return {row["row_id"]: None for row in read_jsonl(judge_dir / "invalid.jsonl")} | {
        row["row_id"]: [c["score"] for c in sorted(row["criteria"], key=lambda c: c["index"])]
        for row in read_jsonl(judge_dir / "scores.jsonl")
    }


def score_answers(
    questions: Mapping[str, Mapping[str, Any]],
    run: StoreContext,
    repeats: int,
    rows: Sequence[Mapping[str, str]],
    verdicts: Mapping[str, Sequence[int] | None],
    tiers: Sequence[str] = DEFAULT_TIER_ORDER,
) -> list[dict[str, Any]]:
    """Score every answer of the run; `rows` is the sheet joined with its key.

    Rows of questions that the data no longer holds are ignored.
    """
    expected = [
        (item_id, tier, repeat)
        for item_id in sorted(questions)
        for tier in tiers
        for repeat in range(repeats)
    ]
    judged = {(row["item_id"], row["tier"], int(row["repeat_idx"])): row for row in rows}
    if len(judged) != len(rows):
        msg = "The sheet holds an answer twice"
        raise ValueError(msg)
    if missing := [key for key in expected if key not in judged]:
        msg = f"{len(missing)} answers are not in the sheet: {missing[:3]}"
        raise ValueError(msg)
    if open_rows := [judged[k]["row_id"] for k in expected if judged[k]["row_id"] not in verdicts]:
        msg = f"{len(open_rows)} answers without a verdict: {open_rows[:5]}"
        raise ValueError(msg)
    unread = [
        k for k in expected if judged[k]["yanit"].strip() and not verdicts[judged[k]["row_id"]]
    ]
    lost = sorted({item_id for item_id, _, _ in unread})
    if lost:
        msg = f"No valid verdict for an answer of {len(lost)} of {len(questions)} questions: {lost}"
        if len(lost) > MAX_LOST_SHARE * len(questions):
            raise ValueError(msg)
        logger.warning("%s", msg)

    result = []
    for item_id, tier, repeat in expected:
        question, row = questions[item_id], judged[item_id, tier, repeat]
        if row["rubrik_maddeleri"] != format_rubric_items(question["rubric"]):
            msg = f"{item_id} was judged on other rubric lines"
            raise ValueError(msg)
        answer = run.record(RouteItem.model_validate(question), tier, repeat)
        if row["content_hash"] != answer.content_hash:
            msg = f"{row['row_id']} is not an answer of this run"
            raise ValueError(msg)
        if item_id in lost:
            continue
        score = 0.0
        if answer.response_text.strip():
            met = verdicts[row["row_id"]] or ()
            score = rubric_score(met, question.get("rubric_weights") or [1] * len(met))
        result.append(
            {
                "item_id": item_id,
                "tier": tier,
                "repeat_idx": repeat,
                "score": score,
                "content_hash": answer.content_hash,
            }
        )
    return result


def label_waiting(
    lines: Sequence[str],
    questions: Mapping[str, Mapping[str, Any]],
    run: StoreContext,
    repeats: int,
    scores: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Label file lines in which the judged questions carry their oracle label."""
    judged = {row["item_id"] for row in scores}
    labels, _ = build_oracle_labels(
        [RouteItem.model_validate(row) for item_id, row in questions.items() if item_id in judged],
        run.store,
        run.tiers,
        repeat_indices=range(repeats),
        score_overrides={
            (row["item_id"], row["tier"], row["repeat_idx"]): row["score"] for row in scores
        },
        **run.lookup_kwargs(),
    )
    filled = {label.item_id: label.model_dump_json() for label in labels}
    result = []
    for line in lines:
        row = json.loads(line)
        if row["item_id"] in filled and row["status"] != "deferred":
            msg = f"{row['item_id']} does not wait for a judge score"
            raise ValueError(msg)
        result.append(filled.pop(row["item_id"], line))
    if filled:
        msg = f"{len(filled)} judged questions are not in the label file: {sorted(filled)[:3]}"
        raise ValueError(msg)
    return result


def _write_new(path: Path, text: str) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main(argv: Sequence[str] | None = None) -> int:
    """Write the scores of one experiment and one judge run."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    for name, note in (
        ("--data", "Question file with the rubric lines and, if set, their weights"),
        ("--config", "Experiment whose answers were judged"),
        ("--sheet", "Blind sheet that the judge read"),
        ("--key", "Secret key of that sheet"),
        ("--judge-dir", "Output folder of the judge run"),
        ("--out", "JSON list for `label_oracle.py --score-overrides`"),
    ):
        parser.add_argument(name, type=Path, required=True, help=note)
    parser.add_argument("--models", type=Path, default=Path("configs/models.yaml"))
    parser.add_argument("--store", type=Path, default=Path("runs/store-v1"))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument(
        "--tiers", type=parse_tiers_arg, help="Tiers that the experiment asked; default: all"
    )
    parser.add_argument("--labels", type=Path, help="Label file with waiting comparison rows")
    parser.add_argument("--labels-out", type=Path, help="New label file with those rows filled")
    args = parser.parse_args(argv)
    if (args.labels is None) != (args.labels_out is None):
        parser.error("--labels and --labels-out belong together")
    if args.labels is not None and args.tiers is not None:
        parser.error("A label needs the answers of every tier")
    questions = {
        row["item_id"]: row for row in read_jsonl(args.data) if row["scorer_type"] == "rubric"
    }
    run = build_store_context(args.config, args.models, args.store)
    scores = score_answers(
        questions,
        run,
        args.repeats,
        decode_blind_sheet(args.sheet, args.key),
        read_verdicts(args.judge_dir, args.sheet),
        args.tiers or DEFAULT_TIER_ORDER,
    )
    _write_new(args.out, json.dumps(scores, ensure_ascii=False, indent=1) + "\n")
    if args.labels is not None:
        lines = args.labels.read_text(encoding="utf-8").splitlines()
        filled = label_waiting(lines, questions, run, args.repeats, scores)
        _write_new(args.labels_out, "\n".join(filled) + "\n")
    n_scored = len({row["item_id"] for row in scores})
    logger.info("Scored %d answers of %d questions", len(scores), n_scored)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
