"""Build the two Google Forms for human raters: blind pair labels and independent traps.

The labelling form has one link; it sends every rater to one of three groups of pairs.
The output is one Apps Script file that the project owner runs in Google, and the key of the
labelling forms, which nobody else may see. Only the development pool is read.
Rules: docs/superpowers/specs/2026-12-25-rater-forms-design.md
"""

from __future__ import annotations

import argparse
import json
import logging
import random
from collections.abc import Sequence
from pathlib import Path

logger = logging.getLogger(__name__)

TEMPLATE = Path(__file__).with_name("rater_forms.gs")
# Groups of pairs in the labelling form; the key and the analysis call a group "form".
N_FORMS = 3
# Pairs of every category in one group; the ten trap categories get two each.
POSITIVES = {"paraphrase": 18, "ascii_mixed": 2}
TRAPS_PER_CATEGORY = 2
TRIES = 200

# Questions with an obvious answer and the position in the form, the same in all forms.
CONTROLS = (
    (8, "Bugün hava nasıl olacak?", "Mercimek çorbası nasıl yapılır?", "no"),
    (18, "Fransa'nın başkenti neresidir?", "Fransa'nın başkenti hangi şehirdir?", "yes"),
    (29, "Bana bir matematik sorusu sor.", "En yakın eczanenin adresini ver.", "no"),
    (39, "Bir yılda kaç ay vardır?", "1 yılda kaç ay var?", "yes"),
)


def _fill(pool: Sequence[dict[str, str]], rng: random.Random) -> list[list[dict[str, str]]] | None:
    """One random attempt; None if a form runs out of unused question families."""
    traps = sorted({pair["category"] for pair in pool} - set(POSITIVES))
    # The small categories first: they have the fewest families to choose from.
    plan = {**dict.fromkeys(traps, TRAPS_PER_CATEGORY), "ascii_mixed": 2, "paraphrase": 18}
    forms: list[list[dict[str, str]]] = [[] for _ in range(N_FORMS)]
    for category, count in plan.items():
        waiting = [pair for pair in pool if pair["category"] == category]
        rng.shuffle(waiting)
        for form in forms:
            families = {pair["template_id"] for pair in form}
            for _ in range(count):
                pair = next((p for p in waiting if p["template_id"] not in families), None)
                if pair is None:
                    return None
                waiting.remove(pair)
                families.add(pair["template_id"])
                form.append(pair)
    for form in forms:
        rng.shuffle(form)
    return forms


def select_pairs(pool: Sequence[dict[str, str]], seed: int) -> list[list[dict[str, str]]]:
    """120 pairs in three groups: half the same request, half traps, every family once per group."""
    rng = random.Random(seed)
    for _ in range(TRIES):
        forms = _fill(pool, rng)
        if forms is not None and all(len(form) == 40 for form in forms):
            return forms
    msg = "The pool cannot fill the planned forms"
    raise ValueError(msg)


def build_forms(
    forms: Sequence[Sequence[dict[str, str]]],
) -> tuple[list[list[dict[str, str]]], list[dict[str, object]]]:
    """The questions as shown, and the key with the pair and expected answer behind each."""
    shown, key = [], []
    for number, pairs in enumerate(forms, start=1):
        rows = [
            (pair["query_a"], pair["query_b"], pair["pair_id"], pair["label"] == "positive", False)
            for pair in pairs
        ]
        for position, first, second, answer in CONTROLS:
            rows.insert(position - 1, (first, second, "", answer == "yes", True))
        shown.append([{"a": row[0], "b": row[1]} for row in rows])
        key += [
            {"form": number, "question": i, "pair_id": pair_id, "same": same, "control": control}
            for i, (_, _, pair_id, same, control) in enumerate(rows, start=1)
        ]
    return shown, key


def main(argv: Sequence[str] | None = None) -> int:
    """Write the Apps Script file and its key into a new folder."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--pool", type=Path, default=Path("data/cachebench/dev_pool_1.jsonl"))
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    text = args.pool.read_text(encoding="utf-8")
    pool = [json.loads(line) for line in text.split("\n") if line.strip()]
    shown, key = build_forms(select_pairs(pool, args.seed))
    questions = json.dumps(shown, ensure_ascii=False, indent=1)
    script = TEMPLATE.read_text(encoding="utf-8").replace("__QUESTIONS__", questions)
    args.out_dir.mkdir(parents=True)
    (args.out_dir / "formlar.gs.txt").write_bytes(script.encode("utf-8"))
    lines = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in key)
    (args.out_dir / "blind_key.jsonl").write_bytes(lines.encode("utf-8"))
    logger.info("Wrote %d groups with %d questions", len(shown), len(key))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
