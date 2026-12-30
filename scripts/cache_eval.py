"""CLI for Faz 0.12 evaluator data: import Görev A, build Görev B blind sheets, agreement, split.

Subcommands: ``import``, ``blind``, ``ingest-labels``, ``agreement``, ``split``. Configuration lives
in ``configs/cache_eval.yaml``; all paths are resolved against ``--root``.
"""

import argparse
import csv
import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import yaml
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

from sayzek.sim.cache_eval import (
    LABELS,
    EvalPair,
    Issue,
    KeyEntry,
    agreement_report,
    build_blind,
    find_cross_duplicates,
    join_labels,
    parse_labels,
    parse_pairs,
    read_csv_matrix,
    rows_from_matrix,
    sha256_file,
    split_agreeing,
    update_prereg_hashes,
    validate_set,
    write_frozen_jsonl,
    write_jsonl,
)

logger = logging.getLogger(__name__)

QUESTION = "Bu iki cümleye aynı yanıt verilebilir mi (aynı anlamda mı)?"
SHEET_HEADER = ["sira", "cumle_a", "cumle_b", "etiket", "not"]


def _load_config(root: Path, config: Path) -> dict[str, Any]:
    path = config if config.is_absolute() else root / config
    return cast(dict[str, Any], yaml.safe_load(path.read_text(encoding="utf-8")))


def _out(root: Path, cfg: dict[str, Any], name: str) -> Path:
    return root / str(cfg["outputs"][name])


def read_matrix(path: Path) -> list[list[str]]:
    """Read a .xlsx (first sheet holding a ``no``/``sira`` header) or CSV into a cell matrix."""
    if path.suffix.lower() != ".xlsx":
        return read_csv_matrix(path)
    workbook = load_workbook(path, data_only=True, read_only=True)
    for sheet in workbook.worksheets:
        matrix = [
            [
                "" if v is None else str(int(v) if isinstance(v, float) and v.is_integer() else v)
                for v in row
            ]
            for row in sheet.iter_rows(values_only=True)
        ]
        try:
            rows_from_matrix(matrix)
        except ValueError:
            continue
        return matrix
    msg = f"No sheet with a 'no'/'sira' header in {path}"
    raise ValueError(msg)


def _log_issues(issues: Sequence[Issue]) -> int:
    for issue in issues:
        log = logger.error if issue.level == "error" else logger.warning
        log("%s [%s] %s", issue.level.upper(), issue.author, issue.message)
    return sum(1 for i in issues if i.level == "error")


def load_pairs(path: Path) -> list[EvalPair]:
    """Load imported pairs from ``pairs_v1.jsonl``."""
    pairs: list[EvalPair] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        pairs.append(
            EvalPair(
                pair_id=r["pair_id"],
                author=r["author"],
                no=int(r["no"]),
                tur=r["tur"],
                kategori=r["kategori"],
                cumle_1=r["cumle_1"],
                cumle_2=r["cumle_2"],
                not_=r["not"],
                duzeltme=r["duzeltme"],
                provenance=r["provenance"],
                flags=tuple(r["flags"]),
            )
        )
    return pairs


def load_key(path: Path) -> list[KeyEntry]:
    """Load the secret blind key."""
    return [
        KeyEntry(
            labeler=r["labeler"],
            sira=int(r["sira"]),
            pair_id=r["pair_id"],
            swapped=bool(r["swapped"]),
        )
        for r in (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
    ]


def cmd_import(root: Path, cfg: dict[str, Any]) -> int:
    """Import and validate all Görev A sets into one JSONL file."""
    all_pairs: list[EvalPair] = []
    issues: list[Issue] = []
    summary: dict[str, Any] = {}
    flags_cfg = cast(dict[str, dict[str, list[int]]], cfg.get("flags") or {})
    for entry in cfg["sets"]:
        author = str(entry["author"])
        flags_by_no: dict[int, list[str]] = {}
        for flag, numbers in flags_cfg.get(author, {}).items():
            for no in numbers:
                flags_by_no.setdefault(int(no), []).append(flag)
        rows = rows_from_matrix(read_matrix(root / str(entry["path"])))
        pairs, parse_issues = parse_pairs(
            rows, author=author, provenance=str(entry["provenance"]), flags_by_no=flags_by_no
        )
        set_issues = [*parse_issues, *validate_set(pairs, author=author)]
        soru = [p for p in pairs if p.kategori == "soru"]
        summary[author] = {
            "n_pairs": len(pairs),
            "by_kategori": {
                k: sum(1 for p in pairs if p.kategori == k)
                for k in sorted({p.kategori for p in pairs})
            },
            "soru_without_question_mark": sum(1 for p in soru if "?" not in p.cumle_1 + p.cumle_2),
            "soru_total": len(soru),
            "flagged": sorted(p.pair_id for p in pairs if p.flags),
            "issues": [i.__dict__ for i in set_issues],
        }
        all_pairs.extend(pairs)
        issues.extend(set_issues)
    cross = find_cross_duplicates(all_pairs)
    issues.extend(cross)
    summary["cross_set"] = [i.__dict__ for i in cross]
    n_errors = _log_issues(issues)
    digest = write_jsonl(_out(root, cfg, "pairs"), [p.to_record() for p in all_pairs])
    summary["pairs_sha256"] = digest
    validation = _out(root, cfg, "validation")
    validation.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    logger.info("Imported %d pairs, sha256=%s, errors=%d", len(all_pairs), digest, n_errors)
    return 1 if n_errors else 0


def write_sheet_xlsx(
    path: Path,
    labeler: str,
    rows: Sequence[Sequence[str]],
    due: str,
    *,
    question: str = QUESTION,
    task: str = "Görev B",
    unit: str = "cümle",
) -> None:
    """Write one blind sheet with a dropdown per row and an instruction page."""
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "etiketler"
    sheet.append([question])
    sheet["A1"].font = Font(bold=True, size=12)
    sheet.append(SHEET_HEADER)
    for cell in sheet[2]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append([int(row[0]), row[1], row[2], None, None])
    for col, width in zip("ABCDE", (6, 55, 55, 16, 35), strict=True):
        sheet.column_dimensions[col].width = width
    for r in range(3, len(rows) + 3):
        for col in "BCE":
            sheet[f"{col}{r}"].alignment = Alignment(wrap_text=True, vertical="top")
    sheet.freeze_panes = "A3"
    validation = DataValidation(
        type="list",
        formula1='"' + ",".join(LABELS) + '"',
        allow_blank=True,
        showErrorMessage=True,
        errorTitle="Geçersiz",
        error="Listeden seçin: " + ", ".join(LABELS),
    )
    sheet.add_data_validation(validation)
    validation.add(f"D3:D{len(rows) + 2}")
    info = workbook.create_sheet("bilgi")
    for line in (
        f"Değerlendirici kodu: {labeler}",
        f"{task}: 'etiketler' sayfasındaki her satırda iki {unit} var.",
        question,
        "etiket sütununda açılır listeden seçin: evet / hayir / emin_degilim.",
        "Kararsız kaldığınızda emin_degilim seçin; tahmin etmeyin.",
        "İsterseniz not sütununa kısa bir açıklama yazabilirsiniz.",
        "Kurallar: yapay zekâ kullanmayın, diğer değerlendiriciyle konuşmayın.",
        f"Teslim: {due} — dosyayı adını değiştirmeden geri gönderin.",
    ):
        info.append([line])
    info.column_dimensions["A"].width = 90
    workbook.save(path)


def _write_sheet_csv(path: Path, rows: Sequence[Sequence[str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([QUESTION])
        writer.writerow(SHEET_HEADER)
        writer.writerows(rows)


def cmd_blind(root: Path, cfg: dict[str, Any], *, force: bool) -> int:
    """Build Görev B blind sheets and the secret key; refuse to replace a key once issued."""
    blind_dir = _out(root, cfg, "blind_dir")
    key_path = blind_dir / "key_v1.jsonl"
    if key_path.exists() and not force:
        logger.error(
            "Blind key %s already exists; sheets may have been sent. Use --force.", key_path
        )
        return 1
    blind_dir.mkdir(parents=True, exist_ok=True)
    pairs = load_pairs(_out(root, cfg, "pairs"))
    assignments = {str(k): str(v) for k, v in cfg["assignments"].items()}
    sheets, key = build_blind(pairs, assignments=assignments, seed=int(cfg["blind_seed"]))
    due = str(cfg["due_date_gorev_b"])
    written: list[Path] = []
    for labeler, rows in sheets.items():
        xlsx = blind_dir / f"{labeler}_gorev_b.xlsx"
        csv_path = blind_dir / f"{labeler}_gorev_b.csv"
        write_sheet_xlsx(xlsx, labeler, rows, due)
        _write_sheet_csv(csv_path, rows)
        written.extend([xlsx, csv_path])
    write_jsonl(key_path, [k.__dict__ for k in key])
    written.append(key_path)
    sums = "".join(f"{sha256_file(p)}  {p.name}\n" for p in written)
    (blind_dir / "SHA256SUMS").write_text(sums, encoding="utf-8")
    for line in sums.splitlines():
        logger.info("%s", line)
    return 0


def cmd_ingest(root: Path, cfg: dict[str, Any], *, labeler: str, source: Path) -> int:
    """Read a returned Görev B sheet and store normalised labels for one labeler."""
    key = [
        k for k in load_key(_out(root, cfg, "blind_dir") / "key_v1.jsonl") if k.labeler == labeler
    ]
    labels, issues = parse_labels(rows_from_matrix(read_matrix(source)), labeler=labeler)
    expected = {k.sira for k in key}
    for sira in sorted(expected - set(labels)):
        if not any(f"sira={sira}:" in i.message for i in issues):
            issues.append(Issue("warning", labeler, f"sira={sira}: missing label"))
    for sira in sorted(set(labels) - expected):
        issues.append(Issue("error", labeler, f"sira={sira}: not in blind key"))
    n_errors = _log_issues(issues)
    out = _out(root, cfg, "labels_dir") / f"{labeler}.jsonl"
    digest = write_jsonl(
        out, [{"labeler": labeler, "sira": s, "etiket": v} for s, v in sorted(labels.items())]
    )
    logger.info(
        "%s: %d labels, source sha256=%s, out sha256=%s",
        labeler,
        len(labels),
        sha256_file(source),
        digest,
    )
    return 1 if n_errors else 0


def _joined(root: Path, cfg: dict[str, Any]) -> tuple[list[EvalPair], list[Any]]:
    pairs = load_pairs(_out(root, cfg, "pairs"))
    key = load_key(_out(root, cfg, "blind_dir") / "key_v1.jsonl")
    labels: dict[str, dict[int, str]] = {}
    for path in sorted(_out(root, cfg, "labels_dir").glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            labels.setdefault(str(r["labeler"]), {})[int(r["sira"])] = str(r["etiket"])
    return pairs, join_labels(key, labels, pairs)


def cmd_agreement(root: Path, cfg: dict[str, Any]) -> int:
    """Write the author–labeler agreement report (Cohen kappa, raw, per kategori/labeler)."""
    _, labeled = _joined(root, cfg)
    report = agreement_report(labeled)
    out = _out(root, cfg, "agreement")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    logger.info(
        "kappa=%s raw=%s scored=%s unsure=%s",
        report["kappa"],
        report["raw_agreement"],
        report["n_scored"],
        report["n_unsure"],
    )
    return 0


def cmd_split(root: Path, cfg: dict[str, Any], *, prereg: Path | None) -> int:
    """Split agreeing pairs 30/70 dev/test, freeze test, optionally record hashes in PREREG."""
    pairs, labeled = _joined(root, cfg)
    dev, test, excluded = split_agreeing(
        labeled, pairs, seed=int(cfg["split_seed"]), dev_fraction=float(cfg["dev_fraction"])
    )
    test_path = _out(root, cfg, "test")
    try:
        test_digest = write_frozen_jsonl(test_path, test)
    except FileExistsError as exc:
        logger.error("%s", exc)
        return 1
    hashes = {
        "dev/pairs.jsonl": write_jsonl(_out(root, cfg, "dev"), dev),
        "test/pairs.jsonl": test_digest,
        "excluded.jsonl": write_jsonl(_out(root, cfg, "excluded"), excluded),
    }
    logger.info("dev=%d test=%d excluded=%d", len(dev), len(test), len(excluded))
    for name, digest in sorted(hashes.items()):
        logger.info("%s %s", digest, name)
    if prereg is not None:
        prereg.write_text(
            update_prereg_hashes(prereg.read_text(encoding="utf-8"), hashes), encoding="utf-8"
        )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Dispatch a cache-eval subcommand; return a non-zero exit code on validation errors."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Faz 0.12 evaluator data tooling.")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--config", type=Path, default=Path("configs/cache_eval.yaml"))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("import", help="Import and validate Görev A sets.")
    blind = sub.add_parser("blind", help="Build Görev B blind sheets and key.")
    blind.add_argument("--force", action="store_true", help="Replace an existing blind key.")
    ingest = sub.add_parser("ingest-labels", help="Read a returned Görev B sheet.")
    ingest.add_argument("--labeler", required=True)
    ingest.add_argument("--file", type=Path, required=True)
    sub.add_parser("agreement", help="Compute author–labeler agreement.")
    split = sub.add_parser("split", help="Split agreeing pairs into dev/test and freeze test.")
    split.add_argument("--update-prereg", type=Path, default=None, help="PREREG.md to update.")
    args = parser.parse_args(argv)
    root: Path = args.root
    cfg = _load_config(root, args.config)
    if args.command == "import":
        return cmd_import(root, cfg)
    if args.command == "blind":
        return cmd_blind(root, cfg, force=args.force)
    if args.command == "ingest-labels":
        return cmd_ingest(root, cfg, labeler=args.labeler, source=args.file)
    if args.command == "agreement":
        return cmd_agreement(root, cfg)
    return cmd_split(root, cfg, prereg=args.update_prereg)


if __name__ == "__main__":
    raise SystemExit(main())
