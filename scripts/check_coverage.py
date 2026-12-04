"""Enforce the per-file branch coverage floor on core modules (AUD-TST-02, PLAN.md: 85%).

Reads a coverage.py JSON report (`pytest --cov-branch --cov-report=json:coverage.json`) and
fails when any core-module file is below the floor. A total-only `--cov-fail-under` would let
a weak core file hide behind well-tested analysis code.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_FLOOR = 85.0
# Core modules named in AGENTS.md (mypy --strict set): gateway, normalize, telemetry, store,
# stats, scoring, manifest; plus cache (Faz 2.2), which runs inside every gateway request.
CORE_PREFIXES: tuple[str, ...] = (
    "src/sayzek/gateway/",
    "src/sayzek/cache/",
    "src/sayzek/normalize/",
    "src/sayzek/telemetry/",
    "src/sayzek/store/",
    "src/sayzek/stats/",
    "src/sayzek/scoring/",
    "src/sayzek/manifest.py",
)


def _normalize(path: str) -> str:
    return path.replace("\\", "/")


def core_coverage_violations(
    report: Mapping[str, Any],
    *,
    floor: float = DEFAULT_FLOOR,
    core_prefixes: Sequence[str] = CORE_PREFIXES,
) -> list[tuple[str, float]]:
    """Return `(file, percent)` for every core file below `floor`, sorted by path.

    Raises ValueError when the report lacks branch data or contains no core file, so a
    misconfigured run cannot pass vacuously.
    """
    meta = report.get("meta")
    if not isinstance(meta, Mapping) or meta.get("branch_coverage") is not True:
        msg = "coverage report has no branch data; run pytest with --cov-branch"
        raise ValueError(msg)
    files = report.get("files")
    if not isinstance(files, Mapping):
        msg = "coverage report has no `files` mapping"
        raise ValueError(msg)

    violations: list[tuple[str, float]] = []
    seen = 0
    for raw_path, entry in files.items():
        path = _normalize(str(raw_path))
        if not any(prefix in path for prefix in core_prefixes):
            continue
        seen += 1
        percent = float(entry["summary"]["percent_covered"])
        if percent < floor:
            violations.append((path, percent))
    if seen == 0:
        msg = "coverage report contains no core-module files"
        raise ValueError(msg)
    return sorted(violations)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point: exit 1 when a core file is below the floor."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="coverage.py JSON report path")
    parser.add_argument("--floor", type=float, default=DEFAULT_FLOOR)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    report = json.loads(args.report.read_text(encoding="utf-8"))
    try:
        violations = core_coverage_violations(report, floor=args.floor)
    except ValueError as exc:
        logger.error("coverage check failed: %s", exc)
        return 1
    for path, percent in violations:
        logger.error("core coverage below %.0f%%: %s = %.1f%%", args.floor, path, percent)
    if violations:
        return 1
    logger.info("core coverage floor %.0f%% met", args.floor)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
