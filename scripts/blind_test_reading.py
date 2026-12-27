"""Blind reading of the test golds of TR-RouteBench by a reader who does not develop the router.

`export` writes the test questions of the packages to read, one file per package, with nothing but
the text and the tool definitions. `reveal` writes the full questions for the second step, but only
once the reader's answers are committed. `compare` sets those answers against the golds and logs
counts only, so that whoever runs it does not see the test content.

No model answer is read and no score is computed. Rules:
docs/superpowers/specs/2026-12-28-test-gold-audit-design.md
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import subprocess
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from scripts.gold_scenarios import Step, format_step, numeric_accepts, parse_step

from sayzek.scoring.metrics import exact_label_score, numbered_options_from_prompt
from sayzek.scoring.state_match import _json_exact_equal

logger = logging.getLogger(__name__)

# Extraction golds stayed under the 5 % limit of the train/validation check.
PACKAGES = ("numeric", "classification", "agent", "comparison")
READING_FIELDS = ["item_id", "cevap", "savunulabilir_diger", "not"]
SEPARATOR = " || "

Verdict = Literal["ayni", "belirsiz", "farkli"]


def test_rows(
    parent: Sequence[Mapping[str, Any]], train_val: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Questions of the packages to read that are in neither train nor validation."""
    known = {row["item_id"] for row in train_val}
    if missing := known - {row["item_id"] for row in parent}:
        msg = f"Not in the parent file: {sorted(missing)[:5]}"
        raise ValueError(msg)
    rows = [dict(row) for row in parent if row["item_id"] not in known]
    for field in ("template_id", "source_group_id"):
        if {row[field] for row in rows} & {row[field] for row in train_val}:
            msg = f"{field} shared with train or validation"
            raise ValueError(msg)
    return sorted(
        (row for row in rows if row["package"] in PACKAGES), key=lambda row: str(row["item_id"])
    )


def blind_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """The question as a model would get it; every other field could give the gold away."""
    blind = {"item_id": row["item_id"], "prompt": row["prompt"]}
    if row["package"] == "agent":
        blind["tools"] = row["agent_spec"]["tools"]
    return blind


def _first_step(row: Mapping[str, Any]) -> Step:
    step = json.loads(row["gold_answer"])["expected_tool_trace"][0]
    return step["name"], step["arguments"]


def _same_step(first: Step, second: Step) -> bool:
    return first[0] == second[0] and _json_exact_equal(first[1], second[1])


def _matcher(row: Mapping[str, Any]) -> Callable[[str], bool]:
    """Whether one answer of the reader is the gold."""
    gold = str(row["gold_answer"])
    if row["package"] == "numeric":
        return lambda answer: numeric_accepts(answer, [gold])
    if row["package"] == "classification":
        options = numbered_options_from_prompt(str(row["prompt"]))
        return lambda answer: exact_label_score(gold, options[int(answer) - 1]) == 100.0
    return lambda answer: _same_step(parse_step(answer), _first_step(row))


def compare_row(row: Mapping[str, Any], reading: Mapping[str, str]) -> dict[str, Any]:
    """One record: the gold is the only answer, one of several, or none of the reader's answers."""
    others = [part for part in reading["savunulabilir_diger"].split(SEPARATOR) if part]
    is_gold = _matcher(row)
    main_is_gold = is_gold(reading["cevap"])
    matches = [main_is_gold, *map(is_gold, others)]
    verdict: Verdict = "farkli" if not any(matches) else "ayni" if all(matches) else "belirsiz"
    agent = row["package"] == "agent"
    return {
        "item_id": row["item_id"],
        "package": row["package"],
        "verdict": verdict,
        "main_is_gold": main_is_gold,
        "gold": format_step(_first_step(row)) if agent else row["gold_answer"],
        "reading": reading["cevap"],
        "other_readings": others,
        "note": reading["not"],
    }


def compare(
    rows: Sequence[Mapping[str, Any]], readings: Sequence[Mapping[str, str]]
) -> list[dict[str, Any]]:
    by_id = {reading["item_id"]: reading for reading in readings}
    wanted = {str(row["item_id"]) for row in rows}
    if len(by_id) != len(readings) or set(by_id) != wanted:
        msg = f"Answers and questions differ: {sorted(set(by_id) ^ wanted)[:5]}"
        raise ValueError(msg)
    return [compare_row(row, by_id[str(row["item_id"])]) for row in rows]


def _is_committed(path: Path) -> bool:
    """The file is tracked and has no change since the last commit."""
    git = ["git", "status", "--porcelain", "--ignored", "--", str(path)]
    status = subprocess.run(git, capture_output=True, text=True, check=True).stdout  # noqa: S603
    return path.is_file() and not status.strip()


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)


def _reading_path(folder: Path, package: str) -> Path:
    return folder / f"okuma_{package}.csv"


def _read_readings(folder: Path, package: str) -> list[dict[str, str]]:
    path = _reading_path(folder, package)
    if not _is_committed(path):
        msg = f"Commit {path} before the golds are opened"
        raise ValueError(msg)
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != READING_FIELDS:
            msg = f"{path} needs the columns {READING_FIELDS}"
            raise ValueError(msg)
        return list(reader)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("export", "reveal", "compare"))
    parser.add_argument("--parent", type=Path, default=Path("data/routebench/v1_draft4.jsonl"))
    parser.add_argument(
        "--train-val", type=Path, default=Path("data/routebench/train_val_1768_v1_draft4.jsonl")
    )
    parser.add_argument("--package", choices=PACKAGES, action="append")
    parser.add_argument("--readings", type=Path, help="Folder of the committed answers")
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command != "export" and args.readings is None:
        parser.error(f"{args.command} needs --readings")

    rows = test_rows(_read_jsonl(args.parent), _read_jsonl(args.train_val))
    for package in args.package or PACKAGES:
        chosen = [row for row in rows if row["package"] == package]
        if args.command == "export":
            _write_jsonl(args.out_dir / f"{package}.jsonl", [blind_row(row) for row in chosen])
            logger.info("%s: %d questions", package, len(chosen))
            continue
        readings = _read_readings(args.readings, package)
        if args.command == "reveal":
            _write_jsonl(args.out_dir / f"acik_{package}.jsonl", chosen)
            continue
        if package == "comparison":  # read line by line, see scripts/comparison_audit.py
            continue
        records = compare(chosen, readings)
        _write_jsonl(args.out_dir / f"denetim_{package}.jsonl", records)
        logger.info("%s: %s", package, dict(Counter(record["verdict"] for record in records)))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
