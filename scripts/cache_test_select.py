"""Choose the pairs of the RQ2 test by the rule fixed before any pair was seen (task 2.1).

All pinned human traps enter; drafted traps fill the test up to 390 while the human share stays at
30 % or more; every checked paraphrase and ASCII pair enters. The output is a candidate: freezing
it needs the owner's approval. Only counts are logged, never the messages. Rules:
docs/superpowers/specs/2026-12-30-cachebench-test-pool-design.md, section 5
"""

import argparse
import hashlib
import json
import logging
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.cache_pair_report import size_table  # noqa: E402

from sayzek.sim.cache_splits import CachePair, load_cache_pairs  # noqa: E402

logger = logging.getLogger(__name__)

PLANNED_TRAPS = 390
TRUE_RATE = 0.005


def drafted_trap_count(human: int) -> int:
    """Return how many drafted traps may join `human` independent ones."""
    return min(max(0, PLANNED_TRAPS - human), 7 * human // 3)


def pick_traps(traps: Sequence[CachePair], count: int) -> list[CachePair]:
    """Go round the categories, taking the lowest topic number that is left in each."""
    queues: dict[str, list[CachePair]] = defaultdict(list)
    for pair in sorted(traps, key=lambda p: p.pair_id):
        queues[pair.category].append(pair)
    longest = max(map(len, queues.values()), default=0)
    order = [queues[c][i] for i in range(longest) for c in sorted(queues) if i < len(queues[c])]
    return order[:count]


def select_test(checked: Sequence[CachePair], human: Sequence[CachePair]) -> list[CachePair]:
    """Return the test candidate ordered by pair id."""
    if any(p.independent for p in checked):
        raise ValueError("The drafted pairs hold an independent pair")
    if not all(p.independent and p.label == "hard_negative" for p in human):
        raise ValueError("The human file must hold independent traps only")
    traps = [p for p in checked if p.label == "hard_negative"]
    positives = [p for p in checked if p.label == "positive"]
    chosen = [*human, *pick_traps(traps, drafted_trap_count(len(human))), *positives]
    if len({p.pair_id for p in chosen}) < len(chosen):
        raise ValueError("Two pairs share an id")
    return sorted(chosen, key=lambda p: p.pair_id)


def summary(test: Sequence[CachePair]) -> dict[str, Any]:
    """Describe the candidate without any message text."""
    traps = [p for p in test if p.label == "hard_negative"]
    human = sum(p.independent for p in traps)
    return {
        "traps": len(traps),
        "human_traps": human,
        "human_share": round(human / len(traps), 4) if traps else None,
        "short_of_plan": PLANNED_TRAPS - len(traps),
        "categories": dict(sorted(Counter(p.category for p in test).items())),
        "power": size_table([len(traps)], [TRUE_RATE]) if traps else [],
        "status": "candidate; not frozen",
    }


def _write_new(path: Path, text: str) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--checked", type=Path, required=True, help="After the two-person check")
    parser.add_argument("--human", type=Path, required=True, help="Pinned independent negatives")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        test = select_test(load_cache_pairs(args.checked), load_cache_pairs(args.human))
        text = "".join(p.model_dump_json(exclude_none=True) + "\n" for p in test)
        report = summary(test) | {"sha256": hashlib.sha256(text.encode()).hexdigest()}
        _write_new(args.out, text)
        _write_new(args.out.with_suffix(".meta.json"), json.dumps(report, indent=2) + "\n")
    except ValidationError as exc:
        # The default message quotes the input, and human traps must stay unseen (Hard Gate 6).
        logger.error("Invalid pair: %s", [error["type"] for error in exc.errors()])
        return 1
    except (OSError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    logger.info("%s", json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
