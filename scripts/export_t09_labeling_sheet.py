"""Export shuffled blind rows from complete, redacted T09 runs."""

import argparse
import asyncio
import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from scripts.t09_pilot import SHA256, load_tasks

type Row = dict[str, Any]
COLUMNS = ("satir_id", "mesaj_rolleri", "araclar", "kisa_icerik", "adim_etiketi")


def read_runs(paths: list[Path], *, scoring: bool = False) -> dict[str, Row]:
    """Bind each opaque ID to its run and conversation without exposing predictions."""
    tasks = {task["item_id"]: task for task in load_tasks()}
    rows: dict[str, Row] = {}
    configs = set()
    for path in paths:
        summary = json.loads((path / "summary.json").read_text(encoding="utf-8"))
        config = summary["planner"], summary["executor"]
        if (
            summary["sha256"] != SHA256
            or not summary["complete"]
            or config in configs
            or (scoring and summary["mode"] != "pilot")
        ):
            raise ValueError("Expected distinct complete T09 v1 runs")
        configs.add(config)
        expected = set(tasks) if summary["mode"] == "pilot" else set(list(tasks)[:2])
        episodes = summary["episodes"]
        if len(episodes) != len(expected) or {ep["item_id"] for ep in episodes} != expected:
            raise ValueError("Unexpected T09 membership")
        for ep in episodes:
            limit = 2 * len(tasks[ep["item_id"]]["agent_spec"]["expected_tool_trace"])
            if not 1 <= ep["calls"] <= limit:
                raise ValueError("Invalid episode length")
        remaining = {(ep["item_id"], n) for ep in episodes for n in range(1, ep["calls"] + 1)}
        for line in (path / "trace.jsonl").read_bytes().splitlines():
            row = json.loads(line)
            key = (row["item_id"], row["index"])
            planner = row["index"] == 1
            if (
                key not in remaining
                or row["tier"] != (config[0] if planner else config[1])
                or row["role"] != ("planner" if planner else "executor")
                or row["tools_present"] is not bool(row["tools"])
                or type(row["schema_valid"]) is not bool
                or len(row["message_roles"]) != len(row["message_hashes"])
            ):
                raise ValueError("Invalid call sequence or tier")
            remaining.remove(key)
            identity = json.dumps([config, key, row["message_hashes"]]).encode()
            uid = "r-" + hashlib.sha256(identity).hexdigest()[:20]
            if uid in rows:
                raise ValueError("Duplicate call")
            rows[uid] = row
        if remaining:
            raise ValueError("Missing calls")
    if scoring and configs != {("medium", "medium"), ("medium", "small")}:
        raise ValueError("Both pilot configurations are required")
    return rows


def export(paths: list[Path], output: Path) -> None:
    """Recover excerpts only from frozen user prompts, never from model messages."""
    rows = read_runs(paths)
    prompts = {t["item_id"]: t["prompt"] for t in load_tasks()}
    with output.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        for uid, row in sorted(rows.items()):
            excerpt = " ".join(prompts[row["item_id"]].split())[:180]
            writer.writerow(
                [
                    uid,
                    " > ".join(row["message_roles"]),
                    ", ".join(row["tools"]),
                    "İstek · " + excerpt,
                    "",
                ]
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(asyncio.to_thread(export, args.runs, args.output))
