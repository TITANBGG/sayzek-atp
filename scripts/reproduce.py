"""Reproduce the published tables from saved outputs, without a GPU (L1, `make reproduce`).

The plan (`configs/reproduce/faz1-trainval-thinking-middle.yaml`) lists the inputs with their
SHA-256, the steps with their dependencies, and the folder of the published tables; `--plan`
chooses another one, such as the older `faz1-trainval.yaml`. The command ends with an error
when an input is missing or changed, a step fails, or a single table cell differs. No model is
called and the test split is not read.

`--run-dir` aggregates the JSONL telemetry of one run into a B0/B1 table via DuckDB instead.
"""

import argparse
import csv
import hashlib
import logging
import os
import re
import shlex
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from graphlib import TopologicalSorter
from itertools import zip_longest
from pathlib import Path
from typing import Any

import duckdb
import yaml

logger = logging.getLogger(__name__)

DEFAULT_PLAN = Path("configs/reproduce/faz1-trainval-thinking-middle.yaml")
TIME_LIMIT_S = 15 * 60
_STRUCT_SCORE_RE = re.compile(r"\bscore\b", re.IGNORECASE)


# --- Telemetry of one run -----------------------------------------------------------


def _score_select_expr(conn: duckdb.DuckDBPyConnection, telemetry_path: Path) -> str:
    """Select `scores.score` only when DuckDB infers a STRUCT with a `score` field."""
    columns = conn.execute(
        "DESCRIBE SELECT * FROM read_json_auto(?)",
        [str(telemetry_path)],
    ).fetchall()
    col_types = {str(col[0]): str(col[1]) for col in columns}
    scores_type = col_types.get("scores", "")
    if "STRUCT(" in scores_type.upper() and _STRUCT_SCORE_RE.search(scores_type):
        return "AVG(TRY_CAST(scores.score AS DOUBLE))"
    return "CAST(NULL AS DOUBLE)"


def reproduce_run(run_dir: Path, out_dir: Path | None = None) -> tuple[Path, Path]:
    """Aggregate `telemetry.jsonl` using DuckDB and write deterministic CSV/Markdown tables."""
    telemetry_path = run_dir / "telemetry.jsonl"
    if not telemetry_path.exists():
        msg = f"Missing telemetry file: {telemetry_path}"
        raise FileNotFoundError(msg)

    dest_dir = out_dir or (run_dir / "tables")
    dest_dir.mkdir(parents=True, exist_ok=True)
    csv_path = dest_dir / "reproduced_b0_b1.csv"
    md_path = dest_dir / "reproduced_b0_b1.md"

    conn = duckdb.connect(":memory:")
    try:
        score_expr = _score_select_expr(conn, telemetry_path)
        rows: list[tuple[Any, ...]] = conn.execute(
            f"""
            SELECT
                route_decision AS baseline,
                COUNT(*) AS n_items,
                {score_expr} AS mean_score,
                SUM(CAST(tokens_in AS BIGINT)) AS total_tokens_in,
                SUM(CAST(tokens_out AS BIGINT)) AS total_tokens_out,
                SUM(CAST(cost.usd AS DOUBLE)) AS total_cost_usd,
                SUM(CAST(cost.gpu_seconds_isolated AS DOUBLE)) AS gpu_seconds_isolated,
                SUM(CAST(cost.gpu_seconds_amortized AS DOUBLE)) AS gpu_seconds_amortized
            FROM read_json_auto(?)
            GROUP BY route_decision
            ORDER BY route_decision
            """,
            [str(telemetry_path)],
        ).fetchall()
    finally:
        conn.close()

    headers = [
        "baseline",
        "n_items",
        "mean_score",
        "total_tokens_in",
        "total_tokens_out",
        "total_cost_usd",
        "gpu_seconds_isolated",
        "gpu_seconds_amortized",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        for baseline, n_items, mean_score, tok_in, tok_out, usd, gpu_iso, gpu_amo in rows:
            writer.writerow(
                [
                    baseline,
                    int(n_items),
                    f"{float(mean_score or 0.0):.4f}",
                    int(tok_in or 0),
                    int(tok_out or 0),
                    f"{float(usd or 0.0):.8f}",
                    f"{float(gpu_iso):.6f}" if gpu_iso is not None else "TODO(ölçülecek)",
                    f"{float(gpu_amo):.6f}" if gpu_amo is not None else "TODO(ölçülecek)",
                ]
            )

    md_header = (
        "| Baseline | N | Mean Score | Tokens In | Tokens Out | Cost (USD) | "
        "GPU-s (Isolated) | GPU-s (Amortized) |"
    )
    md_lines = [
        md_header,
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for baseline, n_items, mean_score, tok_in, tok_out, usd, gpu_iso, gpu_amo in rows:
        iso_str = f"{float(gpu_iso):.4f}" if gpu_iso is not None else "TODO(ölçülecek)"
        amo_str = f"{float(gpu_amo):.4f}" if gpu_amo is not None else "TODO(ölçülecek)"
        md_lines.append(
            f"| {baseline} | {int(n_items)} | {float(mean_score or 0.0):.2f} | "
            f"{int(tok_in or 0)} | {int(tok_out or 0)} | {float(usd or 0.0):.6f} | "
            f"{iso_str} | {amo_str} |"
        )
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    logger.info("Reproduced L1 tables into %s", dest_dir)
    return csv_path, md_path


# --- Plan --------------------------------------------------------------------------


def input_sha256(path: Path) -> str:
    """Hash of a file with LF line ends, so a Windows checkout gives the same value."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def input_problems(inputs: Mapping[str, str]) -> list[str]:
    """Name every input that is missing or has another content, the latter with its hash."""

    def problem(path: str) -> str | None:
        if not Path(path).is_file():
            return f"missing input: {path}"
        digest = input_sha256(Path(path))
        return None if digest == inputs[path] else f"changed input: {path} ({digest})"

    with ThreadPoolExecutor() as pool:
        return [text for text in pool.map(problem, inputs) if text is not None]


def _command(plan: Mapping[str, Any], step: Mapping[str, Any], out_dir: Path) -> list[str]:
    """Expand the plan variables; a later variable may use the earlier ones."""
    text = str(step["run"])
    for name, value in reversed(plan["variables"].items()):
        text = text.replace("{" + name + "}", value)
    tokens = [token.replace("{out}", out_dir.as_posix()) for token in shlex.split(text)]
    return [sys.executable, "-m", *tokens]


def run_steps(plan: Mapping[str, Any], out_dir: Path) -> None:
    """Start every step as soon as the steps before it are done; one failure stops them all."""
    steps = plan["steps"]
    order = TopologicalSorter({name: step.get("after", ()) for name, step in steps.items()})
    order.prepare()
    logs = out_dir / "logs"
    logs.mkdir(parents=True)
    running: dict[str, tuple[subprocess.Popen[bytes], float]] = {}
    try:
        while order.is_active():
            for name in order.get_ready():
                with (logs / f"{name}.log").open("wb") as log:
                    process = subprocess.Popen(
                        _command(plan, steps[name], out_dir),
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        env={**os.environ, **plan["environment"]},
                    )
                running[name] = process, time.monotonic()
            time.sleep(0.05)
            for name in [n for n, (process, _) in running.items() if process.poll() is not None]:
                process, started = running.pop(name)
                if process.returncode != 0:
                    lines = (logs / f"{name}.log").read_text("utf-8", "replace").splitlines()
                    msg = f"step `{name}` failed:\n" + "\n".join(lines[-15:])
                    raise RuntimeError(msg)
                logger.info("%s done in %.0f s", name, time.monotonic() - started)
                order.done(name)
    finally:
        for process, _ in running.values():
            process.kill()


def _read_table(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def table_differences(published: Path, produced: Path) -> list[str]:
    """Compare CSV tables cell by cell and SVG figures as a whole; only line ends may differ."""
    old, new = (
        {path.name for path in folder.iterdir() if path.suffix in (".csv", ".svg")}
        for folder in (published, produced)
    )
    problems = [f"table not reproduced: {name}" for name in sorted(old - new)]
    problems += [f"table not published: {name}" for name in sorted(new - old)]
    for name in sorted(old & new):
        if name.endswith(".svg"):
            if input_sha256(published / name) != input_sha256(produced / name):
                problems.append(f"{name}: the figure differs")
            continue
        before, after = _read_table(published / name), _read_table(produced / name)
        if len(before) != len(after):
            problems.append(f"{name}: published {len(before)} lines, reproduced {len(after)}")
        for number, (row, other) in enumerate(zip(before, after, strict=False), 1):
            for column, (cell, value) in enumerate(zip_longest(row, other)):
                if cell != value:
                    title = before[0][column] if column < len(before[0]) else f"column {column}"
                    problems.append(
                        f"{name} line {number} ({row[0]}), {title}: "
                        f"published {cell}, reproduced {value}"
                    )
    return problems


def reproduce_plan(plan_path: Path, out_dir: Path) -> int:
    """Check the inputs, run the steps and compare the tables with the published ones."""
    started = time.monotonic()
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    if out_dir.exists():
        msg = f"Refusing to reuse existing output directory: {out_dir}"
        raise SystemExit(msg)
    problems = input_problems(plan["inputs"])
    if problems:
        logger.error("%s\n%s", "\n".join(problems), plan.get("inputs_note", ""))
        return 1
    logger.info("%d inputs match; running %d steps", len(plan["inputs"]), len(plan["steps"]))
    try:
        run_steps(plan, out_dir)
    except RuntimeError as exc:
        logger.error("%s", exc)
        return 1
    produced = Path(plan["produced_tables"].replace("{out}", out_dir.as_posix()))
    problems = table_differences(Path(plan["published_tables"]), produced)
    elapsed = time.monotonic() - started
    if elapsed > TIME_LIMIT_S:
        logger.warning("The reproduction took %.0f s, over the limit of %d s", elapsed, 900)
    if problems:
        logger.error("Reproduced tables in %s differ:\n%s", produced, "\n".join(problems))
        return 1
    logger.info("Every published table was reproduced in %.0f s: %s", elapsed, produced)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for the L1 reproduction (`make reproduce`)."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN, help="Inputs, steps, tables.")
    parser.add_argument("--run-dir", type=Path, help="Aggregate the telemetry of one run instead.")
    parser.add_argument("--out-dir", type=Path, help="New output directory.")
    args = parser.parse_args(argv)
    if args.run_dir is None:
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        return reproduce_plan(args.plan, args.out_dir or Path("runs") / f"reproduce-{stamp}")
    try:
        reproduce_run(args.run_dir, args.out_dir)
    except FileNotFoundError as exc:
        logger.error("L1 reproduce failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
