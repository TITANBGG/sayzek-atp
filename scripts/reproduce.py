"""L1 reproducibility script: generate tables from JSONL telemetry via DuckDB."""

import argparse
import csv
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import duckdb

logger = logging.getLogger(__name__)


def _latest_run_dir(runs_dir: Path) -> Path:
    """Find the most recent run directory containing `telemetry.jsonl`."""
    candidates = sorted(
        (p for p in runs_dir.iterdir() if p.is_dir() and (p / "telemetry.jsonl").exists()),
        key=lambda p: p.name,
    )
    if not candidates:
        msg = f"No run directories with telemetry.jsonl found under {runs_dir}"
        raise FileNotFoundError(msg)
    return candidates[-1]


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
        rows: list[tuple[Any, ...]] = conn.execute(
            """
            SELECT
                route_decision AS baseline,
                COUNT(*) AS n_items,
                AVG(CAST(scores.score AS DOUBLE)) AS mean_score,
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


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for L1 table reproduction (`make reproduce`)."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Reproduce SAYZEK-ATP tables from JSONL.")
    parser.add_argument("--run-dir", type=Path, default=None, help="Specific run directory.")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory for tables.")
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"), help="Root runs directory.")
    args = parser.parse_args(argv)

    try:
        run_dir = args.run_dir or _latest_run_dir(args.runs_dir)
        reproduce_run(run_dir, args.out_dir)
    except FileNotFoundError as exc:
        logger.error("L1 reproduce skipped/failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
