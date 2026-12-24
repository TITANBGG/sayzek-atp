"""Draw wrong answers for hand coding and count the codes (Faz 3.2, docs/hata-taksonomisi.md).

`sample` reads the first stored answer of every scored train question and tier; no model is
called and neither val nor test is used. `tally` turns a filled sheet into shares.
"""

import argparse
import csv
import json
import logging
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.faz1_val_analysis import build_store_context, load_trainval_items
from scripts.t02_analysis import record_score

from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.scoring.oracle import threshold_for_scorer
from sayzek.sim.splits import connected_component_ids

logger = logging.getLogger(__name__)
# Code -> whether the measurement, not the model, is at fault. Order as in the code book.
CODES = {
    "kesik": False,
    "altin": True,
    "belirsiz": True,
    "puanlayici": True,
    "bicim": False,
    "sayi": False,
    "sinif": False,
    "bilgi": False,
    "arac": False,
    "arguman": False,
    "diger": False,
}
SHEET_COLUMNS = ("no", "paket", "soru", "dogru_yanit", "yanit", "arac_cagrilari", "kod", "not")
KEY_COLUMNS = ("no", "item_id", "tier", "package")


@dataclass(frozen=True)
class WrongAnswer:
    """A first answer that the official scorer did not accept."""

    item_id: str
    tier: str
    package: str
    component: str
    prompt: str
    gold: str
    answer: str
    tool_calls: str
    cut: bool


def draw(pool: Sequence[WrongAnswer], count: int, *, seed: int) -> list[WrongAnswer]:
    """Draw evenly over the packages, at most one answer per family of questions."""
    rng = random.Random(seed)
    queues: dict[str, list[WrongAnswer]] = {}
    for package in sorted({w.package for w in pool}):
        rows = sorted((w for w in pool if w.package == package), key=lambda w: (w.item_id, w.tier))
        rng.shuffle(rows)
        queues[package] = list({w.component: w for w in reversed(rows)}.values())
    chosen: list[WrongAnswer] = []
    used: set[str] = set()
    while len(chosen) < count:
        before = len(chosen)
        for queue in queues.values():
            while queue and queue[-1].component in used:
                queue.pop()
            if queue and len(chosen) < count:
                chosen.append(queue.pop())
                used.add(chosen[-1].component)
        if len(chosen) == before:
            msg = f"Only {len(chosen)} independent wrong answers, {count} asked"
            raise ValueError(msg)
    rng.shuffle(chosen)  # the packages must not come in a fixed order
    return chosen


def _cell(text: str) -> str:
    """Keep a spreadsheet from running an answer as a formula."""
    return f"'{text}" if text.startswith(("=", "+", "-", "@")) else text


def write_sheet(chosen: Sequence[WrongAnswer], out_dir: Path) -> None:
    """Write the blind sheet and, apart from it, the key with question ids and models."""
    out_dir.mkdir(parents=True, exist_ok=False)
    sheet = [
        (
            number,
            wrong.package,
            _cell(wrong.prompt),
            _cell(wrong.gold),
            _cell(wrong.answer),
            _cell(wrong.tool_calls),
            "kesik" if wrong.cut else "",
            "",
        )
        for number, wrong in enumerate(chosen, start=1)
    ]
    key = [(n, w.item_id, w.tier, w.package) for n, w in enumerate(chosen, start=1)]
    tables: list[tuple[str, tuple[str, ...], Sequence[Sequence[Any]]]] = [
        ("sheet.csv", SHEET_COLUMNS, sheet),
        ("sheet_key.csv", KEY_COLUMNS, key),
    ]
    for name, header, rows in tables:
        with (out_dir / name).open("x", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(header)
            writer.writerows(rows)


def read_codes(sheet: Path) -> dict[int, str]:
    """Read the filled code column; every row needs one known code."""
    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        codes = {int(r["no"]): (r["kod"] or "").strip().lower() for r in csv.DictReader(handle)}
    bad = {number: code for number, code in codes.items() if code not in CODES}
    if bad:
        msg = f"Rows with a missing or unknown code: {bad}"
        raise ValueError(msg)
    return codes


def tally(
    codes: Mapping[int, str], packages: Mapping[int, str], wrong_counts: Mapping[str, int]
) -> dict[str, Any]:
    """Count codes per package and weight each package by its number of wrong answers."""
    if set(codes) != set(packages):
        msg = "The sheet must hold every row of the key and nothing else"
        raise ValueError(msg)
    counts: dict[str, Counter[str]] = {}
    for number, package in packages.items():
        counts.setdefault(package, Counter())[codes[number]] += 1
    total = sum(wrong_counts[package] for package in counts)
    shares: dict[str, float] = {}
    for package, found in counts.items():
        for code, n in found.items():
            part = wrong_counts[package] / total * n / found.total()
            shares[code] = shares.get(code, 0.0) + part
    return {
        "counts": {package: dict(found) for package, found in sorted(counts.items())},
        "weighted_share": {code: shares[code] for code in CODES if code in shares},
        "measurement_share": sum(v for code, v in shares.items() if CODES[code]),
    }


def collect_wrong(args: argparse.Namespace) -> list[WrongAnswer]:
    """Find every wrong first answer of the train split in the immutable store."""
    train, _val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    items = [item for item in train if item.scorer_type != "rubric"]  # those need a judge
    components = connected_component_ids(items)
    ctx = build_store_context(args.config, args.models, args.store)
    wrong: list[WrongAnswer] = []
    for item in items:
        for tier in args.tiers:
            record = ctx.record(item, tier, 0)
            if record_score(item, record) >= threshold_for_scorer(item.scorer_type):
                continue
            tool_calls = record.tool_calls_json or ""
            empty = not record.response_text.strip() and not tool_calls
            wrong.append(
                WrongAnswer(
                    item_id=item.item_id,
                    tier=tier,
                    package=item.package,
                    component=str(components[item.item_id]),
                    prompt=item.prompt,
                    gold=item.gold_answer,
                    answer=record.response_text,
                    tool_calls=tool_calls,
                    cut=empty or record.finish_reason == "length",
                )
            )
    return wrong


def run_sample(args: argparse.Namespace) -> None:
    """Write the sheet, its key and the number of wrong answers per package."""
    wrong = collect_wrong(args)
    write_sheet(draw(wrong, args.count, seed=args.seed), args.out_dir)
    facts = {
        "seed": args.seed,
        "tiers": args.tiers,
        "wrong_by_package": dict(sorted(Counter(w.package for w in wrong).items())),
        "wrong_by_tier": dict(sorted(Counter(w.tier for w in wrong).items())),
    }
    text = json.dumps(facts, ensure_ascii=False, indent=2)
    (args.out_dir / "sample.json").write_text(text + "\n", encoding="utf-8")
    logger.info("%d of %d wrong answers written to %s", args.count, len(wrong), args.out_dir)


def run_tally(args: argparse.Namespace) -> None:
    """Write `tally.json` next to the filled sheet."""
    with (args.sheet_dir / "sheet_key.csv").open(encoding="utf-8-sig", newline="") as handle:
        packages = {int(row["no"]): row["package"] for row in csv.DictReader(handle)}
    facts = json.loads((args.sheet_dir / "sample.json").read_text(encoding="utf-8"))
    codes = read_codes(args.sheet or args.sheet_dir / "sheet.csv")
    text = json.dumps(
        tally(codes, packages, facts["wrong_by_package"]), ensure_ascii=False, indent=2
    )
    with (args.sheet_dir / "tally.json").open("x", encoding="utf-8") as handle:
        handle.write(text + "\n")
    logger.info("%s", text)


def main(argv: Sequence[str] | None = None) -> int:
    """Run `sample` or `tally`."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Error taxonomy of wrong answers.")
    sub = parser.add_subparsers(dest="command", required=True)
    sample = sub.add_parser("sample", help="draw wrong train answers into a blind sheet")
    data = Path("data/routebench")
    sample.add_argument(
        "--data", type=Path, default=data / "train_val_1750_v1_draft4_numfix2.jsonl"
    )
    sample.add_argument(
        "--release-items-dir", type=Path, default=Path("runs/numfix2-inputs-20261223/items")
    )
    sample.add_argument(
        "--split-manifest", type=Path, default=data / "split_manifest_v1_draft4_numfix2.json"
    )
    sample.add_argument(
        "--config",
        type=Path,
        default=Path("configs/experiments/routebench-v1-draft4-trainval-think.yaml"),
    )
    sample.add_argument("--models", type=Path, default=Path("configs/models.yaml"))
    sample.add_argument("--store", type=Path, default=Path("runs/store-v1"))
    sample.add_argument("--tiers", nargs="+", default=list(DEFAULT_TIER_ORDER))
    sample.add_argument("--count", type=int, default=50)
    sample.add_argument("--seed", type=int, default=42)
    sample.add_argument("--out-dir", type=Path, required=True)
    sample.set_defaults(func=run_sample)
    count = sub.add_parser("tally", help="count the codes of a filled sheet")
    count.add_argument("--sheet-dir", type=Path, required=True)
    count.add_argument("--sheet", type=Path, help="filled copy; default is sheet.csv itself")
    count.set_defaults(func=run_tally)
    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
