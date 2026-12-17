"""Blind task export, exact joins and one-time T09 reporting."""

import csv
import json
from pathlib import Path
from typing import Any

import pytest
from scripts.export_t09_labeling_sheet import export, read_runs
from scripts.score_t09_labels import score
from scripts.t09_pilot import SHA256, load_tasks


def setup_runs(tmp_path: Path) -> list[Path]:
    tasks = load_tasks()
    paths = []
    for tier in ("small", "medium"):
        path = tmp_path / tier
        path.mkdir()
        paths.append(path)
        episodes = []
        with (path / "trace.jsonl").open("w", encoding="utf-8") as stream:
            for task in tasks:
                episodes.append({"item_id": task["item_id"], "calls": 2, "score": 0})
                for index in (1, 2):
                    row = {
                        "item_id": task["item_id"],
                        "index": index,
                        "tier": tier if index == 2 else "medium",
                        "message_roles": ["system", "user"],
                        "message_hashes": ["a" * 64, "b" * 64],
                        "tools_present": index == 2,
                        "role": "planner" if index == 1 else "executor",
                        "step": "planning" if index == 1 else "tool_call",
                        "schema_valid": index == 1 or tier == "medium",
                        "tools": ["foo"] if index == 2 else [],
                        "content": "TOPSECRET",
                    }
                    stream.write(json.dumps(row) + "\n")
        (path / "summary.json").write_text(
            json.dumps(
                {
                    "planner": "medium",
                    "executor": tier,
                    "sha256": SHA256,
                    "complete": True,
                    "mode": "pilot",
                    "episodes": episodes,
                }
            ),
            encoding="utf-8",
        )
    return paths


def write_labels(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_blind_join(tmp_path: Path) -> None:
    paths = setup_runs(tmp_path)
    sheet = tmp_path / "blind.csv"
    export(paths, sheet)
    with pytest.raises(FileExistsError):
        export(paths, sheet)
    raw = sheet.read_text("utf-8-sig")
    assert "TOPSECRET" not in raw and "planning" not in raw and "tool_call" not in raw
    assert "small" not in raw and "medium" not in raw
    with sheet.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 80 and all(r["adim_etiketi"] == "" for r in rows)
    output = tmp_path / "scores.json"
    with pytest.raises(ValueError):
        score(paths, sheet, output)
    for row in rows:
        row["adim_etiketi"] = "query" if row["araclar"] else "planning"
    for broken in (rows[1:], rows + [rows[0]], [*rows[:-1], {**rows[-1], "satir_id": "changed"}]):
        write_labels(sheet, broken)
        with pytest.raises(ValueError):
            score(paths, sheet, output)
        assert not output.exists()
    write_labels(sheet, rows[::-1])
    score(paths, sheet, output)
    results = json.loads(output.read_text("utf-8"))
    assert results["accuracy"] == 0.5 and results["confusion"]["query"]["tool_call"] == 40
    assert results["tiers"]["medium"]["rate"] == 1
    assert results["tiers"]["small"] == {"valid": 0, "total": 20, "rate": 0}
    with pytest.raises(FileExistsError):
        score(paths, sheet, output)


def test_no_partial_or_smoke_scoring(tmp_path: Path) -> None:
    paths = setup_runs(tmp_path)
    with pytest.raises(ValueError):
        read_runs([paths[0], paths[0]])
    with pytest.raises(ValueError):
        read_runs(paths[:1], scoring=True)
    summary = paths[0] / "summary.json"
    report = json.loads(summary.read_text("utf-8"))
    trace = paths[0] / "trace.jsonl"
    lines = trace.read_bytes().splitlines()
    trace.write_bytes(b"\n".join(lines[2:]))
    truncated = [{**report["episodes"][0], "calls": 0}, *report["episodes"][1:]]
    summary.write_text(json.dumps({**report, "episodes": truncated}), encoding="utf-8")
    with pytest.raises(ValueError):
        read_runs(paths, scoring=True)
    trace.write_bytes(b"\n".join(lines))
    for changes in ({"complete": False}, {"mode": "smoke"}, {"episodes": report["episodes"][:-1]}):
        summary.write_text(json.dumps({**report, **changes}), encoding="utf-8")
        with pytest.raises(ValueError):
            score(paths, tmp_path / "missing.csv", tmp_path / "out.json")
