"""Audit record of the train/val golds, and two sensitivity scenarios built on it.

`audit` turns the frozen gold-free answers, the second look and the numeric audit into one record
per scored question. `labels` rescores the stored model answers under one scenario:

- `T` (tolerant): every question, any defensible answer counts;
- `K` (strict set): only questions whose gold is the single defensible answer.

The official scorer, data and labels are not changed, no model is called and the test split is not
read. Rules and purpose: docs/superpowers/specs/2026-12-23-gold-check-design.md. `gaps` compares
the small and the large tier per package for any label file.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from sayzek.cascade.tools import validate_tool_calls_against_schema
from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.scoring.metrics import (
    _clean_for_em_f1,
    exact_label_score,
    numbered_options_from_prompt,
    numeric_tolerance_score,
    turkish_token_f1,
)
from sayzek.scoring.oracle import is_sufficient, oracle_label, threshold_for_scorer
from sayzek.scoring.state_match import _extract_actual_trace, _json_exact_equal
from sayzek.sim.b0_b1 import RouteItem, extract_item_tools, score_item
from sayzek.stats.tests import paired_bootstrap_ci

logger = logging.getLogger(__name__)

Status = Literal["verified", "ambiguous", "wrong", "unchecked"]
Scenario = Literal["T", "K"]
Step = tuple[str, dict[str, Any]]
Verdict = Callable[[str, str, int], bool]

DEFECTIVE: tuple[Status, ...] = ("ambiguous", "wrong")
SEEN_BEFORE = "Altınını önceden görmüştüm"
SEEN_MARKS = (SEEN_BEFORE, "kör değil")
# Free text cannot be matched word for word; no task mentions include_history.
IGNORED_ARGUMENTS = frozenset(
    {
        *("aciklama", "body", "description", "gerekce", "iade_nedeni", "iptal_nedeni"),
        *("issue_description", "mesaj", "message", "neden", "note", "notes", "reason"),
        *("resolution_note", "scope", "subject", "include_history"),
    }
)


@dataclass(frozen=True)
class Answer:
    """My answer to one question, written without seeing its gold."""

    main: str
    alternatives: tuple[str, ...]
    note: str


@dataclass(frozen=True)
class SecondLook:
    """Verdict on a gold that was not among the gold-free answers."""

    verdict: str
    reason: str


@dataclass(frozen=True)
class GoldAudit:
    """What the audit says about one gold, and which answers it would accept."""

    item_id: str
    package: str
    status: Status
    accepted: list[str]
    note: str
    blind: bool


# --- Answers that count under the audited golds ------------------------------------


def parse_step(text: str) -> Step:
    """Split `tool {json arguments}`."""
    name, _, arguments = text.partition(" ")
    parsed = json.loads(arguments)
    if not isinstance(parsed, dict):
        msg = f"Not a tool step: {text}"
        raise ValueError(msg)
    return name, parsed


def format_step(step: Step) -> str:
    return f"{step[0]} {json.dumps(step[1], ensure_ascii=False, separators=(',', ':'))}"


def label_accepts(answer: str, options: Sequence[str], accepted: Iterable[str]) -> bool:
    return any(exact_label_score(answer, label, options=options) == 100.0 for label in accepted)


def numeric_accepts(answer: str, golds: Iterable[str]) -> bool:
    return any(numeric_tolerance_score(answer, gold) == 100.0 for gold in golds)


def extraction_accepts(
    answer: str, gold: str, verdicts: Mapping[str, bool], *, gold_is_wrong: bool
) -> bool:
    """Use the recorded reading; without one, only an official match with a sound gold counts."""
    key = _clean_for_em_f1(answer)
    if key in verdicts:
        return verdicts[key]
    if not gold_is_wrong and turkish_token_f1(answer, gold) >= threshold_for_scorer("em_f1"):
        return True
    msg = f"No verdict for the answer {answer!r} (gold {gold!r})"
    raise ValueError(msg)


def _step_matches(call: Step, expected: Step) -> bool:
    """Compare a schema-valid call: an argument given by one side only is optional or not given."""
    if call[0] != expected[0]:
        return False
    return all(
        _json_exact_equal(call[1][name], value)
        for name, value in expected[1].items()
        if name in call[1] and name not in IGNORED_ARGUMENTS
    )


def _take(pool: list[Step], call: Step) -> bool:
    """Remove the first gold step this call matches."""
    for index, step in enumerate(pool):
        if _step_matches(call, step):
            del pool[index]
            return True
    return False


def first_step_accepts(
    tool_calls_json: str | None,
    *,
    accepted: Sequence[Step],
    trace: Sequence[Step],
    tools: Sequence[Mapping[str, Any]],
) -> bool:
    """Accept a defensible first call followed only by distinct gold steps, in any order."""
    try:
        calls = json.loads(tool_calls_json) if tool_calls_json else []
    except ValueError:
        return False
    if not isinstance(calls, list) or not calls:
        return False
    response = {"choices": [{"message": {"tool_calls": calls}}]}
    if not validate_tool_calls_against_schema(response, tools).valid:
        return False
    steps = _extract_actual_trace(calls)
    if not steps or not any(_step_matches(steps[0], step) for step in accepted):
        return False
    pool = list(trace)
    _take(pool, steps[0])
    return all(_take(pool, step) for step in steps[1:])


# --- Audit record ------------------------------------------------------------------


def _is_blind(note: str) -> bool:
    return not any(mark in note for mark in SEEN_MARKS)


def _status_and_order[T](
    item_id: str,
    gold: T,
    mine: Sequence[T],
    look: SecondLook | None,
    same: Callable[[T, T], bool],
) -> tuple[Status, list[T]]:
    """Apply the fixed rules: one defensible answer, several, or a gold that is not one of them."""
    others = [answer for answer in mine if not same(answer, gold)]
    if len(others) < len(mine):
        return ("ambiguous" if others else "verified"), [gold, *others]
    if look is None:
        msg = f"{item_id}: the gold is not among my answers and has no second look"
        raise ValueError(msg)
    if look.verdict == "yanlis":
        return "wrong", others
    return "ambiguous", [gold, *others]


def audit_classification(
    item_id: str, gold: str, options: Sequence[str], answer: Answer, look: SecondLook | None
) -> GoldAudit:
    mine = [options[int(number) - 1] for number in (answer.main, *answer.alternatives)]
    status, accepted = _status_and_order(
        item_id, gold, mine, look, lambda a, b: exact_label_score(a, b) == 100.0
    )
    note = look.reason if look else answer.note
    return GoldAudit(
        item_id, "classification", status, accepted, note, blind=_is_blind(answer.note)
    )


def audit_agent(
    item_id: str, gold_first: Step, answer: Answer, look: SecondLook | None
) -> GoldAudit:
    mine = [parse_step(step) for step in (answer.main, *answer.alternatives)]
    status, accepted = _status_and_order(
        item_id,
        gold_first,
        mine,
        look,
        lambda a, b: a[0] == b[0] and _json_exact_equal(a[1], b[1]),
    )
    note = look.reason if look else answer.note
    return GoldAudit(
        item_id,
        "agent",
        status,
        [format_step(step) for step in accepted],
        note,
        blind=_is_blind(answer.note),
    )


def audit_numeric(row: Mapping[str, Any]) -> GoldAudit:
    """Carry the stage 01 verdict over; its settled corrections stay single-answer questions."""
    other = [str(value) for value in (row.get("other_readings") or {}).values()]
    ambiguous = row["status"] == "decided" or (row["status"] == "verified" and bool(other))
    return GoldAudit(
        str(row["item_id"]),
        "numeric",
        "ambiguous" if ambiguous else "verified",
        [str(row["new_gold"]), *other],
        str(row.get("note") or ""),
        blind=True,
    )


def audit_extraction(
    item_id: str,
    gold: str,
    look: SecondLook | None,
    verdicts: Mapping[str, bool],
    *,
    was_read: bool,
) -> GoldAudit:
    same_content = [answer for answer, accepted in verdicts.items() if accepted]
    if look is None:
        status: Status = "verified" if was_read else "unchecked"
    else:
        status = "wrong" if look.verdict == "yanlis" else "ambiguous"
    accepted = same_content if status == "wrong" else [gold, *same_content]
    return GoldAudit(
        item_id, "extraction", status, accepted, look.reason if look else "", blind=False
    )


# --- Scenarios ---------------------------------------------------------------------


def scenario_rows(
    scenario: Scenario,
    official: Iterable[Mapping[str, Any]],
    audits: Mapping[str, GoldAudit],
    accepts: Verdict,
) -> list[dict[str, Any]]:
    """Return official label rows rescored as right (100) or wrong (0) under one scenario.

    Rows without a label (comparison, ADR-010) are kept unchanged.
    """
    rows = []
    for row in official:
        if row["status"] != "labeled":
            rows.append(dict(row))
            continue
        item_id = str(row["item_id"])
        if scenario == "K" and audits[item_id].status in DEFECTIVE:
            continue
        scores = {
            tier: [
                100.0 if accepts(item_id, tier, repeat) else 0.0
                for repeat in range(len(row["repeat_scores_by_tier"][tier]))
            ]
            for tier in DEFAULT_TIER_ORDER
        }
        sufficient = {tier: is_sufficient(values) for tier, values in scores.items()}
        label = oracle_label(sufficient, DEFAULT_TIER_ORDER)
        rows.append(
            dict(row)
            | {
                "gold_scenario": scenario,
                "repeat_scores_by_tier": scores,
                "sufficient_by_tier": sufficient,
                "oracle_label": label.label,
                "non_monotonic": label.non_monotonic,
            }
        )
    return rows


# --- Files -------------------------------------------------------------------------


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _load_items(path: Path) -> dict[str, RouteItem]:
    return {row["item_id"]: RouteItem.model_validate(row) for row in _read_jsonl(path)}


def _trace(item: RouteItem) -> list[Step]:
    return [
        (step["name"], step["arguments"])
        for step in json.loads(item.gold_answer)["expected_tool_trace"]
    ]


def load_answers(paths: Sequence[Path], alternatives: Path) -> dict[str, Answer]:
    """Read the frozen answers; agent notes of the first file have their own structured list."""
    extra = {row["item_id"]: row["savunulabilir_diger"] for row in _read_csv(alternatives)}
    answers: dict[str, Answer] = {}
    for path in paths:
        for row in _read_csv(path):
            if row["paket"] == "agent":
                other = row["savunulabilir_diger"] or extra.get(row["item_id"], "")
                parts = [part for part in other.split(" || ") if part]
            else:
                parts = [part for part in re.split(r"[,/]", row["savunulabilir_diger"]) if part]
            if row["item_id"] in answers:
                msg = f"Two answers for {row['item_id']}"
                raise ValueError(msg)
            answers[row["item_id"]] = Answer(row["cevap"], tuple(parts), row["not"])
    return answers


def load_verdicts(path: Path) -> dict[str, dict[str, bool]]:
    """Extraction readings by question and normalized answer."""
    verdicts: dict[str, dict[str, bool]] = defaultdict(dict)
    for row in _read_csv(path):
        verdicts[row["item_id"]][_clean_for_em_f1(row["cevap"])] = row["kabul"] == "evet"
    return verdicts


def cmd_audit(args: argparse.Namespace) -> None:
    items = _load_items(args.data)
    answers = load_answers(args.answers, args.agent_alternatives)
    looks = {
        row["item_id"]: SecondLook(row["karar"], row["gerekce"])
        for row in _read_csv(args.second_look)
    }
    verdicts = load_verdicts(args.extraction_verdicts)
    numeric = {row["item_id"]: row for row in _read_jsonl(args.numeric_audit)}
    audits = []
    for item_id, item in items.items():
        look = looks.get(item_id)
        if item.package == "classification":
            options = numbered_options_from_prompt(item.prompt)
            audits.append(
                audit_classification(item_id, item.gold_answer, options, answers[item_id], look)
            )
        elif item.package == "agent":
            audits.append(audit_agent(item_id, _trace(item)[0], answers[item_id], look))
        elif item.package == "numeric":
            audits.append(audit_numeric(numeric[item_id]))
        elif item.package == "extraction":
            was_read = item_id in answers or item_id in verdicts
            audits.append(
                audit_extraction(
                    item_id, item.gold_answer, look, verdicts.get(item_id, {}), was_read=was_read
                )
            )
    _write_jsonl(args.out, (asdict(audit) for audit in audits))
    counts = Counter((audit.package, audit.status) for audit in audits)
    for (package, status), count in sorted(counts.items()):
        logger.info("%s %s: %d", package, status, count)


def _item_accepts(
    item: RouteItem, audit: GoldAudit, row: Mapping[str, Any], verdicts: Mapping[str, bool]
) -> bool:
    text = str(row["response_text"] or "")
    if item.package == "classification":
        return label_accepts(text, numbered_options_from_prompt(item.prompt), audit.accepted)
    if item.package == "numeric":
        return numeric_accepts(text, audit.accepted)
    if item.package == "extraction":
        return extraction_accepts(
            text, item.gold_answer, verdicts, gold_is_wrong=audit.status == "wrong"
        )
    return first_step_accepts(
        row["tool_calls_json"],
        accepted=[parse_step(step) for step in audit.accepted],
        trace=_trace(item),
        tools=extract_item_tools(item) or [],
    )


def _load_responses(
    outputs_dir: Path, official: Mapping[str, Mapping[str, Any]]
) -> tuple[dict[tuple[str, str, int], dict[str, Any]], dict[str, str]]:
    """Read the released answers and check that they are the labelled ones."""
    responses, splits = {}, {}
    for split in ("train", "validation"):
        for row in _read_jsonl(outputs_dir / f"{split}.jsonl"):
            label = official.get(row["item_id"])
            if label is None:
                continue
            key = (row["item_id"], row["tier"], int(row["repeat_idx"]))
            if row["content_hash"] != label["content_hashes_by_tier"][key[1]][key[2]]:
                msg = f"{key}: not the labelled answer"
                raise ValueError(msg)
            responses[key] = row
            splits[row["item_id"]] = split
    if len(responses) != 9 * len(official):
        msg = f"Expected {9 * len(official)} answers, found {len(responses)}"
        raise ValueError(msg)
    return responses, splits


def _check_official_scores(
    items: Mapping[str, RouteItem],
    official: Mapping[str, Mapping[str, Any]],
    responses: Mapping[tuple[str, str, int], Mapping[str, Any]],
) -> None:
    for (item_id, tier, repeat), row in responses.items():
        score = score_item(
            items[item_id],
            str(row["response_text"] or ""),
            tool_calls_json=row["tool_calls_json"],
            agent_scoring="first_step",
        )
        if not math.isclose(score, official[item_id]["repeat_scores_by_tier"][tier][repeat]):
            msg = f"Official score not reproduced for {item_id}/{tier}/{repeat}"
            raise ValueError(msg)


def summarize(
    rows: Sequence[Mapping[str, Any]],
    official: Mapping[str, Mapping[str, Any]],
    splits: Mapping[str, str],
) -> dict[str, Any]:
    """Share of right answers and label counts per split and package, official and scenario."""
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        for split in (splits[row["item_id"]], "all"):
            groups[split, row["package"]].append(row)

    def share(group: Sequence[Mapping[str, Any]], tier: str, *, scenario: bool) -> float:
        hits = [
            score >= (100.0 if scenario else threshold_for_scorer(row["scorer_type"]))
            for row in group
            for score in (row if scenario else official[row["item_id"]])["repeat_scores_by_tier"][
                tier
            ]
        ]
        return round(100.0 * sum(map(bool, hits)) / len(hits), 2)

    return {
        f"{split}/{package}": {
            "n": len(group),
            "accuracy": {
                tier: {
                    "official": share(group, tier, scenario=False),
                    "scenario": share(group, tier, scenario=True),
                }
                for tier in DEFAULT_TIER_ORDER
            },
            "labels": {
                "official": dict(Counter(official[r["item_id"]]["oracle_label"] for r in group)),
                "scenario": dict(Counter(r["oracle_label"] for r in group)),
            },
            "labels_changed": sum(
                official[r["item_id"]]["oracle_label"] != r["oracle_label"] for r in group
            ),
        }
        for (split, package), group in sorted(groups.items())
    }


def tier_gaps(
    rows: Iterable[Mapping[str, Any]], templates: Mapping[str, str]
) -> dict[str, dict[str, Any]]:
    """Small minus large share of right answers per package, resampled by template."""
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["status"] == "labeled":
            groups[row["package"]].append(row)

    def right(row: Mapping[str, Any], tier: str) -> float:
        limit = threshold_for_scorer(row["scorer_type"])
        scores: list[float] = row["repeat_scores_by_tier"][tier]
        return 100.0 * sum(score >= limit for score in scores) / len(scores)

    gaps = {}
    for package, group in sorted(groups.items()):
        ci = paired_bootstrap_ci(
            [right(row, "small") for row in group],
            [right(row, "large") for row in group],
            cluster_ids=[templates[row["item_id"]] for row in group],
        )
        gaps[package] = {
            "n": len(group),
            "clusters": ci.n_clusters,
            "mean": round(ci.mean_diff, 2),
            "low": round(ci.ci_low, 2),
            "high": round(ci.ci_high, 2),
        }
    return gaps


def cmd_gaps(args: argparse.Namespace) -> None:
    templates = {key: item.template_id for key, item in _load_items(args.data).items()}
    result = {str(path): tier_gaps(_read_jsonl(path), templates) for path in args.labels}
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for path, gaps in result.items():
        for package, gap in gaps.items():
            logger.info("%s %s: %s", path, package, gap)


def cmd_labels(args: argparse.Namespace) -> None:
    items = _load_items(args.data)
    audits = {row["item_id"]: GoldAudit(**row) for row in _read_jsonl(args.audit)}
    verdicts = load_verdicts(args.extraction_verdicts)
    all_rows = _read_jsonl(args.labels)
    official = {row["item_id"]: row for row in all_rows if row["status"] == "labeled"}
    responses, splits = _load_responses(args.outputs_dir, official)
    _check_official_scores(items, official, responses)

    def accepts(item_id: str, tier: str, repeat: int) -> bool:
        row = responses[item_id, tier, repeat]
        return _item_accepts(items[item_id], audits[item_id], row, verdicts.get(item_id, {}))

    rows = scenario_rows(args.scenario, all_rows, audits, accepts)
    args.out_dir.mkdir(parents=True, exist_ok=False)
    _write_jsonl(args.out_dir / "oracle_labels.jsonl", rows)
    scored = [row for row in rows if row["status"] == "labeled"]
    dropped = set(official) - {row["item_id"] for row in scored}
    with (
        args.data.open(encoding="utf-8") as source,
        (args.out_dir / "items.jsonl").open("x", encoding="utf-8", newline="\n") as target,
    ):
        target.writelines(line for line in source if json.loads(line)["item_id"] not in dropped)
    summary = {
        "scenario": args.scenario,
        "questions": len(scored),
        "dropped": dict(Counter(f"{audits[i].package}/{audits[i].status}" for i in dropped)),
        "groups": summarize(scored, official, splits),
    }
    (args.out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    logger.info("scenario %s: %d questions, %d dropped", args.scenario, len(scored), len(dropped))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit", help="Write one audit record per scored question.")
    audit.add_argument("--data", type=Path, required=True)
    audit.add_argument("--answers", type=Path, nargs="+", required=True)
    audit.add_argument("--agent-alternatives", type=Path, required=True)
    audit.add_argument("--second-look", type=Path, required=True)
    audit.add_argument("--extraction-verdicts", type=Path, required=True)
    audit.add_argument("--numeric-audit", type=Path, required=True)
    audit.add_argument("--out", type=Path, required=True)
    audit.set_defaults(run=cmd_audit)
    labels = commands.add_parser("labels", help="Rescore the stored answers under one scenario.")
    labels.add_argument("--scenario", choices=("T", "K"), required=True)
    labels.add_argument("--data", type=Path, required=True)
    labels.add_argument("--audit", type=Path, required=True)
    labels.add_argument("--extraction-verdicts", type=Path, required=True)
    labels.add_argument("--outputs-dir", type=Path, required=True, help="Released answers")
    labels.add_argument("--labels", type=Path, required=True, help="Official oracle_labels.jsonl")
    labels.add_argument("--out-dir", type=Path, required=True)
    labels.set_defaults(run=cmd_labels)
    gaps = commands.add_parser("gaps", help="Compare small and large per package.")
    gaps.add_argument("--data", type=Path, required=True)
    gaps.add_argument("--labels", type=Path, nargs="+", required=True)
    gaps.add_argument("--out", type=Path, required=True)
    gaps.set_defaults(run=cmd_gaps)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.run(args)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
