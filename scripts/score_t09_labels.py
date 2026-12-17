"""Compute T09 step agreement and tool-call validity from one blind annotation."""

import argparse
import asyncio
import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from scripts.export_t09_labeling_sheet import COLUMNS, read_runs

STEPS = ("planning", "tool_call", "observation", "query")
LABELS = Path("data/t09/labels")


def score(paths: list[Path], sheet: Path, output: Path) -> None:
    """Reject partial or duplicate annotations. Never overwrite an existing result."""
    if output.exists():
        raise FileExistsError(output)
    rows = read_runs(paths, scoring=True)
    labels = {}
    with sheet.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if tuple(reader.fieldnames or []) != COLUMNS:
            raise ValueError("Unexpected labeling columns")
        for record in reader:
            uid, step = record["satir_id"], record["adim_etiketi"]
            if uid in labels or step not in STEPS:
                raise ValueError("Missing, duplicate or invalid annotation")
            labels[uid] = step
    if set(rows) != set(labels) or not rows:
        raise ValueError("Trace and annotation IDs differ")
    matrix = {s: dict.fromkeys(STEPS, 0) for s in STEPS}
    tiers: dict[str, dict[str, Any]] = {
        tier: {"valid": 0, "total": 0} for tier in ("small", "medium")
    }
    for uid, row in rows.items():
        matrix[labels[uid]][row["step"]] += 1
        if row["tools_present"]:
            tier = tiers[row["tier"]]
            tier["total"] += 1
            tier["valid"] += int(row["schema_valid"])
    for tier in tiers.values():
        tier["rate"] = tier["valid"] / tier["total"] if tier["total"] else None
    result = {
        "calls": len(rows),
        "accuracy": sum(matrix[s][s] for s in STEPS) / len(rows),
        "confusion": matrix,
        "tiers": tiers,
        "labels_sha256": hashlib.sha256(sheet.read_bytes()).hexdigest(),
    }
    with output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs=2, type=Path)
    args = parser.parse_args()
    # A stable destination independent of the order of CLI arguments.
    target = min(args.runs) / "t09_agreement_v1.json"
    asyncio.run(asyncio.to_thread(score, args.runs, LABELS / "pilot_v1.csv", target))
