"""List classification items whose gold label may be wrong (offline, train+val only).

An item is a candidate when one *non-gold* option collects at least `--min-votes` of the
item's oracle responses (3 tiers x 3 repeats). Each response is mapped to an option with the
same rule the v1.4 label scorer uses, so `2) Kısmen Uygun` and `2` both count as option 2.
Responses are read from the train/validation release package and checked against the content
hashes recorded by the labeling run. The script only reads data; it writes a new directory.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from sayzek.scoring import numbered_options_from_prompt
from sayzek.scoring.metrics import exact_label_score
from sayzek.sim.b0_b1 import RouteItem, load_route_items

logger = logging.getLogger(__name__)

TIERS: tuple[str, ...] = ("small", "medium", "large")
DEFAULT_MIN_VOTES = 5
SPLIT_FILES: tuple[str, ...] = ("train.jsonl", "validation.jsonl")


class GoldCandidate(BaseModel):
    """One classification item where a shared wrong option suggests a gold-label error."""

    item_id: str
    split: str
    difficulty: str | None
    gold: str
    options: list[str]
    oracle_label: str | None
    non_monotonic: bool | None
    votes_by_tier: dict[str, list[str | None]]
    top_wrong: str
    top_wrong_votes: int
    gold_votes: int
    unmatched: int
    truncated: int


def answer_option(answer: str, options: Sequence[str]) -> str | None:
    """Return the option `answer` selects under the v1.4 label rule, or `None`."""
    for option in options:
        if exact_label_score(answer, option, options=options) >= 100.0:
            return option
    return None


def _is_gold(option: str, gold: str) -> bool:
    return exact_label_score(option, gold) >= 100.0


def find_candidates(
    items: Mapping[str, RouteItem],
    labels: Sequence[Mapping[str, Any]],
    outputs: Sequence[Mapping[str, Any]],
    *,
    min_votes: int = DEFAULT_MIN_VOTES,
) -> list[GoldCandidate]:
    """Return candidates in label order; raise if outputs differ from the labeling run."""
    by_key: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for row in outputs:
        by_key.setdefault((str(row["item_id"]), str(row["tier"])), []).append(row)

    found: list[GoldCandidate] = []
    for label in labels:
        if label.get("package") != "classification":
            continue
        item_id = str(label["item_id"])
        item = items[item_id]
        options = numbered_options_from_prompt(item.prompt)
        votes_by_tier: dict[str, list[str | None]] = {}
        wrong: Counter[str] = Counter()
        gold_votes = unmatched = truncated = 0
        split = ""
        for tier in TIERS:
            rows = sorted(by_key.get((item_id, tier), []), key=lambda r: int(r["repeat_idx"]))
            expected = sorted(label["content_hashes_by_tier"][tier])
            if sorted(str(r["content_hash"]) for r in rows) != expected:
                msg = f"content hash mismatch for {item_id}/{tier}: outputs are not the labeled run"
                raise ValueError(msg)
            votes: list[str | None] = []
            for row in rows:
                split = str(row["split"])
                truncated += row.get("finish_reason") == "length"
                choice = answer_option(str(row.get("response_text") or ""), options)
                votes.append(choice)
                if choice is None:
                    unmatched += 1
                elif _is_gold(choice, item.gold_answer):
                    gold_votes += 1
                else:
                    wrong[choice] += 1
            votes_by_tier[tier] = votes
        if not wrong:
            continue
        top_wrong, top_votes = wrong.most_common(1)[0]
        if top_votes < min_votes:
            continue
        found.append(
            GoldCandidate(
                item_id=item_id,
                split=split,
                difficulty=item.difficulty,
                gold=item.gold_answer,
                options=options,
                oracle_label=label.get("oracle_label"),
                non_monotonic=label.get("non_monotonic"),
                votes_by_tier=votes_by_tier,
                top_wrong=top_wrong,
                top_wrong_votes=top_votes,
                gold_votes=gold_votes,
                unmatched=unmatched,
                truncated=truncated,
            )
        )
    return found


def _vote_cell(votes: Sequence[str | None]) -> str:
    return " / ".join("—" if v is None else v for v in votes)


def render_markdown(candidates: Sequence[GoldCandidate], *, prompts: Mapping[str, str]) -> str:
    """Render a Turkish review list: a summary table, then one section per candidate."""
    lines = [
        "| # | Öğe | Bölüm | Zorluk | Altın | Ortak yanlış | Altına oy | Oracle etiketi |",
        "| ---: | :--- | :--- | :--- | :--- | :--- | ---: | :--- |",
    ]
    for idx, cand in enumerate(candidates, start=1):
        lines.append(
            f"| {idx} | `{cand.item_id}` | {cand.split} | {cand.difficulty or '-'} | "
            f"{cand.gold} | {cand.top_wrong} ({cand.top_wrong_votes}/9) | {cand.gold_votes}/9 | "
            f"{cand.oracle_label or '-'} |"
        )
    lines.append("")
    for idx, cand in enumerate(candidates, start=1):
        prompt = prompts[cand.item_id].strip()
        lines += [
            f"### {idx}. `{cand.item_id}`",
            "",
            "```text",
            prompt,
            "```",
            "",
            f"- **Altın:** {cand.gold}",
            f"- **Ortak yanlış:** {cand.top_wrong} ({cand.top_wrong_votes}/9)",
            f"- **Yanıtlar (small | medium | large):** "
            f"{_vote_cell(cand.votes_by_tier['small'])} | "
            f"{_vote_cell(cand.votes_by_tier['medium'])} | "
            f"{_vote_cell(cand.votes_by_tier['large'])}",
            "- **Karar:**",
            "  - [ ] Altın doğru, değişmesin",
            f"  - [ ] Altın yanlış, doğrusu: {cand.top_wrong} / başka: ______",
            "  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli",
            "",
        ]
    return "\n".join(lines)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Train+val data JSONL.")
    parser.add_argument("--labels", type=Path, required=True, help="oracle_labels.jsonl path.")
    parser.add_argument(
        "--outputs-dir", type=Path, required=True, help="Release outputs/ dir (train+val)."
    )
    parser.add_argument("--out-dir", type=Path, required=True, help="New output directory.")
    parser.add_argument("--min-votes", type=int, default=DEFAULT_MIN_VOTES)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint: write `candidates.jsonl` and `candidates.md` into a new directory."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    if args.out_dir.exists():
        logger.error("Output directory already exists: %s", args.out_dir)
        return 1
    items = {item.item_id: item for item in load_route_items(args.data)}
    outputs = [row for name in SPLIT_FILES for row in _read_jsonl(args.outputs_dir / name)]
    try:
        candidates = find_candidates(
            items, _read_jsonl(args.labels), outputs, min_votes=args.min_votes
        )
    except (KeyError, ValueError) as exc:
        logger.error("Candidate search failed: %s", exc)
        return 1
    args.out_dir.mkdir(parents=True)
    (args.out_dir / "candidates.jsonl").write_text(
        "".join(c.model_dump_json() + "\n" for c in candidates), encoding="utf-8", newline="\n"
    )
    prompts = {c.item_id: items[c.item_id].prompt for c in candidates}
    (args.out_dir / "candidates.md").write_text(
        render_markdown(candidates, prompts=prompts) + "\n", encoding="utf-8", newline="\n"
    )
    logger.info("Wrote %d candidate(s) to %s", len(candidates), args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
