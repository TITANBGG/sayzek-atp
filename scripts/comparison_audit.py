"""Audit of the comparison package: what its golds and rubric lines cost a right answer.

`build` turns the frozen decisions into one checked record per question. `summary` counts the
classes and scores two hypothetical short right answers. `labels` writes the validation sheet for
the single measurement of rule N2 (`rubric_detail_bias_rule.py eval-val`). `rule` shows what that
rule alone would repair and measures it on the training questions. `agreement` compares the
records with the older N2 labels.

No model is called, no model answer is read and the test split is not opened. Rules and purpose:
docs/superpowers/specs/2026-12-23-comparison-check-design.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal, cast, get_args

from scripts.rubric_detail_bias_rule import evaluate_item_rubric_weights, evaluate_rule

from sayzek.scoring.oracle import threshold_for_scorer
from sayzek.sim.b0_b1 import RouteItem, load_route_items
from sayzek.stats.agreement import cohen_kappa
from sayzek.stats.tests import paired_bootstrap_ci

logger = logging.getLogger(__name__)

GoldClass = Literal["dogru", "eksik", "belirsiz", "yanlis"]
LineClass = Literal["gerekli", "destek", "istenmeyen", "tartismali", "yanlis"]

LINE_CODES: dict[str, LineClass] = {
    "g": "gerekli",
    "d": "destek",
    "i": "istenmeyen",
    "r": "istenmeyen",
    "t": "tartismali",
    "y": "yanlis",
}
REPEATS_QUESTION = "r"
PUNISHES_TRUTH = "*"
# "yanlis+": only a side statement of the gold is wrong, its main result holds.
SIDE_STATEMENT_ONLY = "+"
REQUIRED: frozenset[LineClass] = frozenset({"gerekli"})
WITH_SUPPORT: frozenset[LineClass] = frozenset({"gerekli", "destek"})


@dataclass(frozen=True)
class ComparisonAudit:
    """Checked reading of one comparison question; line numbers start at 1."""

    item_id: str
    gold: GoldClass
    main_result_wrong: bool
    lines: tuple[LineClass, ...]
    weights: tuple[int, ...]
    repeats_question: tuple[int, ...]
    reword: tuple[int, ...]
    result_in_no_line: bool
    note: str
    seen_before: bool

    @property
    def needs_new_line(self) -> bool:
        """No line that counts asks for the result: none names it or none keeps its weight."""
        return self.result_in_no_line or not any(self.weights)

    def to_row(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> ComparisonAudit:
        fields: dict[str, Any] = {
            key: tuple(value) if isinstance(value, list) else value for key, value in row.items()
        }
        return cls(**fields)


def audit_question(
    decision: Mapping[str, str], n_lines: int, *, seen_before: bool
) -> ComparisonAudit:
    """Expand one row of the decision table and refuse it when it does not fit the question."""
    item_id = decision["item_id"]
    gold = decision["altin"].removesuffix(SIDE_STATEMENT_ONLY)
    if gold not in get_args(GoldClass):
        msg = f"Unknown gold class {decision['altin']!r} for {item_id}"
        raise ValueError(msg)
    codes = re.findall(r"[a-z]\*?", decision["maddeler"])
    if "".join(codes) != decision["maddeler"] or any(code[0] not in LINE_CODES for code in codes):
        msg = f"Unreadable line codes {decision['maddeler']!r} for {item_id}"
        raise ValueError(msg)
    if len(codes) != n_lines:
        msg = f"{len(codes)} codes for {n_lines} rubric lines in {item_id}"
        raise ValueError(msg)
    lines = tuple(LINE_CODES[code[0]] for code in codes)
    numbered = list(enumerate(codes, start=1))
    return ComparisonAudit(
        item_id=item_id,
        gold=cast(GoldClass, gold),
        main_result_wrong=decision["altin"] == "yanlis",
        lines=lines,
        weights=tuple(int(line == "gerekli") for line in lines),
        repeats_question=tuple(n for n, code in numbered if code == REPEATS_QUESTION),
        reword=tuple(n for n, code in numbered if code[0] == "y" or PUNISHES_TRUTH in code),
        result_in_no_line=decision["sonuc_maddede_yok"] == "1",
        note=decision["not"],
        seen_before=seen_before,
    )


def build_records(
    decisions: Iterable[Mapping[str, str]],
    items: Mapping[str, RouteItem],
    *,
    seen_before: Collection[str],
) -> list[ComparisonAudit]:
    """One record per comparison question, in item order."""
    by_id: dict[str, Mapping[str, str]] = {}
    for decision in decisions:
        if decision["item_id"] in by_id:
            msg = f"Two decisions for {decision['item_id']}"
            raise ValueError(msg)
        by_id[decision["item_id"]] = decision
    if set(by_id) != set(items):
        msg = f"Decisions and questions differ: {sorted(set(by_id) ^ set(items))[:5]}"
        raise ValueError(msg)
    return [
        audit_question(
            by_id[item_id],
            len(items[item_id].rubric or []),
            seen_before=item_id in seen_before,
        )
        for item_id in sorted(items)
    ]


def short_answer_score(
    record: ComparisonAudit,
    met: Collection[LineClass],
    *,
    repeats_met: bool = False,
    weights: Sequence[int] | None = None,
) -> float:
    """Score of an answer that meets the lines of the given classes and no others.

    Without `weights` every line counts the same, as in the official scorer today.
    """
    weights = weights or [1] * len(record.lines)
    earned = sum(
        weight
        for number, (line, weight) in enumerate(zip(record.lines, weights, strict=True), start=1)
        if line in met or (repeats_met and number in record.repeats_question)
    )
    return 100.0 * earned / sum(weights)


def n2_label(record: ComparisonAudit) -> int:
    """1 when at least one line rewards a detail that the question does not ask for."""
    return int("istenmeyen" in record.lines)


def _failing(
    records: Sequence[ComparisonAudit], weights: Mapping[str, Sequence[int]] | None = None
) -> dict[str, int]:
    threshold = threshold_for_scorer("rubric")
    weights = weights or {}
    answers = {
        "required": (REQUIRED, False),
        "with_support": (WITH_SUPPORT, False),
        "with_support_and_repeats": (WITH_SUPPORT, True),
    }
    return {
        name: sum(
            short_answer_score(
                record, met, repeats_met=repeats, weights=weights.get(record.item_id)
            )
            < threshold
            for record in records
        )
        for name, (met, repeats) in answers.items()
    }


def _fails(record: ComparisonAudit) -> bool:
    return short_answer_score(record, WITH_SUPPORT) < threshold_for_scorer("rubric")


def _unmet(record: ComparisonAudit) -> int:
    return sum(line not in WITH_SUPPORT for line in record.lines)


def _counts(records: Sequence[ComparisonAudit]) -> dict[str, Any]:
    pass_score = threshold_for_scorer("rubric")
    return {
        "questions": len(records),
        "gold": dict(Counter(record.gold for record in records)),
        "defective_gold": sum(record.gold in {"belirsiz", "yanlis"} for record in records),
        "main_result_wrong": sum(record.main_result_wrong for record in records),
        "lines": dict(Counter(line for record in records for line in record.lines)),
        "lines_repeating_question": sum(len(record.repeats_question) for record in records),
        "reword_lines": sum(len(record.reword) for record in records),
        "reword_questions": sum(bool(record.reword) for record in records),
        "all_lines_required": sum(all(record.weights) for record in records),
        "no_required_line": sum(not any(record.weights) for record in records),
        "result_in_no_line": sum(record.result_in_no_line for record in records),
        "needs_new_line": sum(record.needs_new_line for record in records),
        "one_miss_fails": sum(
            100.0 * (len(record.lines) - 1) / len(record.lines) < pass_score for record in records
        ),
        "fails": _failing(records),
        "fails_by_one_line": sum(_fails(r) and _unmet(r) == 1 for r in records),
        "fails_right_gold": _failing([record for record in records if record.gold == "dogru"]),
    }


def summarize(
    records: Sequence[ComparisonAudit], items: Mapping[str, RouteItem]
) -> dict[str, dict[str, Any]]:
    """Class counts and failing short right answers, for all questions and per difficulty."""
    groups: dict[str, list[ComparisonAudit]] = {"all": list(records)}
    for record in records:
        groups.setdefault(items[record.item_id].difficulty or "none", []).append(record)
    return {name: _counts(group) for name, group in groups.items()}


def carry_over(
    records: Sequence[ComparisonAudit], items: Mapping[str, RouteItem], questions: int
) -> dict[str, Any]:
    """Failing right answers to expect among unread questions of the same generation line.

    The 95 % interval resamples source groups: questions about the same sources share faults.
    """
    fails = [float(_fails(record)) for record in records]
    ci = paired_bootstrap_ci(
        fails,
        [0.0] * len(fails),
        cluster_ids=[items[record.item_id].source_group_id for record in records],
    )
    return {
        "groups": ci.n_clusters,
        "share": ci.mean_diff,
        "low": ci.ci_low,
        "high": ci.ci_high,
        "questions": questions,
        "expected_low": round(ci.ci_low * questions),
        "expected_high": round(ci.ci_high * questions),
    }


def rule_effect(
    records: Sequence[ComparisonAudit], items: Mapping[str, RouteItem]
) -> dict[str, Any]:
    """What rule N2 alone would repair, and the required lines it would drop."""
    weights = {
        record.item_id: evaluate_item_rubric_weights(items[record.item_id]).rubric_weights
        for record in records
    }
    return {
        "fails": _failing(records, weights),
        "required_lines_dropped": sum(
            line == "gerekli" and not weight
            for record in records
            for line, weight in zip(record.lines, weights[record.item_id], strict=True)
        ),
    }


def agreement(records: Iterable[ComparisonAudit], old_labels: Mapping[str, int]) -> dict[str, Any]:
    """Compare the N2 label of each record with the label given in the older reading."""
    new = {r.item_id: n2_label(r) for r in records if r.item_id in old_labels}
    if set(new) != set(old_labels):
        msg = f"No record for {sorted(set(old_labels) - set(new))[:5]}"
        raise ValueError(msg)
    ids = sorted(new)
    only_old = [i for i in ids if old_labels[i] and not new[i]]
    only_new = [i for i in ids if new[i] and not old_labels[i]]
    return {
        "questions": len(ids),
        "both_one": sum(new[i] and old_labels[i] for i in ids),
        "both_zero": sum(not new[i] and not old_labels[i] for i in ids),
        "only_old": len(only_old),
        "only_new": len(only_new),
        "agreement": 1.0 - (len(only_old) + len(only_new)) / len(ids),
        "kappa": cohen_kappa([old_labels[i] for i in ids], [new[i] for i in ids]),
        "only_old_ids": only_old,
        "only_new_ids": only_new,
    }


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_audit(path: Path) -> list[ComparisonAudit]:
    with path.open(encoding="utf-8") as handle:
        return [ComparisonAudit.from_row(json.loads(line)) for line in handle if line.strip()]


def comparison_items(path: Path) -> dict[str, RouteItem]:
    return {item.item_id: item for item in load_route_items(path) if item.package == "comparison"}


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def cmd_build(args: argparse.Namespace) -> None:
    seen = {row["item_id"] for row in _read_csv(args.answers) if row["onceden_goruldu"]}
    records = build_records(
        _read_csv(args.decisions), comparison_items(args.data), seen_before=seen
    )
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record.to_row(), ensure_ascii=False) + "\n")
    logger.info("%d records written to %s", len(records), args.out)


def cmd_summary(args: argparse.Namespace) -> None:
    records = read_audit(args.audit)
    items = comparison_items(args.data)
    unseen = [record for record in records if not record.seen_before]
    result: dict[str, dict[str, Any]] = {
        "tum": summarize(records, items),
        "gorulmemis": summarize(unseen, items),
    }
    for subset in args.subset:
        name, _, path = subset.partition("=")
        ids = set(comparison_items(Path(path)))
        result[name] = summarize([r for r in records if r.item_id in ids], items)
    logger.info("%s", json.dumps({k: v["all"] for k, v in result.items()}, ensure_ascii=False))
    if args.carry_over_to:
        result["aktarim"] = carry_over(records, items, args.carry_over_to)
        logger.info("%s", json.dumps(result["aktarim"], ensure_ascii=False))
    _write_json(args.out, result)


def cmd_labels(args: argparse.Namespace) -> None:
    ids = set(comparison_items(args.data))
    with args.out.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["row_id", "item_id", "ayrinti_odulu_var"])
        for record in read_audit(args.audit):
            if record.item_id in ids:
                writer.writerow([record.item_id, record.item_id, n2_label(record)])


def cmd_rule(args: argparse.Namespace) -> None:
    records = read_audit(args.audit)
    measured = comparison_items(args.measure_on)
    labels = {r.item_id: n2_label(r) for r in records if r.item_id in measured}
    result = {
        "measured": evaluate_rule(measured, labels).model_dump(),
        "effect": rule_effect(records, comparison_items(args.data)),
    }
    _write_json(args.out, result)
    logger.info("%s", json.dumps(result, ensure_ascii=False))


def cmd_agreement(args: argparse.Namespace) -> None:
    old = {row["item_id"]: int(row["ayrinti_odulu_var"]) for row in _read_csv(args.old_labels)}
    result = agreement(read_audit(args.audit), old)
    _write_json(args.out, result)
    logger.info("%s", json.dumps(result, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="Write one checked record per question.")
    build.add_argument("--data", type=Path, required=True)
    build.add_argument("--decisions", type=Path, required=True)
    build.add_argument("--answers", type=Path, required=True, help="Frozen blind answers")
    build.set_defaults(run=cmd_build)

    summary = commands.add_parser("summary", help="Count classes and failing short right answers.")
    summary.add_argument("--data", type=Path, required=True)
    summary.add_argument("--audit", type=Path, required=True)
    summary.add_argument(
        "--subset", action="append", default=[], help="NAME=FILE, summarized separately"
    )
    summary.add_argument(
        "--carry-over-to", type=int, help="Number of unread questions to estimate for"
    )
    summary.set_defaults(run=cmd_summary)

    labels = commands.add_parser("labels", help="Write the N2 labels of the questions in --data.")
    labels.add_argument("--data", type=Path, required=True)
    labels.add_argument("--audit", type=Path, required=True)
    labels.set_defaults(run=cmd_labels)

    rule = commands.add_parser("rule", help="Show what rule N2 alone would repair.")
    rule.add_argument("--data", type=Path, required=True)
    rule.add_argument("--audit", type=Path, required=True)
    rule.add_argument(
        "--measure-on",
        type=Path,
        required=True,
        help="Training questions; validation has its own single measurement",
    )
    rule.set_defaults(run=cmd_rule)

    again = commands.add_parser("agreement", help="Compare with the older N2 labels.")
    again.add_argument("--audit", type=Path, required=True)
    again.add_argument("--old-labels", type=Path, required=True)
    again.set_defaults(run=cmd_agreement)

    for command in (build, summary, labels, rule, again):
        command.add_argument("--out", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.run(args)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
