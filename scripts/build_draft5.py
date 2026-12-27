"""Candidate data version `draft5`: the audited golds and rubric lines written into the questions.

`build` gives every scored question its list of accepted answers, corrects the wrong golds and
applies the comparison fixes. `measure` rescores the released answers and compares them with the
tolerant scenario of the gold audit, where a reader decided the extraction answers.

The candidate becomes official only when the raters' kit meets the condition in PREREG.md §8.3.
Existing data files do not change, no model is called and the test split is not opened.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.comparison_audit import ComparisonAudit, read_audit
from scripts.comparison_fixes import Fix, corrected_gold, corrected_rubric, read_fixes
from scripts.frozen_test import gold_points
from scripts.gold_scenarios import GoldAudit, _read_csv, _read_jsonl, _write_jsonl

from sayzek.scoring.oracle import threshold_for_scorer
from sayzek.scoring.state_match import _step_matches, parse_step
from sayzek.sim.b0_b1 import RouteItem, score_item

logger = logging.getLogger(__name__)


def _agent_gold(gold: str, first: str) -> str:
    """Put the right first step in front; the other steps keep their order.

    The audit names only the arguments that the task fixes, so the full step comes from the trace
    when it is there.
    """
    accepted = parse_step(first)
    parsed = json.loads(gold)
    trace = parsed["expected_tool_trace"]
    same = [step for step in trace if _step_matches((step["name"], step["arguments"]), accepted)]
    start = same[0] if same else {"arguments": accepted[1], "name": accepted[0]}
    parsed["expected_tool_trace"] = [start, *(step for step in trace if step is not start)]
    return json.dumps(parsed, ensure_ascii=False)


def scored_question(row: Mapping[str, Any], audit: GoldAudit, right_answer: str) -> dict[str, Any]:
    """Add the accepted answers and replace a wrong gold.

    Accepted extraction answers of the audit are model answers. Only an ambiguous question, which
    has no single gold, takes them over; elsewhere the content rule decides.
    """
    wrong = audit.status == "wrong"
    accepted = list(audit.accepted)
    if audit.package == "extraction" and audit.status != "ambiguous":
        accepted = [right_answer if wrong else str(row["gold_answer"])]
    if not all(accepted):
        msg = f"{audit.item_id}: no right answer recorded for a wrong gold"
        raise ValueError(msg)
    gold = str(row["gold_answer"])
    if wrong:
        gold = _agent_gold(gold, accepted[0]) if audit.package == "agent" else accepted[0]
    return dict(row) | {"gold_answer": gold, "accepted_answers": accepted}


def comparison_question(
    row: Mapping[str, Any], record: ComparisonAudit, fixes: Sequence[Fix]
) -> dict[str, Any]:
    item = RouteItem.model_validate(row)
    lines = corrected_rubric(item, record, fixes)
    return dict(row) | {
        "gold_answer": corrected_gold(item, fixes),
        "rubric": [text for text, _ in lines],
        "rubric_weights": [weight for _, weight in lines],
    }


def build(args: argparse.Namespace) -> None:
    audits = {row["item_id"]: GoldAudit(**row) for row in _read_jsonl(args.audit)}
    right = {row["item_id"]: row["dogru_cevap"] for row in _read_csv(args.second_look)}
    records = {record.item_id: record for record in read_audit(args.comparison_audit)}
    fixes = read_fixes(args.comparison_fixes)
    old_rows = _read_jsonl(args.data)
    rows = []
    for row in old_rows:
        item_id = row["item_id"]
        if row["package"] == "comparison":
            own = [fix for fix in fixes if fix.item_id == item_id]
            rows.append(comparison_question(row, records[item_id], own))
        else:
            rows.append(scored_question(row, audits[item_id], right.get(item_id, "")))
    if broken := [row["item_id"] for row in rows if gold_points(row) != 100.0]:
        msg = f"The gold itself does not get full marks: {broken[:5]}"
        raise ValueError(msg)
    _write_jsonl(args.out, rows)
    counts: Counter[str] = Counter()
    for old, new in zip(old_rows, rows, strict=True):
        package = new["package"]
        counts[f"{package}: questions"] += 1
        counts[f"{package}: gold changed"] += old["gold_answer"] != new["gold_answer"]
        counts[f"{package}: several answers"] += len(new.get("accepted_answers") or []) > 1
        counts[f"{package}: rubric changed"] += old.get("rubric") != new.get("rubric")
        counts[f"{package}: lines without weight"] += 0 in new.get("rubric_weights", [])
    for name, count in sorted(counts.items()):
        logger.info("%s %d", name, count)


def measure(args: argparse.Namespace) -> None:
    """Count the answers that the new scorer judges differently from the scenario labels."""
    items = {
        row["item_id"]: RouteItem.model_validate(row)
        for row in _read_jsonl(args.data)
        if row["package"] != "comparison"
    }
    labels = {row["item_id"]: row for row in _read_jsonl(args.labels) if row["item_id"] in items}
    counts: Counter[str] = Counter()
    for split in ("train", "validation"):
        for row in _read_jsonl(args.outputs_dir / f"{split}.jsonl"):
            item = items.get(row["item_id"])
            if item is None:
                continue
            text = str(row["response_text"] or "")
            new = score_item(item, text, tool_calls_json=row["tool_calls_json"]) == 100.0
            scores = labels[item.item_id]["repeat_scores_by_tier"][row["tier"]]
            passing = threshold_for_scorer(item.scorer_type)
            reference = scores[int(row["repeat_idx"])] >= passing
            verdict = "same" if new == reference else "only_new" if new else "only_reference"
            counts[f"{item.package} {split} {verdict}"] += 1
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(dict(sorted(counts.items())), indent=2) + "\n")
    logger.info("%s", json.dumps(dict(sorted(counts.items())), indent=1))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(required=True)
    options = {
        build: ("data", "audit", "second-look", "comparison-audit", "comparison-fixes", "out"),
        measure: ("data", "labels", "outputs-dir", "out"),
    }
    for command, names in options.items():
        sub = commands.add_parser(command.__name__)
        for name in names:
            sub.add_argument(f"--{name}", type=Path, required=True)
        sub.set_defaults(run=command)
    args = parser.parse_args(argv)
    args.run(args)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
