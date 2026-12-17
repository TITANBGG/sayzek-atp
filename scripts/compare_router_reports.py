"""Check every historical field after removing exactly the supplemental B3c row."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

POLICY = "B3c_two_stage"


def _compare(before: Any, after: Any, path: str) -> int:
    if type(before) is not type(after):
        raise ValueError(f"Type mismatch at {path}")
    if isinstance(before, dict):
        if before.keys() != after.keys():
            raise ValueError(f"Key mismatch at {path}: {before.keys() ^ after.keys()}")
        return sum(_compare(value, after[k], f"{path}.{k}") for k, value in before.items())
    if isinstance(before, list):
        if len(before) != len(after):
            raise ValueError(f"Length mismatch at {path}")
        return sum(_compare(value, after[i], f"{path}[{i}]") for i, value in enumerate(before))
    if before != after:
        raise ValueError(f"Changed field at {path}: {before} -> {after}")
    return int(type(before) in (int, float))


def compare_reports(old: Path, new: Path) -> int:
    """Reject missing, duplicated or changed rows, including changes to global statistics."""
    files = {p.relative_to(old) for p in old.rglob("*.json")}
    required = {Path("router/router_val_metrics.json"), Path("cost/cost_report.json")}
    if not required <= files or files != {p.relative_to(new) for p in new.rglob("*.json")}:
        raise ValueError("Unexpected JSON report inventory")
    total = 0
    for relative in sorted(files):
        before = json.loads((old / relative).read_text(encoding="utf-8"))
        after = json.loads((new / relative).read_text(encoding="utf-8"))
        if relative.name == "router_val_metrics.json":
            for scenario in after["scenarios"]:
                rows = scenario["results"]
                extra = [row for row in rows if row["name"] == POLICY]
                if len(extra) != 1 or extra[0]["n_items"] != scenario["n_evaluated"]:
                    raise ValueError(f"Expected one complete {POLICY} row")
                rows.remove(extra[0])
        if relative.name == "cost_report.json":
            for table in ("mix_summaries", "price_ratio_curves"):
                if not after[table].pop(POLICY, None):
                    raise ValueError(f"Missing {POLICY} in {table}")
        total += _compare(before, after, str(relative))
    return total


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    args = parser.parse_args(argv)
    count = compare_reports(args.old, args.new)
    logging.basicConfig(level=logging.INFO)
    logging.info("%d historical numeric fields match exactly", count)


if __name__ == "__main__":
    main()
