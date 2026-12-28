"""Paraphrases of training questions for the RQ3 streams: selection, writing rules, blind check.

`select` lists the questions to rewrite, `sheet` hides ids, kinds and traps for a second session,
and `build` keeps only the paraphrases that this session confirmed. Rules, fixed before writing:
docs/superpowers/specs/2026-12-28-rq3-paraphrases-design.md
"""

import argparse
import hashlib
import json
import logging
import random
import re
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from itertools import zip_longest
from pathlib import Path
from typing import Any, NamedTuple

from scripts.cache_dev_pool import _json_line, _letters, _write_new

from sayzek.cache.eligibility import assess_eligibility
from sayzek.sim.b0_b1 import RouteItem, load_route_items
from sayzek.sim.splits import connected_component_ids

logger = logging.getLogger(__name__)

LABEL_ONLY = "Yalnızca etiketi yaz; başka kelime ekleme."
REQUEST_LINE = {"numeric": 0, "extraction": 1, "classification": 0}
KINDS = ("yakin", "uzak", "tuzak")
ANSWERS = ("evet", "hayir", "belirsiz")
# The writer saw the golds of these nine while looking at the prompt layout.
SEEN = frozenset(
    [
        "rb1-ext-052-01",
        "rb1-ext-203-04",
        "rb1-ext-032-01",
        "rb1-num-026-03",
        "rb1-num-082-07",
        "rb1-num-016-04",
        "rb1-cls-029-03",
        "rb1-cls-084-01",
        "rb1-cls-121-04",
    ]
)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


class Task(NamedTuple):
    """One question to rewrite."""

    item_id: str
    kind: str


def _cacheable(prompt: str) -> bool:
    return assess_eligibility({"messages": [{"role": "user", "content": prompt}]}).eligible


def usable(items: Sequence[RouteItem], *, exclude: Collection[str] = SEEN) -> list[RouteItem]:
    """Questions with a gold that may enter the cache, in id order."""
    return [
        it
        for it in sorted(items, key=lambda it: it.item_id)
        if it.package in REQUEST_LINE
        and it.scorer_type != "rubric"
        and it.item_id not in exclude
        and _cacheable(it.prompt)
    ]


def _shares(sizes: dict[str, int], total: int) -> dict[str, int]:
    """Split `total` in proportion to `sizes` (largest remainder)."""
    exact = {name: total * size / sum(sizes.values()) for name, size in sizes.items()}
    shares = {name: int(value) for name, value in exact.items()}
    by_rest = sorted(exact, key=lambda name: (shares[name] - exact[name], name))
    for name in by_rest[: total - sum(shares.values())]:
        shares[name] += 1
    return shares


def _spread(items: Sequence[RouteItem], rng: random.Random) -> list[RouteItem]:
    """Shuffle so that every component gives one question before any gives a second one."""
    ids = connected_component_ids(items)
    groups: dict[Any, list[RouteItem]] = defaultdict(list)
    for it in items:
        groups[ids[it.item_id]].append(it)
    members = list(groups.values())
    rng.shuffle(members)
    for group in members:
        rng.shuffle(group)
    return [it for turn in zip_longest(*members) for it in turn if it is not None]


def select(items: Sequence[RouteItem], *, paraphrases: int, traps: int, seed: int) -> list[Task]:
    """Draw the questions; packages keep the shares of the pool."""
    pool = usable(items)
    sizes = dict(sorted(Counter(it.package for it in pool).items()))
    wanted, controls = _shares(sizes, paraphrases), _shares(sizes, traps)
    rng = random.Random(seed)
    tasks: list[Task] = []
    near = 0
    for package in sizes:
        order = _spread([it for it in pool if it.package == package], rng)
        chosen = order[: wanted[package] + controls[package]]
        rng.shuffle(chosen)
        for n, it in enumerate(chosen):
            kind = "tuzak" if n < controls[package] else KINDS[near % 2]
            near += kind != "tuzak"
            tasks.append(Task(it.item_id, kind))
    return tasks


def request_line(item: RouteItem) -> str:
    """The only line that a paraphrase may change."""
    return item.prompt.split("\n")[REQUEST_LINE[item.package]]


def rewrite(item: RouteItem, line: str, *, kind: str) -> str:
    """Return the prompt with its new request line, or raise ValueError with the broken rule."""
    old = request_line(item)
    if "\n" in line or line != line.strip() or not line:
        raise ValueError(f"{item.item_id}: the request must be one line")
    if _letters(line) == _letters(old):
        raise ValueError(f"{item.item_id}: same words as the original")
    if item.package == "extraction" and not line.startswith("Soru: "):
        raise ValueError(f"{item.item_id}: the line must start with 'Soru: '")
    if item.package == "classification" and LABEL_ONLY not in line:
        raise ValueError(f"{item.item_id}: the line must contain '{LABEL_ONLY}'")
    if kind != "tuzak" and set(_NUMBER.findall(line)) != set(_NUMBER.findall(old)):
        raise ValueError(f"{item.item_id}: the numbers differ from the original")
    lines = item.prompt.split("\n")
    lines[REQUEST_LINE[item.package]] = line
    prompt = "\n".join(lines)
    if not _cacheable(prompt):
        raise ValueError(f"{item.item_id}: the new prompt would bypass the cache")
    return prompt


class Draft(NamedTuple):
    """A written row next to its question."""

    item: RouteItem
    kind: str
    line: str
    prompt: str


def load_drafts(items: Sequence[RouteItem], path: Path) -> list[Draft]:
    """Read and check every written row."""
    by_id = {it.item_id: it for it in items}
    known = {it.prompt for it in items}
    drafts: list[Draft] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(raw)
        item = by_id[row["item_id"]]
        if row["kind"] not in KINDS:
            raise ValueError(f"{item.item_id}: unknown kind {row['kind']!r}")
        prompt = rewrite(item, row["line"], kind=row["kind"])
        if prompt in known:
            raise ValueError(f"{item.item_id}: the new prompt is another question")
        drafts.append(Draft(item, row["kind"], row["line"], prompt))
    if len({d.item.item_id for d in drafts}) != len(drafts):
        raise ValueError("A question was rewritten twice")
    return drafts


def write_sheet(
    items: Sequence[RouteItem], drafts: Path, sheet: Path, key: Path, *, seed: int
) -> None:
    """Write shuffled pairs without ids, kinds or golds; the key maps rows to questions."""
    rows = load_drafts(items, drafts)
    random.Random(seed).shuffle(rows)
    blocks = []
    for n, row in enumerate(rows, 1):
        old = request_line(row.item)
        shared = [line for line in row.item.prompt.split("\n") if line != old]
        blocks.append(
            "\n".join([f"## {n}", "Ortak satırlar:", *shared, f"BİRİNCİ: {old}"])
            + f"\nİKİNCİ: {row.line}\n"
        )
    _write_new(key, json.dumps([row.item.item_id for row in rows]) + "\n")
    _write_new(sheet, "\n".join(blocks))


def _read_answers(path: Path, key: Sequence[str]) -> dict[str, str]:
    """Every row must be listed, so that a row nobody looked at never counts as a caught trap."""
    listed = json.loads(path.read_text(encoding="utf-8"))
    pairs = [(int(row), answer) for answer in ANSWERS for row in listed[answer]]
    if sorted(row for row, _ in pairs) != list(range(1, len(key) + 1)):
        raise ValueError(f"The check must list each of the {len(key)} rows exactly once")
    return {key[row - 1]: answer for row, answer in pairs}


def build(
    items: Sequence[RouteItem],
    drafts: Path,
    key: Path,
    answers: Path,
    out: Path,
    limits: tuple[int, int],
) -> dict[str, Any]:
    """Keep the confirmed paraphrases if the check caught enough traps and kept enough rows."""
    rows = load_drafts(items, drafts)
    answered = _read_answers(answers, json.loads(key.read_text(encoding="utf-8")))
    if set(answered) != {row.item.item_id for row in rows}:
        raise ValueError("The key does not belong to these drafts")
    traps = [row for row in rows if row.kind == "tuzak"]
    written = [row for row in rows if row.kind != "tuzak"]
    caught = sum(answered[row.item.item_id] != "evet" for row in traps)
    kept = [row for row in written if answered[row.item.item_id] == "evet"]
    minimum_kept, minimum_caught = limits
    if caught < minimum_caught:
        raise ValueError(f"The check caught {caught} of {len(traps)} traps; it must be repeated")
    if len(kept) < minimum_kept:
        raise ValueError(f"Only {len(kept)} of {len(written)} paraphrases were confirmed")
    text = "".join(
        _json_line(
            {
                "item_id": row.item.item_id,
                "kind": row.kind,
                "prompt_sha256": hashlib.sha256(row.item.prompt.encode()).hexdigest(),
                "paraphrase": row.prompt,
            }
        )
        for row in kept
    )
    meta = {
        "written": len(written),
        "kept": len(kept),
        "traps": len(traps),
        "traps_caught": caught,
        "valid": True,
        "answers": {
            f"{row_package}/{row_kind}": dict(
                Counter(
                    answered[r.item.item_id]
                    for r in rows
                    if (r.item.package, r.kind) == (row_package, row_kind)
                )
            )
            for row_package, row_kind in sorted({(r.item.package, r.kind) for r in rows})
        },
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "checked_by": "agent (blind); no human approval",
    }
    _write_new(out, text)
    _write_new(out.with_suffix(".meta.json"), json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    return meta


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=("select", "sheet", "build"))
    parser.add_argument("--items", type=Path, required=True, help="the train items (JSONL)")
    parser.add_argument("--tasks", type=Path, help="select: where the list goes")
    parser.add_argument("--drafts", type=Path)
    parser.add_argument("--sheet", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    items = load_route_items(args.items)
    try:
        if args.command == "select":
            by_id = {it.item_id: it for it in items}
            tasks = select(items, paraphrases=150, traps=50, seed=42)
            rows = [{**t._asdict(), "line": request_line(by_id[t.item_id])} for t in tasks]
            _write_new(args.tasks, "".join(_json_line(row) for row in rows))
        elif args.command == "sheet":
            write_sheet(items, args.drafts, args.sheet, args.key, seed=42)
        else:
            meta = build(items, args.drafts, args.key, args.answers, args.out, (120, 45))
            logger.info("%d of %d paraphrases kept", meta["kept"], meta["written"])
    except (OSError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
