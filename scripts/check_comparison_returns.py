"""Check returned D1/D2 blind sheets against the original and report human agreement.

A spreadsheet round trip may switch the delimiter to `;` (Turkish Excel) and write CRLF inside
multi-line cells; both are tolerated. Any other change to a fixed column, a `N/A` cell or the
row set stops the analysis, so no kappa is ever computed from an altered sheet.
"""

import argparse
import csv
import io
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from sayzek.stats.agreement import cohen_kappa

logger = logging.getLogger(__name__)
_CELL = re.compile(r"R[1-9]\d*")
_FREE = {"genel_puan", "not"}
_PASS = 80
_MAX_REPORTED = 20


@dataclass(frozen=True)
class RatedRow:
    """One validated human rating; length is taken from the original sheet."""

    row_id: str
    item_id: str
    cells: tuple[int, ...]
    score: int
    response_chars: int


class HumanAgreement(BaseModel):
    """Inter-rater agreement of D1 and D2 on the same original sheet."""

    n_rows: int
    n_cells: int
    pass80_kappa: float | None
    criterion_kappa: float | None
    mean_score_d1: float
    mean_score_d2: float


def read_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read a CSV written with `,` or `;`, with or without BOM, normalising CRLF in cells."""
    text = path.read_bytes().decode("utf-8-sig")
    header = text.split("\n", 1)[0]
    delimiter = ";" if header.count(";") > header.count(",") else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    fields = list(reader.fieldnames or [])
    rows = []
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"Malformed row in {path}")
        rows.append({k: v.replace("\r\n", "\n") for k, v in row.items()})
    return fields, rows


def score_cells(row_id: str, raw: Sequence[str], supplied: str) -> tuple[tuple[int, ...], int]:
    """Return active cells and their score; a non-blank supplied score must agree."""
    if not raw or any(value not in {"0", "1"} for value in raw):
        raise ValueError(f"{row_id}: active R cells must all be 0 or 1")
    cells = tuple(int(value) for value in raw)
    score = round(100 * sum(cells) / len(cells))
    if supplied.strip() and float(supplied) != score:
        raise ValueError(f"{row_id}: genel_puan {supplied!r} does not match {score}")
    return cells, score


def _by_id(path: Path, rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        rid = row.get("row_id", "").strip()
        if not rid or rid in out:
            raise ValueError(f"Missing or duplicate row_id {rid!r} in {path}")
        out[rid] = row
    return out


def validate_return(original: Path, returned: Path) -> dict[str, RatedRow]:
    """Validate a filled sheet against its untouched original, in original row order."""
    o_fields, o_rows = read_rows(original)
    r_fields, r_rows = read_rows(returned)
    if set(o_fields) != set(r_fields) or len(r_fields) != len(set(r_fields)):
        raise ValueError(f"{returned}: columns differ from the original sheet")
    source = _by_id(original, o_rows)
    filled = _by_id(returned, r_rows)
    if source.keys() != filled.keys():
        missing = sorted(source.keys() - filled.keys())[:_MAX_REPORTED]
        extra = sorted(filled.keys() - source.keys())[:_MAX_REPORTED]
        raise ValueError(f"{returned}: row_id set differs (missing={missing}, extra={extra})")
    cell_cols = sorted((f for f in o_fields if _CELL.fullmatch(f)), key=lambda f: int(f[1:]))
    fixed = [f for f in o_fields if f not in _FREE and not _CELL.fullmatch(f)]
    problems: list[str] = []
    out: dict[str, RatedRow] = {}
    for rid, src in source.items():
        row = filled[rid]
        changed = [f for f in fixed if row[f] != src[f]]
        changed += [f"{f} (N/A)" for f in cell_cols if (src[f] == "N/A") != (row[f] == "N/A")]
        if changed:
            problems.append(f"{rid}: changed {', '.join(changed)}")
            continue
        active = [f for f in cell_cols if src[f] != "N/A"]
        blank = [f for f in active if row[f].strip() not in {"0", "1"}]
        if blank:
            problems.append(f"{rid}: {', '.join(blank)} must be 0 or 1")
            continue
        try:
            cells, score = score_cells(rid, [row[f].strip() for f in active], row["genel_puan"])
        except ValueError as exc:
            problems.append(f"{exc} (genel_puan)")
            continue
        out[rid] = RatedRow(rid, src["item_id"], cells, score, len(src.get("yanit", "")))
    if problems:
        shown = "; ".join(problems[:_MAX_REPORTED])
        raise ValueError(f"{returned}: {len(problems)} invalid row(s): {shown}")
    return out


def human_agreement(original: Path, d1: Path, d2: Path) -> HumanAgreement:
    """Cohen kappa for the >= 80 decision and for all paired active criteria."""
    a = validate_return(original, d1)
    b = validate_return(original, d2)
    ids = list(a)
    cells_a = [c for rid in ids for c in a[rid].cells]
    cells_b = [c for rid in ids for c in b[rid].cells]
    return HumanAgreement(
        n_rows=len(ids),
        n_cells=len(cells_a),
        pass80_kappa=cohen_kappa(
            [a[rid].score >= _PASS for rid in ids], [b[rid].score >= _PASS for rid in ids]
        ),
        criterion_kappa=cohen_kappa(cells_a, cells_b),
        mean_score_d1=sum(a[rid].score for rid in ids) / len(ids),
        mean_score_d2=sum(b[rid].score for rid in ids) / len(ids),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: `check` one return, or `agreement` between D1 and D2."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Validate one returned sheet.")
    check.add_argument("--original", type=Path, required=True)
    check.add_argument("--returned", type=Path, required=True)
    agree = sub.add_parser("agreement", help="Validate both returns and report D1-D2 kappa.")
    agree.add_argument("--original", type=Path, required=True)
    agree.add_argument("--d1", type=Path, required=True)
    agree.add_argument("--d2", type=Path, required=True)
    agree.add_argument("--out-json", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            rows = validate_return(args.original, args.returned)
            cells = sum(len(r.cells) for r in rows.values())
            logger.info("%s: %d rows, %d rated cells, valid", args.returned, len(rows), cells)
            return 0
        payload = human_agreement(args.original, args.d1, args.d2).model_dump_json(indent=2)
    except (ValueError, OSError) as exc:
        logger.error("%s", exc)
        return 1
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(payload + "\n", encoding="utf-8")
    logger.info("Result:\n%s", payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
