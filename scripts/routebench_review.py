"""CLI for Faz 1.2 human gold verification, blind κ >= 0.80 scoring, and ADR-010 calibration."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import random
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

from sayzek.sim.b0_b1 import RouteItem, load_route_items
from sayzek.stats.agreement import cohen_kappa

logger = logging.getLogger(__name__)

REVIEW_LABELS: tuple[str, ...] = ("dogru", "hatali", "belirsiz")
KAPPA_THRESHOLD: float = 0.80

BLIND_HEADERS: list[str] = [
    "sira",
    "paket",
    "zorluk",
    "soru",
    "onerilen_altin",
    "ek_bilgi",
    "karar",
    "not",
]

JUDGE_CAL_HEADERS: list[str] = [
    "sira",
    "zorluk",
    "soru",
    "altin_cevap",
    "rubrik_maddeleri",
    "insan_puani_0_100",
    "uzunluk_yanliligi_notu",
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _allocate_counts(counts: dict[str, int], target_n: int) -> dict[str, int]:
    """Allocate `target_n` items across keys proportionally via largest-remainder rounding."""
    total = sum(counts.values())
    if target_n <= 0 or target_n > total:
        msg = f"Invalid sample size target_n={target_n} for pool size {total}"
        raise ValueError(msg)

    raw = {k: (counts[k] * target_n) / total for k in counts}
    alloc = {k: int(v) for k, v in raw.items()}
    remainder = target_n - sum(alloc.values())
    ranked = sorted(counts.keys(), key=lambda k: (-(raw[k] - alloc[k]), k))
    for k in ranked:
        if remainder <= 0:
            break
        if alloc[k] < counts[k]:
            alloc[k] += 1
            remainder -= 1
    return alloc


def _round_robin_by_component(
    items: Sequence[RouteItem], quota: int, rng: random.Random
) -> list[RouteItem]:
    """Sample `quota` items while spreading across distinct `template_id` components first."""
    by_comp: dict[str, list[RouteItem]] = defaultdict(list)
    for item in items:
        by_comp[item.template_id].append(item)

    comp_ids = sorted(by_comp)
    rng.shuffle(comp_ids)
    for cid in comp_ids:
        rng.shuffle(by_comp[cid])

    picked: list[RouteItem] = []
    depth = 0
    while len(picked) < quota:
        added_this_round = False
        for cid in comp_ids:
            bucket = by_comp[cid]
            if depth < len(bucket):
                picked.append(bucket[depth])
                added_this_round = True
                if len(picked) == quota:
                    break
        if not added_this_round:
            break
        depth += 1
    return picked


def sample_stratified_items(
    items: Sequence[RouteItem],
    n: int,
    *,
    seed: int = 42,
) -> list[RouteItem]:
    """Return a deterministic package-stratified sample spread across distinct components."""
    if not items:
        msg = "Cannot sample from an empty item sequence"
        raise ValueError(msg)
    by_pkg: dict[str, list[RouteItem]] = defaultdict(list)
    for item in items:
        by_pkg[item.package].append(item)

    counts = {pkg: len(lst) for pkg, lst in by_pkg.items()}
    quotas = _allocate_counts(counts, n)
    rng = random.Random(seed)
    selected: list[RouteItem] = []
    for pkg in sorted(by_pkg):
        selected.extend(_round_robin_by_component(by_pkg[pkg], quotas[pkg], rng))
    return selected


def _render_extra_info(item: RouteItem) -> str:
    if item.package == "comparison" and item.rubric:
        return "\n".join(f"- {criterion}" for criterion in item.rubric)
    if item.package == "agent" and item.agent_spec:
        raw_tools = item.agent_spec.get("tools") or []
        tool_names = [str(tool.get("name", "")) for tool in raw_tools if isinstance(tool, dict)]
        raw_trace = item.agent_spec.get("expected_tool_trace") or []
        trace_names = [str(step.get("name", "")) for step in raw_trace if isinstance(step, dict)]
        return f"Araçlar: {', '.join(tool_names)} | İz: {' -> '.join(trace_names)}"
    return ""


def _write_blind_xlsx(path: Path, rater: str, rows: Sequence[tuple[int, RouteItem]]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "inceleme"
    sheet.append(BLIND_HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)

    for sira, item in rows:
        sheet.append(
            [
                sira,
                item.package,
                item.difficulty,
                item.prompt,
                item.gold_answer,
                _render_extra_info(item),
                None,
                None,
            ]
        )

    for col, width in zip("ABCDEFGH", (6, 15, 10, 58, 32, 42, 14, 30), strict=True):
        sheet.column_dimensions[col].width = width
    for r in range(2, len(rows) + 2):
        for col in ("D", "E", "F", "H"):
            sheet[f"{col}{r}"].alignment = Alignment(wrap_text=True, vertical="top")
    sheet.freeze_panes = "A2"

    validation = DataValidation(
        type="list",
        formula1='"' + ",".join(REVIEW_LABELS) + '"',
        allow_blank=True,
        showErrorMessage=True,
        errorTitle="Geçersiz karar",
        error="Listeden seçin: " + ", ".join(REVIEW_LABELS),
    )
    sheet.add_data_validation(validation)
    if rows:
        validation.add(f"G2:G{len(rows) + 1}")

    info = workbook.create_sheet("bilgi")
    for line in (
        f"Değerlendirici kodu: {rater}",
        (
            "Görev: Her satırdaki soru ile önerilen altın cevabı "
            "(ve varsa rubrik/araç bilgisini) inceleyin."
        ),
        "karar sütununda açılır listeden seçin: dogru / hatali / belirsiz.",
        "hatali veya belirsiz seçiminde lütfen not sütununa kısa gerekçe yazın.",
        "Kurallar: diğer değerlendiriciyle tartışmayın; sırayı ve sira numaralarını değiştirmeyin.",
    ):
        info.append([line])
    info.column_dimensions["A"].width = 92
    workbook.save(path)


def export_blind(
    items: Sequence[RouteItem],
    *,
    out_dir: Path,
    n: int = 200,
    seed: int = 42,
    raters: Sequence[str] = ("D1", "D2"),
    input_sha256: str = "",
) -> Path:
    """Export paired blind verification sheets and the alignment key JSONL."""
    if not raters:
        msg = "At least one rater must be specified"
        raise ValueError(msg)
    out_dir.mkdir(parents=True, exist_ok=True)
    sampled = sample_stratified_items(items, n, seed=seed)
    order_rng = random.Random(seed + 101)
    ordered = list(sampled)
    order_rng.shuffle(ordered)
    numbered = [(idx, item) for idx, item in enumerate(ordered, start=1)]

    for rater in raters:
        clean_rater = rater.strip()
        if not clean_rater:
            msg = "Rater identifier must be non-empty"
            raise ValueError(msg)
        _write_blind_xlsx(out_dir / f"blind_{clean_rater}.xlsx", clean_rater, numbered)

    key_path = out_dir / "blind_key.jsonl"
    key_lines = [
        json.dumps(
            {
                "sira": sira,
                "item_id": item.item_id,
                "package": item.package,
                "template_id": item.template_id,
                "source_group_id": item.source_group_id,
                "difficulty": item.difficulty,
                "gold_answer": item.gold_answer,
                "input_sha256": input_sha256,
            },
            ensure_ascii=False,
        )
        + "\n"
        for sira, item in numbered
    ]
    key_path.write_text("".join(key_lines), encoding="utf-8")
    return key_path


def _parse_decision_matrix(matrix: Sequence[Sequence[str]], source_name: str) -> dict[int, str]:
    header_idx: int | None = None
    col_map: dict[str, int] = {}
    for idx, row in enumerate(matrix):
        normalized = [cell.strip().lower() for cell in row]
        if "sira" in normalized and "karar" in normalized:
            header_idx = idx
            col_map = {name: pos for pos, name in enumerate(normalized) if name}
            break
    if header_idx is None:
        msg = f"Missing 'sira' and 'karar' headers in {source_name}"
        raise ValueError(msg)

    sira_col = col_map["sira"]
    karar_col = col_map["karar"]
    allowed = set(REVIEW_LABELS)
    decisions: dict[int, str] = {}
    for raw_row in matrix[header_idx + 1 :]:
        if all(not cell.strip() for cell in raw_row):
            continue
        if max(sira_col, karar_col) >= len(raw_row):
            msg = f"Truncated row in {source_name}: {raw_row!r}"
            raise ValueError(msg)
        raw_sira = raw_row[sira_col].strip()
        raw_karar = raw_row[karar_col].strip().lower()
        try:
            sira = int(float(raw_sira)) if "." in raw_sira else int(raw_sira)
        except ValueError as exc:
            msg = f"Invalid integer sira {raw_sira!r} in {source_name}"
            raise ValueError(msg) from exc
        if sira in decisions:
            msg = f"Duplicate sira {sira} in {source_name}"
            raise ValueError(msg)
        if raw_karar not in allowed:
            msg = (
                f"Invalid karar {raw_karar!r} at sira={sira} in {source_name}; "
                f"expected {REVIEW_LABELS}"
            )
            raise ValueError(msg)
        decisions[sira] = raw_karar
    return decisions


def _read_rater_decisions(path: Path) -> dict[int, str]:
    if path.suffix.lower() != ".xlsx":
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            matrix = [[cell for cell in row] for row in csv.reader(fh)]
        return _parse_decision_matrix(matrix, str(path))

    workbook = load_workbook(path, data_only=True, read_only=True)
    try:
        for sheet in workbook.worksheets:
            matrix = [
                [
                    ""
                    if v is None
                    else str(int(v) if isinstance(v, float) and v.is_integer() else v)
                    for v in row
                ]
                for row in sheet.iter_rows(values_only=True)
            ]
            try:
                return _parse_decision_matrix(matrix, str(path))
            except ValueError as exc:
                if "Missing 'sira' and 'karar'" in str(exc):
                    continue
                raise
    finally:
        workbook.close()
    msg = f"No worksheet with 'sira' and 'karar' columns found in {path}"
    raise ValueError(msg)


def score_kappa(
    *,
    key_path: Path,
    rater_a_path: Path,
    rater_b_path: Path,
    threshold: float = KAPPA_THRESHOLD,
) -> dict[str, Any]:
    """Compute overall and per-package Cohen's κ across two aligned blind review sheets."""
    key_rows = [
        json.loads(line)
        for line in key_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not key_rows:
        msg = f"Empty blind key file: {key_path}"
        raise ValueError(msg)

    expected_sira = {int(r["sira"]) for r in key_rows}
    dec_a = _read_rater_decisions(rater_a_path)
    dec_b = _read_rater_decisions(rater_b_path)
    if set(dec_a) != expected_sira:
        msg = f"Rater A indices ({len(dec_a)}) do not match blind key ({len(expected_sira)})"
        raise ValueError(msg)
    if set(dec_b) != expected_sira:
        msg = f"Rater B indices ({len(dec_b)}) do not match blind key ({len(expected_sira)})"
        raise ValueError(msg)

    sorted_key = sorted(key_rows, key=lambda r: int(r["sira"]))
    seq_a = [dec_a[int(r["sira"])] for r in sorted_key]
    seq_b = [dec_b[int(r["sira"])] for r in sorted_key]
    overall_obs = sum(1 for a, b in zip(seq_a, seq_b, strict=True) if a == b) / len(sorted_key)
    overall_kappa = cohen_kappa(seq_a, seq_b)

    by_pkg: dict[str, list[tuple[str, str]]] = defaultdict(list)
    disagreements: list[dict[str, Any]] = []
    for row, a, b in zip(sorted_key, seq_a, seq_b, strict=True):
        pkg = str(row["package"])
        by_pkg[pkg].append((a, b))
        if a != b:
            disagreements.append(
                {
                    "sira": int(row["sira"]),
                    "item_id": str(row["item_id"]),
                    "package": pkg,
                    "rater_a": a,
                    "rater_b": b,
                }
            )

    per_package: dict[str, dict[str, Any]] = {}
    for pkg in sorted(by_pkg):
        pairs = by_pkg[pkg]
        pa = [p[0] for p in pairs]
        pb = [p[1] for p in pairs]
        per_package[pkg] = {
            "n": len(pairs),
            "observed_agreement": round(sum(1 for a, b in pairs if a == b) / len(pairs), 4),
            "cohen_kappa": (None if (k := cohen_kappa(pa, pb)) is None else round(k, 4)),
        }

    return {
        "n_items": len(sorted_key),
        "threshold": threshold,
        "observed_agreement": round(overall_obs, 4),
        "cohen_kappa": None if overall_kappa is None else round(overall_kappa, 4),
        "passed": overall_kappa is not None and overall_kappa >= threshold,
        "rater_a_counts": dict(Counter(seq_a)),
        "rater_b_counts": dict(Counter(seq_b)),
        "per_package": per_package,
        "disagreements": disagreements,
    }


def export_judge_cal(
    items: Sequence[RouteItem],
    *,
    out_dir: Path,
    n: int = 100,
    seed: int = 42,
) -> Path:
    """Export ADR-010 human judge calibration sheet over distinct `comparison` components."""
    comp_items = [it for it in items if it.package == "comparison"]
    if n <= 0 or n > len(comp_items):
        msg = f"Invalid judge calibration sample size n={n} for {len(comp_items)} comparison items"
        raise ValueError(msg)

    out_dir.mkdir(parents=True, exist_ok=True)
    by_diff: dict[str, list[RouteItem]] = defaultdict(list)
    for it in comp_items:
        by_diff[it.difficulty or "unknown"].append(it)

    quotas = _allocate_counts({d: len(lst) for d, lst in by_diff.items()}, n)
    rng = random.Random(seed)
    selected: list[RouteItem] = []
    used_templates: set[str] = set()

    # Pick unique-component items across difficulty strata first, then top up if needed.
    for diff in sorted(by_diff):
        fresh = [it for it in by_diff[diff] if it.template_id not in used_templates]
        first_pick = _round_robin_by_component(fresh, min(quotas[diff], len(fresh)), rng)
        selected.extend(first_pick)
        used_templates.update(it.template_id for it in first_pick)
        remaining = quotas[diff] - len(first_pick)
        if remaining > 0:
            picked_ids = {it.item_id for it in first_pick}
            rest_pool = [it for it in by_diff[diff] if it.item_id not in picked_ids]
            selected.extend(_round_robin_by_component(rest_pool, remaining, rng))

    rng.shuffle(selected)
    numbered = [(idx, it) for idx, it in enumerate(selected, start=1)]

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "kalibrasyon"
    sheet.append(JUDGE_CAL_HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)

    key_lines: list[str] = []
    for sira, item in numbered:
        rubric_text = "\n".join(f"- {c}" for c in (item.rubric or []))
        sheet.append(
            [
                sira,
                item.difficulty,
                item.prompt,
                item.gold_answer,
                rubric_text,
                None,
                None,
            ]
        )
        key_lines.append(
            json.dumps(
                {
                    "sira": sira,
                    "item_id": item.item_id,
                    "template_id": item.template_id,
                    "source_group_id": item.source_group_id,
                    "difficulty": item.difficulty,
                    "gold_answer": item.gold_answer,
                    "rubric": item.rubric or [],
                },
                ensure_ascii=False,
            )
            + "\n"
        )

    for col, width in zip("ABCDEFG", (6, 10, 58, 36, 46, 18, 30), strict=True):
        sheet.column_dimensions[col].width = width
    for r in range(2, len(numbered) + 2):
        for col in ("C", "D", "E", "G"):
            sheet[f"{col}{r}"].alignment = Alignment(wrap_text=True, vertical="top")
    sheet.freeze_panes = "A2"

    score_val = DataValidation(
        type="whole",
        operator="between",
        formula1="0",
        formula2="100",
        allow_blank=True,
        showErrorMessage=True,
        errorTitle="Geçersiz puan",
        error="0 ile 100 arasında tam sayı girin.",
    )
    sheet.add_data_validation(score_val)
    score_val.add(f"F2:F{len(numbered) + 1}")
    workbook.save(out_dir / "judge_cal_sheet.xlsx")

    key_path = out_dir / "judge_cal_key.jsonl"
    key_path.write_text("".join(key_lines), encoding="utf-8")
    return key_path


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for Faz 1.2 blind gold verification and ADR-010 judge calibration."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__ or "TR-RouteBench human review CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_blind = subparsers.add_parser("export-blind", help="Export 200-item stratified blind pack.")
    p_blind.add_argument("--input", type=Path, default=Path("data/routebench/v1_draft.jsonl"))
    p_blind.add_argument("--out-dir", type=Path, required=True)
    p_blind.add_argument("--n", type=int, default=200)
    p_blind.add_argument("--seed", type=int, default=42)
    p_blind.add_argument("--raters", nargs="+", default=["D1", "D2"])

    p_kappa = subparsers.add_parser(
        "score-kappa", help="Score aligned blind sheets with Cohen's κ."
    )
    p_kappa.add_argument("--key", type=Path, required=True)
    p_kappa.add_argument("--rater-a", type=Path, required=True)
    p_kappa.add_argument("--rater-b", type=Path, required=True)
    p_kappa.add_argument("--out", type=Path, required=True)
    p_kappa.add_argument("--threshold", type=float, default=KAPPA_THRESHOLD)

    p_cal = subparsers.add_parser(
        "export-judge-cal", help="Export ADR-010 comparison calibration set."
    )
    p_cal.add_argument("--input", type=Path, default=Path("data/routebench/v1_draft.jsonl"))
    p_cal.add_argument("--out-dir", type=Path, required=True)
    p_cal.add_argument("--n", type=int, default=100)
    p_cal.add_argument("--seed", type=int, default=42)

    args = parser.parse_args(argv)
    if args.command == "export-blind":
        items = load_route_items(args.input)
        key_path = export_blind(
            items,
            out_dir=args.out_dir,
            n=args.n,
            seed=args.seed,
            raters=args.raters,
            input_sha256=_sha256_file(args.input),
        )
        logger.info("exported blind review pack (%d items) -> %s", args.n, key_path)
        return 0

    if args.command == "score-kappa":
        report = score_kappa(
            key_path=args.key,
            rater_a_path=args.rater_a,
            rater_b_path=args.rater_b,
            threshold=args.threshold,
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        logger.info(
            "blind kappa=%.4s threshold=%.2f passed=%s disagreements=%d",
            str(report["cohen_kappa"]),
            args.threshold,
            report["passed"],
            len(report["disagreements"]),
        )
        return 0 if report["passed"] else 1

    items = load_route_items(args.input)
    cal_key = export_judge_cal(items, out_dir=args.out_dir, n=args.n, seed=args.seed)
    logger.info("exported ADR-010 judge calibration pack (%d items) -> %s", args.n, cal_key)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
