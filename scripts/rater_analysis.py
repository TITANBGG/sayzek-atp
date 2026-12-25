"""Evaluate the labelling forms: careless raters, human labels, agreement, the checked pool.

All rules were fixed before any response: docs/superpowers/specs/2026-12-25-rater-forms-design.md
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from sayzek.stats.agreement import krippendorff_alpha_nominal

logger = logging.getLogger(__name__)

HEADER = ["form", "kisi", "soru", "cevap"]
LABELS = {"Evet": "same", "Hayır": "different", "Emin değilim": "unclear"}
MAX_WRONG_CONTROLS = 1
MIN_ANSWERS = 3
TARGET_ALPHA = 0.80
SEED = 42

# (form, rater) -> question -> answer
type Answers = dict[tuple[int, int], dict[int, str]]
type Key = Sequence[Mapping[str, Any]]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.split("\n") if line.strip()]


def read_answers(path: Path, key: Key) -> Answers:
    """Read the export of the Apps Script; an unknown or repeated answer stops the evaluation."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    # Excel may have saved the file again with commas.
    delimiter = ";" if ";" in lines[0] else ","
    header, *rows = csv.reader(lines, delimiter=delimiter)
    if header != HEADER:
        msg = f"Expected the columns {HEADER}, found {header}"
        raise ValueError(msg)
    known = {(row["form"], row["question"]) for row in key}
    answers: Answers = defaultdict(dict)
    for form_text, rater_text, question_text, answer in (row for row in rows if row):
        form, rater, question = int(form_text), int(rater_text), int(question_text)
        where = f"form {form}, rater {rater}, question {question}"
        if (form, question) not in known:
            raise ValueError(f"{where}: unknown question")
        if answer not in LABELS:
            raise ValueError(f"{where}: unknown answer {answer!r}")
        if question in answers[form, rater]:
            raise ValueError(f"{where}: answered twice")
        answers[form, rater][question] = answer
    return dict(answers)


def careful_raters(answers: Answers, key: Key) -> set[tuple[int, int]]:
    """Raters with at most one wrong control question; "not sure" and no answer are wrong."""
    controls = defaultdict(list)
    for row in key:
        if row["control"]:
            controls[row["form"]].append((row["question"], "Evet" if row["same"] else "Hayır"))
    return {
        (form, rater)
        for (form, rater), given in answers.items()
        if sum(given.get(question) != right for question, right in controls[form])
        <= MAX_WRONG_CONTROLS
    }


def human_label(given: Sequence[str]) -> str:
    """The answer of more than half of the raters, if there are enough of them."""
    if len(given) < MIN_ANSWERS:
        return "too_few"
    answer, count = Counter(given).most_common(1)[0]
    return LABELS[answer] if 2 * count > len(given) else "unclear"


def alpha_interval(
    units: Sequence[Sequence[str]], n_resamples: int
) -> tuple[float | None, float | None]:
    """95% percentile bootstrap over pairs."""
    rng = random.Random(SEED)
    drawn = (
        krippendorff_alpha_nominal(rng.choices(units, k=len(units))) for _ in range(n_resamples)
    )
    values = sorted(value for value in drawn if value is not None)
    if not values:
        return None, None
    last = len(values) - 1
    return values[round(0.025 * last)], values[round(0.975 * last)]


def main(argv: Sequence[str] | None = None) -> int:
    """Write the report and the pool without the pairs that people do not confirm."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--answers", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--pool", type=Path, default=Path("data/cachebench/dev_pool_1.jsonl"))
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--resamples", type=int, default=10_000)
    args = parser.parse_args(argv)
    key = read_jsonl(args.key)
    pool = read_jsonl(args.pool)
    answers = read_answers(args.answers, key)
    careful = careful_raters(answers, key)

    category = {pair["pair_id"]: pair["category"] for pair in pool}
    units, rows = [], []
    for row in (row for row in key if not row["control"]):
        given = [
            answers[form, rater][row["question"]]
            for form, rater in sorted(careful)
            if form == row["form"] and row["question"] in answers[form, rater]
        ]
        units.append(given)
        label = human_label(given)
        expected = "same" if row["same"] else "different"
        outcome = "agrees" if label == expected else label
        outcome = "differs" if outcome in ("same", "different") else outcome
        rows.append(
            {
                "pair_id": row["pair_id"],
                "category": category[row["pair_id"]],
                "outcome": outcome,
                "answers": dict(Counter(given)),
            }
        )
    outcomes = Counter(row["outcome"] for row in rows)
    dropped = [row["pair_id"] for row in rows if row["outcome"] in ("differs", "unclear")]
    alpha = krippendorff_alpha_nominal(units)
    low, high = alpha_interval(units, args.resamples)
    by_category: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        by_category[row["category"]][row["outcome"]] += 1
    report = {
        "raters": {
            "answered": len(answers),
            "left_out": len(answers) - len(careful),
            "used": len(careful),
        },
        "pairs": {name: outcomes[name] for name in ("agrees", "differs", "unclear", "too_few")},
        "by_category": {name: dict(found) for name, found in sorted(by_category.items())},
        "alpha": {
            "value": alpha,
            "ci_low": low,
            "ci_high": high,
            "target": TARGET_ALPHA,
            "target_met": alpha is not None and alpha >= TARGET_ALPHA,
        },
        "dropped": dropped,
        "rows": rows,
    }
    args.out_dir.mkdir(parents=True)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    (args.out_dir / "report.json").write_bytes(text.encode("utf-8"))
    left = [pair for pair in pool if pair["pair_id"] not in set(dropped)]
    lines = "".join(json.dumps(pair, ensure_ascii=False) + "\n" for pair in left)
    (args.out_dir / "dev_pool_checked.jsonl").write_bytes(lines.encode("utf-8"))
    logger.info("Raters %s, pairs %s, alpha %s", report["raters"], report["pairs"], alpha)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
