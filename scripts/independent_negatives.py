"""Pin independent CacheBench test negatives and enforce Hard Gate 6 (Faz 1.10, ADR-006).

Hard Gate 6: guard rules are not written before the SHA-256 of the independent test
negatives is pinned. `pin` validates the human-written file and writes its digest once;
`check` fails if `src/sayzek/guard/` has code while the pin is missing, changed, or was
not committed strictly earlier than the first guard commit.
"""

import argparse
import hashlib
import json
import logging
import re
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from sayzek.sim.cache_eval import read_csv_matrix, rows_from_matrix

logger = logging.getLogger(__name__)

NEGATIVES_PATH = Path("data/cachebench/independent_negatives_v1.jsonl")
PIN_PATH = Path("data/cachebench/independent_negatives_v1.sha256")
GUARD_DIR = Path("src/sayzek/guard")

# Categories the Faz 2.4 guard is designed to catch (ADR-009, docs/cachebench-kilavuz.md).
RULE_CATEGORIES = frozenset(
    {
        "negation",
        "person",
        "tense_mood",
        "ability_permission",
        "question",
        "entity",
        "numeric",
        "direction",
        "constraint",
        "time_sensitive",
    }
)
OUT_OF_RULE_CATEGORY = "other"
REQUIRED_TEXT_FIELDS = ("pair_id", "query_a", "query_b", "template_id", "source_group_id")
_AUTHOR_RE = re.compile(r"^D[0-9]+$")

# Turkish category names used in the evaluator CSV template (docs/cachebench-kilavuz.md §2).
CSV_CATEGORY_CODES = {
    "olumsuzluk": "negation",
    "kisi": "person",
    "zaman_kip": "tense_mood",
    "yeterlilik_izin": "ability_permission",
    "soru": "question",
    "varlik": "entity",
    "sayi": "numeric",
    "zit_yon": "direction",
    "kisit": "constraint",
    "zamana_duyarli": "time_sensitive",
    "diger": "other",
}


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _record_errors(idx: int, rec: Mapping[str, Any]) -> list[str]:
    where = f"record {idx} ({rec.get('pair_id', '?')})"
    errors = [
        f"{where}: `{field}` must be a non-empty string"
        for field in REQUIRED_TEXT_FIELDS
        if not isinstance(rec.get(field), str) or not str(rec.get(field)).strip()
    ]
    if rec.get("label") != "hard_negative":
        errors.append(f"{where}: `label` must be hard_negative")
    category = rec.get("category")
    if category not in RULE_CATEGORIES and category != OUT_OF_RULE_CATEGORY:
        errors.append(f"{where}: unknown `category` {category!r}")
    if not isinstance(rec.get("author"), str) or not _AUTHOR_RE.match(rec["author"]):
        errors.append(f"{where}: `author` must be an anonymous evaluator code like D1")
    if rec.get("provenance") != "insan_yazimi":
        errors.append(f"{where}: `provenance` must be insan_yazimi")
    if rec.get("independent") is not True:
        errors.append(f"{where}: `independent` must be true")
    query_a, query_b = rec.get("query_a"), rec.get("query_b")
    if isinstance(query_a, str) and isinstance(query_b, str) and _norm(query_a) == _norm(query_b):
        errors.append(f"{where}: queries are identical after whitespace/case folding")
    return errors


def validate_negatives(records: Sequence[Mapping[str, Any]]) -> list[str]:
    """Return every problem that disqualifies `records` as an independent negative set."""
    if not records:
        return ["negative set is empty"]
    errors: list[str] = []
    seen: set[str] = set()
    for idx, rec in enumerate(records):
        errors.extend(_record_errors(idx, rec))
        pair_id = rec.get("pair_id")
        if isinstance(pair_id, str):
            if pair_id in seen:
                errors.append(f"record {idx}: duplicate `pair_id` {pair_id!r}")
            seen.add(pair_id)
    if not any(rec.get("category") == OUT_OF_RULE_CATEGORY for rec in records):
        errors.append(
            f"set needs at least one out-of-rule example (`category` = {OUT_OF_RULE_CATEGORY})"
        )
    return errors


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def import_csv(repo: Path, csv_by_author: Mapping[str, Path], out: Path) -> int:
    """Convert evaluator CSVs (`no;kategori;cumle_1;cumle_2;not`) into the negatives JSONL.

    Run by the project owner so the guard author never reads the pairs before they are pinned.
    """
    out_file = repo / out
    if out_file.exists():
        msg = f"{out.as_posix()} already exists; independent negatives are written once"
        raise FileExistsError(msg)
    records: list[dict[str, Any]] = []
    problems: list[str] = []
    for author, csv_path in csv_by_author.items():
        if not _AUTHOR_RE.match(author):
            problems.append(f"author {author!r} must be an anonymous code like D1")
            continue
        for row in rows_from_matrix(read_csv_matrix(csv_path)):
            no = row.get("no", "").strip()
            raw_category = row.get("kategori", "").strip().lower()
            code = CSV_CATEGORY_CODES.get(raw_category)
            if code is None:
                problems.append(f"{csv_path.name} row {no}: unknown kategori {raw_category!r}")
                continue
            pair_id = f"{author}-n{int(no):03d}"
            records.append(
                {
                    "pair_id": pair_id,
                    "category": code,
                    "label": "hard_negative",
                    "query_a": row.get("cumle_1", "").strip(),
                    "query_b": row.get("cumle_2", "").strip(),
                    "template_id": f"ind-{pair_id}",
                    "source_group_id": f"ind-{pair_id}",
                    "author": author,
                    "provenance": "insan_yazimi",
                    "independent": True,
                }
            )
    problems.extend(validate_negatives(records))
    if problems:
        raise ValueError("; ".join(problems))
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_bytes(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records).encode("utf-8")
    )
    return len(records)


def pin_negatives(repo: Path, negatives: Path, pin: Path) -> str:
    """Validate the negatives file and write its digest; never re-pin different data."""
    records = _load_jsonl(repo / negatives)
    errors = validate_negatives(records)
    if errors:
        raise ValueError("; ".join(errors))
    digest = _sha256(repo / negatives)
    pin_file = repo / pin
    if pin_file.exists():
        pinned = pin_file.read_text(encoding="utf-8").split()[0]
        if pinned != digest:
            msg = f"{pin.as_posix()} already pinned to {pinned}; open a new version instead"
            raise ValueError(msg)
        return digest
    pin_file.parent.mkdir(parents=True, exist_ok=True)
    pin_file.write_bytes(f"{digest}  {negatives.as_posix()}\n".encode())
    return digest


def _git_lines(repo: Path, *args: str) -> list[str]:
    out = subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout
    return [line for line in out.splitlines() if line.strip()]


def _first_commit(repo: Path, path: Path) -> str | None:
    commits = _git_lines(repo, "log", "--format=%H", "--", path.as_posix())
    return commits[-1] if commits else None


def _is_ancestor(repo: Path, older: str, newer: str) -> bool:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", older, newer], cwd=repo, capture_output=True
    )
    return result.returncode == 0


def check_gate(repo: Path, pin: Path = PIN_PATH, guard_dir: Path = GUARD_DIR) -> list[str]:
    """Return Hard Gate 6 violations; empty while no guard code exists."""
    guard_root = repo / guard_dir
    if not guard_root.is_dir() or not any(guard_root.rglob("*.py")):
        return []
    pin_file = repo / pin
    if not pin_file.exists():
        return [f"guard code exists but independent negatives are not pinned ({pin.as_posix()})"]
    digest, rel_target = pin_file.read_text(encoding="utf-8").split()
    target = repo / rel_target
    if not target.exists():
        return [f"pinned file {rel_target} is missing"]
    errors: list[str] = []
    if _sha256(target) != digest:
        errors.append(f"digest mismatch for {rel_target}: pinned {digest}")
    pin_commit = _first_commit(repo, pin)
    if pin_commit is None:
        errors.append(f"{pin.as_posix()} is not committed; commit it before any guard code")
        return errors
    guard_commit = _first_commit(repo, guard_dir)
    if guard_commit is not None and (
        guard_commit == pin_commit or not _is_ancestor(repo, pin_commit, guard_commit)
    ):
        errors.append(
            "the pin must be committed in an earlier commit than the first guard commit "
            f"(pin {pin_commit[:12]}, guard {guard_commit[:12]})"
        )
    return errors


def main(argv: Sequence[str] | None = None) -> int:
    """`pin` the independent negatives or `check` Hard Gate 6; exit 1 on any problem."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("command", choices=["import-csv", "pin", "check"])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument(
        "--csv", action="append", default=[], help="AUTHOR=path, e.g. D1=D1_negatifler.csv"
    )
    args = parser.parse_args(argv)

    if args.command == "import-csv":
        try:
            pairs = [item.split("=", 1) for item in args.csv]
            if any(len(pair) != 2 for pair in pairs):
                raise ValueError("--csv must look like D1=path/to/file.csv")
            count = import_csv(args.repo, {a: Path(p) for a, p in pairs}, NEGATIVES_PATH)
        except (ValueError, FileExistsError) as exc:
            logger.error("import refused: %s", exc)
            return 1
        logger.info("wrote %d independent negatives to %s", count, NEGATIVES_PATH.as_posix())
        return 0

    if args.command == "pin":
        try:
            digest = pin_negatives(args.repo, NEGATIVES_PATH, PIN_PATH)
        except ValueError as exc:
            logger.error("pin refused: %s", exc)
            return 1
        logger.info("pinned %s sha256=%s", NEGATIVES_PATH.as_posix(), digest)
        return 0

    errors = check_gate(args.repo)
    for err in errors:
        logger.error("Hard Gate 6: %s", err)
    if not errors:
        logger.info("Hard Gate 6 holds")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
