"""Check the proposed texts for comparison rubric lines and golds that weights cannot repair.

The table waits for the owner's decision and changes no data file. This check proves that it closes
every open problem of the audit, touches nothing else and still fits the data. `corrected_rubric`
and `corrected_gold` give the texts for the data version that is built after the decision.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import logging
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.comparison_audit import ComparisonAudit, comparison_items, read_audit

from sayzek.sim.b0_b1 import RouteItem

logger = logging.getLogger(__name__)

ADD, REPLACE, GOLD = "ekle", "degistir", "altin"
RESULT_NOT_ASKED = "sonuc_sorulmuyor"
GOLD_PROBLEMS = {"yanlis": "yanlis_altin", "eksik": "eksik_altin"}


@dataclass(frozen=True)
class Fix:
    """One proposed text; `line` is the number of the replaced rubric line, starting at 1."""

    item_id: str
    action: str
    line: int | None
    problem: str
    old: str
    new: str


def read_fixes(path: Path) -> list[Fix]:
    # Git on Windows writes CRLF, also inside the cells; the dataset has LF.
    text = path.read_text(encoding="utf-8")
    with io.StringIO(text, newline="") as handle:
        return [
            Fix(
                item_id=row["item_id"],
                action=row["islem"],
                line=int(row["madde_no"]) if row["madde_no"] else None,
                problem=row["sorun"],
                old=row["eski"],
                new=row["yeni"],
            )
            for row in csv.DictReader(handle)
        ]


def _line_problem(record: ComparisonAudit, line: int) -> str | None:
    """Why the text of a line may change; None when it has no fault that needs a new text."""
    if record.lines[line - 1] == "yanlis":
        return "yanlis_madde"
    if line in record.reword:
        return "dogruyu_cezalandiriyor"
    if record.lines[line - 1] == "tartismali":
        return "tek_cevap_kabul_ediyor"
    return None


def _cause(record: ComparisonAudit, fix: Fix) -> str | None:
    if fix.action == REPLACE and fix.line is not None:
        return _line_problem(record, fix.line)
    if fix.action == ADD and record.needs_new_line:
        return RESULT_NOT_ASKED
    if fix.action == GOLD:
        return GOLD_PROBLEMS.get(record.gold)
    return None


def corrected_rubric(
    item: RouteItem, record: ComparisonAudit, fixes: Iterable[Fix]
) -> list[tuple[str, int]]:
    """Rubric lines with their weights; replaced and added lines count, as the required ones do."""
    fixes = list(fixes)
    replaced = {fix.line: fix.new for fix in fixes if fix.action == REPLACE}
    lines = [
        (replaced[number], 1) if number in replaced else (text, weight)
        for number, (text, weight) in enumerate(
            zip(item.rubric or [], record.weights, strict=True), start=1
        )
    ]
    return lines + [(fix.new, 1) for fix in fixes if fix.action == ADD]


def corrected_gold(item: RouteItem, fixes: Iterable[Fix]) -> str:
    return next((fix.new for fix in fixes if fix.action == GOLD), item.gold_answer)


def _check_question(item: RouteItem, record: ComparisonAudit, fixes: Sequence[Fix]) -> None:
    current = {REPLACE: item.rubric or [], GOLD: [item.gold_answer], ADD: [""]}
    for fix in fixes:
        if _cause(record, fix) != fix.problem:
            msg = f"Fix without its cause in {fix.item_id}: {fix.action} {fix.line or ''}"
            raise ValueError(msg)
        if current[fix.action][(fix.line or 1) - 1] != fix.old:
            msg = f"The old text of a fix in {fix.item_id} is not the text of the data"
            raise ValueError(msg)
    actions = {fix.action for fix in fixes}
    unfixed = set(record.reword) - {fix.line for fix in fixes}
    if unfixed:
        msg = f"No new text for line {min(unfixed)} of {item.item_id}"
        raise ValueError(msg)
    if record.needs_new_line and ADD not in actions:
        msg = f"No new line for {item.item_id}"
        raise ValueError(msg)
    if record.gold in GOLD_PROBLEMS and GOLD not in actions:
        msg = f"No corrected gold of {item.item_id}"
        raise ValueError(msg)


def check_fixes(
    items: Mapping[str, RouteItem], records: Iterable[ComparisonAudit], fixes: Iterable[Fix]
) -> dict[str, Any]:
    """Count the fixes by problem and the questions by what the correction changes in them."""
    by_item: dict[str, list[Fix]] = defaultdict(list)
    for fix in fixes:
        by_item[fix.item_id].append(fix)
    questions = {"text": 0, "weights_only": 0, "unchanged": 0}
    for record in records:
        mine = by_item[record.item_id]
        _check_question(items[record.item_id], record, mine)
        if any(fix.action != GOLD for fix in mine):
            questions["text"] += 1
        elif all(record.weights):
            questions["unchanged"] += 1
        else:
            questions["weights_only"] += 1
    problems = Counter(fix.problem for own in by_item.values() for fix in own)
    return {"questions": questions, "fixes": dict(sorted(problems.items()))}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("--data", "--audit", "--fixes", "--out"):
        parser.add_argument(name, type=Path, required=True)
    args = parser.parse_args(argv)
    counts = check_fixes(
        comparison_items(args.data), read_audit(args.audit), read_fixes(args.fixes)
    )
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(counts, ensure_ascii=False, indent=2) + "\n")
    logger.info("%s", json.dumps(counts, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
