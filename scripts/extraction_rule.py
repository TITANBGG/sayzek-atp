"""Measure the content rule for the extraction package against the recorded readings.

The rule itself is `sayzek.scoring.content_rule`. Train and validation are reported separately.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from scripts.gold_scenarios import _load_items, _read_jsonl, load_verdicts

from sayzek.scoring.content_rule import content_match, split_extraction_prompt
from sayzek.scoring.metrics import _clean_for_em_f1, turkish_token_f1
from sayzek.scoring.oracle import threshold_for_scorer
from sayzek.sim.b0_b1 import RouteItem

logger = logging.getLogger(__name__)


def sibling_answers(item_id: str, groups: Mapping[str, str], golds: Mapping[str, str]) -> list[str]:
    """Golds of the other questions on the same passage: realistic wrong answers."""
    return [
        gold
        for other, gold in golds.items()
        if other != item_id and groups[other] == groups[item_id] and gold != golds[item_id]
    ]


@dataclass
class Tally:
    """Counts of one split and the cases in which the rule and the reading disagree."""

    counts: Counter[str] = field(default_factory=Counter)
    disagreements: dict[str, list[list[str]]] = field(default_factory=lambda: defaultdict(list))


def _matches(item: RouteItem, answer: str) -> tuple[bool, bool]:
    """Return the official decision and the proposed one, which only adds acceptances."""
    passage, question = split_extraction_prompt(item.prompt)
    official = turkish_token_f1(answer, item.gold_answer) >= threshold_for_scorer("em_f1")
    proposed = official or content_match(
        passage=passage, question=question, gold=item.gold_answer, answer=answer
    )
    return official, proposed


def _tally_answers(
    tally: Tally,
    rows: Iterable[Mapping[str, Any]],
    items: Mapping[str, RouteItem],
    verdicts: Mapping[str, Mapping[str, bool]],
) -> None:
    seen: set[tuple[str, str]] = set()
    for row in rows:
        item, answer = items[row["item_id"]], str(row["response_text"] or "")
        key = _clean_for_em_f1(answer)
        official, proposed = _matches(item, answer)
        right = verdicts.get(item.item_id, {}).get(key, official)
        name = f"{'right' if right else 'wrong'}_{'accepted' if proposed else 'rejected'}"
        tally.counts[f"answers_official_{'accepted' if official else 'rejected'}"] += 1
        tally.counts[f"answers_{name}"] += 1
        if official or (item.item_id, key) in seen:
            continue
        seen.add((item.item_id, key))
        tally.counts[f"distinct_below_threshold_{name}"] += 1
        if right != proposed:
            tally.disagreements[name].append([item.item_id, item.gold_answer, answer])


def _tally_siblings(tally: Tally, items: Mapping[str, RouteItem]) -> None:
    groups = {key: item.source_group_id for key, item in items.items()}
    golds = {key: item.gold_answer for key, item in items.items()}
    for item_id, item in items.items():
        for other in sibling_answers(item_id, groups, golds):
            official, proposed = _matches(item, other)
            tally.counts["siblings"] += 1
            tally.counts["siblings_accepted_official"] += official
            tally.counts["siblings_accepted_proposed"] += proposed
            if proposed:
                tally.disagreements["siblings"].append([item_id, item.gold_answer, other])


def measure(args: argparse.Namespace) -> dict[str, Any]:
    wrong = {row["item_id"] for row in _read_jsonl(args.audit) if row["status"] == "wrong"}
    items = {
        key: item
        for key, item in _load_items(args.data).items()
        if item.package == "extraction" and key not in wrong
    }
    verdicts = load_verdicts(args.extraction_verdicts)
    result: dict[str, Any] = {}
    for split in ("train", "validation"):
        rows = [
            r for r in _read_jsonl(args.outputs_dir / f"{split}.jsonl") if r["item_id"] in items
        ]
        tally = Tally()
        _tally_answers(tally, rows, items, verdicts)
        _tally_siblings(tally, {row["item_id"]: items[row["item_id"]] for row in rows})
        result[split] = {
            "counts": dict(sorted(tally.counts.items())),
            "disagreements": dict(tally.disagreements),
        }
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--extraction-verdicts", type=Path, required=True)
    parser.add_argument("--outputs-dir", type=Path, required=True, help="Released answers")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    result = measure(args)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for split, part in result.items():
        logger.info("%s %s", split, part["counts"])
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
