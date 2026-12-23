"""Freeze, open and prepare the test split of TR-RouteBench (task 1.11, Hard Gate 7).

`freeze` writes the test questions once and prints their hash for the table in `README.md`.
`check` tells whether the test may be used: the owner's annotated tag is named in `PREREG.md`,
only documents and reproduction plans changed since that tag, and the file has the hash of the
README. `open` checks the same and records the opening in a ledger. `inputs` scores the stored
answers to a recorded test file and writes the inputs of the analysis scripts with the test
questions in the place of the validation questions: the policies are trained on train and
evaluated by the code that ran on validation, and nothing is selected on the test.

Rules: docs/superpowers/specs/2026-12-23-test-run-design.md
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import re
import stat
import subprocess
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.derive_trainval_inputs import SPLIT_FILES, kept_embedding_lines, load_splits
from scripts.export_comparison_labeling_sheet import format_rubric_items
from scripts.faz1_val_analysis import (
    TEST_SPLIT,
    _membership_sha256,
    _write_json,
    build_store_context,
    mean_prompt_tokens,
    read_jsonl,
)
from scripts.run_comparison_judge import parse_rubric

from sayzek.scoring.judge import rubric_score
from sayzek.sim.b0_b1 import RouteItem, score_item
from sayzek.sim.oracle_pipeline import build_oracle_labels

logger = logging.getLogger(__name__)

FROZEN = Path("data/routebench/test/v1.jsonl")
LEDGER = Path("docs/reports/test-acilislari.csv")
LEDGER_FIELDS = ("opened_at_utc", "tag", "commit", "test_sha256")
# These may change between the tag and the opening; everything else fixes the experiment.
FREE_PATHS = ("docs/", "configs/reproduce/")
README_ROW = re.compile(r"^\| TR-RouteBench \(`test/`\) .*`([0-9a-f]{64})`", re.MULTILINE)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_rows(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)


# --- Freeze ------------------------------------------------------------------------


def gold_points(row: Mapping[str, Any]) -> float:
    """Points of an answer that repeats the gold; anything below 100 means a broken gold."""
    item = RouteItem.model_validate(row)
    if item.scorer_type == "rubric":
        criteria = parse_rubric(format_rubric_items(item.rubric))  # as the judge will read them
        met = [1] * len(criteria)
        return rubric_score(met, row.get("rubric_weights") or met)
    calls = None
    if item.scorer_type == "state_match":
        first = json.loads(item.gold_answer)["expected_tool_trace"][0]
        function = {"name": first["name"], "arguments": json.dumps(first["arguments"])}
        calls = json.dumps([{"id": "gold", "type": "function", "function": function}])
    return score_item(item, item.gold_answer, tool_calls_json=calls, agent_scoring="first_step")


def _is_sound(row: Mapping[str, Any]) -> bool:
    try:
        return gold_points(row) == 100.0
    except (ValueError, LookupError, TypeError):
        return False


def _empty_fields(
    row: Mapping[str, Any], others: Sequence[Mapping[str, Any]], empty: Sequence[Any] = (None, [])
) -> list[str]:
    """Fields that every other question of the same package fills, but not this one."""
    filled = [
        {name for name, value in other.items() if value not in empty}
        for other in others
        if other["package"] == row["package"]
    ]
    usual = set.intersection(*filled) if filled else set()
    return sorted(name for name in usual if row.get(name) in empty)


def freeze(args: argparse.Namespace) -> int:
    """Write the test questions after checking that they are the test part of the pinned split."""
    parent = {row["item_id"]: row for row in read_jsonl(args.parent)}
    pinned = json.loads(args.split_manifest.read_text(encoding="utf-8"))["membership_sha256"]
    members = {
        split: {str(row["item_id"]) for row in read_jsonl(args.release_items_dir / name)}
        for split, name in SPLIT_FILES.items()
    }
    members["test"] = set(parent) - members["train"] - members["val"]
    for split, ids in members.items():
        if _membership_sha256(ids) != pinned[split]:
            msg = f"{split} membership does not match the pinned split"
            raise ValueError(msg)

    rows = read_jsonl(args.questions)
    questions = [RouteItem.model_validate(row) for row in rows]
    ids = {it.item_id for it in questions}
    if len(ids) != len(rows):
        msg = "A question occurs twice"
        raise ValueError(msg)
    if strangers := sorted(ids - members["test"]):
        msg = f"Not in the test part of the pinned split: {strangers[:5]}"
        raise ValueError(msg)
    others = read_jsonl(args.train_val)
    for field in ("template_id", "source_group_id"):
        if shared := {row[field] for row in rows} & {row[field] for row in others}:
            msg = f"{field} shared with train or validation: {sorted(shared)[:5]}"
            raise ValueError(msg)
    # Found after the opening, either of these would cost a second opening.
    if broken := [row["item_id"] for row in rows if not _is_sound(row)]:
        msg = f"The official scorer does not give the gold itself full marks: {broken[:5]}"
        raise ValueError(msg)
    if gaps := {row["item_id"]: names for row in rows if (names := _empty_fields(row, others))}:
        msg = f"Fields that every train and validation question fills are empty: {gaps}"
        raise ValueError(msg)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    _write_rows(args.out, rows)
    args.out.chmod(stat.S_IREAD)
    old = [(parent[row["item_id"]], row) for row in rows]
    golds = ("gold_answer", "rubric", "rubric_weights")
    logger.info(
        "Froze %d questions %s: %d dropped, %d with another prompt, %d with another gold",
        len(rows),
        dict(sorted(Counter(it.package for it in questions).items())),
        len(members["test"]) - len(rows),
        sum(before["prompt"] != after["prompt"] for before, after in old),
        sum(any(before.get(k) != after.get(k) for k in golds) for before, after in old),
    )
    logger.info("%s SHA-256 for the table in README.md: %s", args.out, _sha256(args.out))
    return 0


# --- Permit and ledger -------------------------------------------------------------


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, encoding="utf-8", check=False)
    if done.returncode != 0:
        raise LookupError(done.stderr.strip())
    return done.stdout


def permit_problems(tag: str, test: Path) -> list[str]:
    """Everything that keeps the test closed; empty when it may be opened."""
    problems = []
    if f"`{tag}`" not in Path("PREREG.md").read_text(encoding="utf-8"):
        problems.append(f"PREREG.md does not name the tag {tag}")
    match = README_ROW.search(Path("README.md").read_text(encoding="utf-8"))
    if not test.is_file():
        problems.append(f"There is no frozen test file {test}")
    elif match is None or match[1] != _sha256(test):
        problems.append(f"README.md does not hold the hash of {test}")
    try:
        if _git("cat-file", "-t", f"refs/tags/{tag}").strip() != "tag":
            problems.append(f"{tag} is not an annotated tag")
        # Against the working tree, so changes that are not committed count too.
        changed = _git("diff", "--name-only", "-z", tag, "--").split("\0")
        fixed = [path for path in changed if path and not path.startswith(FREE_PATHS)]
        if fixed:
            problems.append(f"Changed since the tag {tag}: {', '.join(fixed)}")
    except LookupError as exc:
        problems.append(f"There is no tag {tag} ({exc})")
    return problems


def _is_permitted(tag: str, test: Path) -> bool:
    problems = permit_problems(tag, test)
    for problem in problems:
        logger.error("%s", problem)
    logger.info("The test split %s", "stays closed" if problems else f"may be used under {tag}")
    return not problems


def read_ledger(path: Path) -> list[dict[str, str]]:
    """Recorded openings, oldest first."""
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def open_test(tag: str, test: Path, ledger: Path) -> int:
    """Record the opening under this tag; repeating it adds nothing."""
    if not _is_permitted(tag, test):
        return 1
    openings = read_ledger(ledger)
    if any(row["tag"] == tag for row in openings):
        logger.info("The opening under %s is already recorded", tag)
        return 0
    commit = _git("rev-list", "-n", "1", tag).strip()
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        if not openings:
            writer.writerow(LEDGER_FIELDS)
        now = datetime.now(UTC).isoformat(timespec="seconds")
        writer.writerow([now, tag, commit, _sha256(test)])
    if openings:
        logger.warning(
            "This is opening number %d of the test; the report must say so", len(openings) + 1
        )
    logger.info("Recorded in %s; commit it with the results", ledger)
    return 0


# --- Inputs of the analysis --------------------------------------------------------


def write_inputs(args: argparse.Namespace) -> int:
    """Score the stored test answers and put the test in the place of validation."""
    if _sha256(args.test) not in {row["test_sha256"] for row in read_ledger(args.ledger)}:
        msg = f"{args.ledger} holds no opening of this test file; run `open` first"
        raise ValueError(msg)
    train = load_splits(args.train_val, args.release_items_dir, args.split_manifest)["train"]
    test = read_jsonl(args.test)
    # One cache for both parts: vectors of two embedding runs may come from two model revisions.
    vectors = kept_embedding_lines(
        args.embeddings, {row["item_id"]: row["prompt"] for row in (*train, *test)}
    )
    cache = json.loads(args.embedding_manifest.read_text(encoding="utf-8"))

    run = build_store_context(args.config, args.models, args.store)
    judged = [] if args.judge_scores is None else json.loads(args.judge_scores.read_text("utf-8"))
    labels, summary = build_oracle_labels(
        [RouteItem.model_validate(row) for row in test],
        run.store,
        run.tiers,
        score_overrides={
            (row["item_id"], row["tier"], row["repeat_idx"]): row["score"] for row in judged
        },
        **run.lookup_kwargs(),
    )
    train_ids = {row["item_id"] for row in train}
    old = [line for line in args.labels.read_text(encoding="utf-8").split("\n") if line]
    kept = [line for line in old if json.loads(line)["item_id"] in train_ids]

    (args.out_dir / "items").mkdir(parents=True)
    _write_rows(args.out_dir / "data.jsonl", [*train, *test])
    for name, rows in zip(SPLIT_FILES.values(), (train, test), strict=True):
        _write_rows(args.out_dir / "items" / name, rows)
    for name, lines in (
        ("labels.jsonl", [*kept, *(label.model_dump_json() for label in labels)]),
        ("embeddings.jsonl", [line.rstrip("\n") for line in vectors]),
    ):
        with (args.out_dir / name).open("x", encoding="utf-8", newline="\n") as handle:
            handle.writelines(line + "\n" for line in lines)
    _write_json(
        args.out_dir / "embedding_manifest.json",
        {
            **cache,
            "items_embedded": len(vectors),
            "mean_tokens": mean_prompt_tokens(cache),
        },
    )
    _write_json(
        args.out_dir / "split_manifest.json",
        {
            "seed": json.loads(args.split_manifest.read_text(encoding="utf-8"))["seed"],
            "evaluated_split": TEST_SPLIT,
            "counts": {"train": len(train), "val": len(test)},
            "membership_sha256": {
                "train": _membership_sha256(train_ids),
                "val": _membership_sha256({row["item_id"] for row in test}),
            },
            "test_sha256": _sha256(args.test),
        },
    )
    logger.info(
        "Prepared %d training and %d test questions, %d of them without a judge score",
        len(train),
        len(test),
        summary.deferred_items,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, required: Sequence[str]) -> argparse.ArgumentParser:
        command = commands.add_parser(name)
        for option in required:
            command.add_argument(option, type=Path, required=True)
        return command

    split = ("--train-val", "--release-items-dir", "--split-manifest")
    add("freeze", ("--questions", "--parent", *split)).add_argument(
        "--out", type=Path, default=FROZEN
    )
    for name in ("check", "open"):
        add(name, ()).add_argument("--tag", required=True, help="Annotated tag of the owner")
    prepare = add(
        "inputs",
        (*split, "--labels", "--embeddings", "--embedding-manifest", "--config", "--out-dir"),
    )
    prepare.add_argument("--judge-scores", type=Path, help="Output of `rubric_scores`")
    prepare.add_argument("--models", type=Path, default=Path("configs/models.yaml"))
    prepare.add_argument("--store", type=Path, default=Path("runs/store-v1"))
    for name, command in commands.choices.items():
        if name != "freeze":
            command.add_argument("--test", type=Path, default=FROZEN)
            command.add_argument("--ledger", type=Path, default=LEDGER)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    if args.command == "freeze":
        return freeze(args)
    if args.command == "check":
        return 0 if _is_permitted(args.tag, args.test) else 1
    if args.command == "open":
        return open_test(args.tag, args.test, args.ledger)
    return write_inputs(args)


if __name__ == "__main__":
    raise SystemExit(main())
