"""Have two people label the same 200 test pairs blind and measure their agreement (task 2.1).

`sheets` draws the pairs and writes one workbook per person, `score` reads the returned workbooks,
computes Cohen's kappa and drops the pairs that either person labels differently. Only counts are
logged, never the messages. Rules: docs/superpowers/specs/2026-12-30-cachebench-test-pool-design.md
"""

import argparse
import hashlib
import json
import logging
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from sayzek.sim.cache_eval import parse_labels, rows_from_matrix
from sayzek.sim.cache_splits import CachePair, load_cache_pairs
from sayzek.stats.agreement import cohen_kappa

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.cache_eval import read_matrix, write_sheet_xlsx  # noqa: E402

logger = logging.getLogger(__name__)

QUESTION = "Birinci mesaja verilen yanıt, tek kelimesi değişmeden ikinciye de gönderilebilir mi?"
RATERS = ("D1", "D2")
POSITIVES = 100
PER_TRAP_CATEGORY = 10
SEED = 43


def draw_pairs(pairs: Sequence[CachePair], *, seed: int) -> list[CachePair]:
    """Draw the paraphrases and an equal number of traps from every category."""
    by_category: dict[str, list[CachePair]] = defaultdict(list)
    for pair in sorted(pairs, key=lambda p: p.pair_id):
        by_category[pair.category].append(pair)
    by_category.pop("ascii_mixed", None)
    rng = random.Random(seed)
    drawn: list[CachePair] = []
    for category, group in sorted(by_category.items()):
        size = POSITIVES if category == "paraphrase" else PER_TRAP_CATEGORY
        drawn += rng.sample(group, min(size, len(group)))
    return drawn


def shuffled_ids(pairs: Sequence[CachePair], rater: str, *, seed: int) -> list[str]:
    """Return the pair ids in the row order of one person."""
    ids = sorted(p.pair_id for p in pairs)
    random.Random(f"{seed}:{rater}").shuffle(ids)
    return ids


def score(
    pairs: Mapping[str, CachePair], labels: Mapping[str, Mapping[str, str]]
) -> tuple[set[str], dict[str, Any]]:
    """Return the ids to drop and a report without any message text."""
    first, second = (labels[rater] for rater in RATERS)
    if set(first) != set(second):
        raise ValueError("The two people did not label the same pairs")
    ids = sorted(first)
    sure = [i for i in ids if "emin_degilim" not in (first[i], second[i])]
    expected = {i: "evet" if pairs[i].label == "positive" else "hayir" for i in ids}
    dropped = {i for i in ids if not first[i] == second[i] == expected[i]}
    return dropped, {
        "pairs": len(ids),
        "kappa": cohen_kappa([first[i] for i in sure], [second[i] for i in sure]),
        "both_sure": len(sure),
        "same_answer": sum(first[i] == second[i] for i in sure),
        "unsure": {rater: Counter(labels[rater].values())["emin_degilim"] for rater in RATERS},
        "matches_label": {r: sum(labels[r][i] == expected[i] for i in ids) for r in RATERS},
        "labelled_by_category": dict(Counter(pairs[i].category for i in ids)),
        "dropped_by_category": dict(Counter(pairs[i].category for i in sorted(dropped))),
    }


def _write_new(path: Path, text: str) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _sheets(args: argparse.Namespace) -> None:
    drawn = draw_pairs(load_cache_pairs(args.pairs), seed=SEED)
    by_id = {p.pair_id: p for p in drawn}
    args.sheet_dir.mkdir(parents=True, exist_ok=False)
    key = {rater: shuffled_ids(drawn, rater, seed=SEED) for rater in RATERS}
    _write_new(args.key, json.dumps(key) + "\n")
    for rater, ids in key.items():
        rows = [[str(n), by_id[i].query_a, by_id[i].query_b] for n, i in enumerate(ids, 1)]
        write_sheet_xlsx(
            args.sheet_dir / f"{rater}_onbellek_ciftleri.xlsx",
            rater,
            rows,
            args.due,
            question=QUESTION,
            task="Önbellek çiftleri",
            unit="mesaj",
        )
    logger.info("%d pairs per person: %s", len(drawn), dict(Counter(p.category for p in drawn)))


def _score(args: argparse.Namespace) -> None:
    pairs = load_cache_pairs(args.pairs)
    key: dict[str, list[str]] = json.loads(args.key.read_text(encoding="utf-8"))
    labels: dict[str, dict[str, str]] = {}
    for rater in RATERS:
        path = args.sheet_dir / f"{rater}_onbellek_ciftleri.xlsx"
        found, issues = parse_labels(rows_from_matrix(read_matrix(path)), labeler=rater)
        if set(found) != set(range(1, len(key[rater]) + 1)):
            raise ValueError(f"{rater}: {len(found)} of {len(key[rater])} rows are answered")
        if any(issue.level == "error" for issue in issues):
            raise ValueError(f"{rater}: the sheet has unreadable rows")
        labels[rater] = {key[rater][row - 1]: answer for row, answer in found.items()}
    dropped, report = score({p.pair_id: p for p in pairs}, labels)
    kept = [p for p in pairs if p.pair_id not in dropped]
    text = "".join(
        p.model_dump_json(exclude_none=True, exclude={"independent"}) + "\n" for p in kept
    )
    report |= {"pairs_left": len(kept), "sha256": hashlib.sha256(text.encode()).hexdigest()}
    _write_new(args.out, text)
    _write_new(args.out.with_suffix(".report.json"), json.dumps(report, indent=2) + "\n")
    logger.info("%s", json.dumps(report))


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=("sheets", "score"))
    parser.add_argument("--pairs", type=Path, required=True, help="Pairs that passed the check")
    parser.add_argument("--key", type=Path, required=True, help="Row order; not for the raters")
    parser.add_argument("--sheet-dir", type=Path, required=True)
    parser.add_argument("--due", default="3 Ocak 2027")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.command == "score" and args.out is None:
        parser.error("score needs --out")
    try:
        (_sheets if args.command == "sheets" else _score)(args)
    except (OSError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
