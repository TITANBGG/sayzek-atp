"""CLI for Faz 1.2 human gold verification, blind κ >= 0.80 scoring, and ADR-010 calibration."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import random
from collections import defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from sayzek.scoring.metrics import (
    exact_label_score,
    numbered_options_from_prompt,
    numeric_tolerance_score,
    parse_turkish_number,
)
from sayzek.sim.b0_b1 import RouteItem, load_route_items
from sayzek.stats.agreement import cohen_kappa
from sayzek.stats.intervals import wilson_ci

logger = logging.getLogger(__name__)

REVIEW_LABELS: tuple[str, ...] = ("dogru", "hatali", "belirsiz")
KAPPA_THRESHOLD: float = 0.80

# One tab per package, in the order to fill them: an unfinished kit still covers the first ones.
KIT_TABS: dict[str, str] = {
    "numeric": "1 Sayısal",
    "extraction": "2 Bilgi çıkarma",
    "classification": "3 Sınıflandırma",
    "agent": "4 Ajan",
    "comparison": "5 Karşılaştırma",
}
# Raters answer these themselves: seeing the proposed gold first would anchor them.
ANSWER_PACKAGES: frozenset[str] = frozenset({"numeric", "classification"})
KIT_WIDTHS: dict[str, int] = {"sira": 6, "soru": 90, "cevabiniz": 16, "karar": 12, "not": 36}
KIT_GUIDE: tuple[str, ...] = (
    "Amaç: Sorulara yazılmış doğru cevapların gerçekten doğru olup olmadığını görmek.",
    "Her soru türü ayrı sekmede. Sekmeleri soldan sağa doldurun. Bitiremezseniz olduğu gibi "
    "geri gönderin, doldurduğunuz satırlar kullanılır.",
    "1 Sayısal: Soruyu kendiniz çözün. Sonucu yalnızca sayı olarak cevabiniz sütununa yazın. "
    "Hesap makinesi kullanabilirsiniz.",
    "2 Bilgi çıkarma: Önce cevabı metinden kendiniz bulun, sonra önerilen cevaba bakın. "
    "karar sütununda dogru, hatali veya belirsiz seçin.",
    "3 Sınıflandırma: Metne en uygun seçeneğin numarasını (1, 2, 3 gibi) cevabiniz sütununa yazın.",
    "4 Ajan: Görevi yapmak için ilk olarak hangi araç, hangi bilgilerle çağrılmalı? Beklenen "
    "1. adım buysa dogru, değilse hatali seçin. Başka bir ilk adım da aynı ölçüde doğruysa "
    "belirsiz seçin.",
    "5 Karşılaştırma: Önerilen cevap kaynaklara göre doğru ve soru için yeterli mi? Puanlama "
    "maddelerinden biri soruda istenmeyen bir ayrıntı arıyorsa numarasını not sütununa yazın.",
    "Bir sorunun tek cevabı yoksa cevabiniz sütununu boş bırakın ve nedenini not sütununa yazın. "
    "hatali ve belirsiz kararlarında da kısa bir not yazın.",
    "Yapay zekâ kullanmayın, diğer değerlendiriciyle konuşmayın. Satırların sırasını ve sira "
    "numaralarını değiştirmeyin.",
)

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


def _numbered(lines: Iterable[str]) -> str:
    return "\n".join(f"{i}. {line}" for i, line in enumerate(lines, start=1))


def _proposal(item: RouteItem) -> dict[str, str]:
    """Return the columns a rater has to judge; empty where the gold must stay hidden."""
    if item.package in ANSWER_PACKAGES:
        return {}
    if item.package == "agent":
        steps = (item.agent_spec or {}).get("expected_tool_trace") or []
        calls = []
        for step in steps:
            arguments = (step.get("arguments") or {}).items()
            typed = (f"{name}={json.dumps(value, ensure_ascii=False)}" for name, value in arguments)
            calls.append(f"{step['name']}({', '.join(typed)})")
        return {"beklenen_adimlar": _numbered(calls)}
    if item.package == "comparison":
        return {
            "onerilen_cevap": item.gold_answer,
            "puanlama_maddeleri": _numbered(item.rubric or []),
        }
    return {"onerilen_cevap": item.gold_answer}


def _write_kit(path: Path, rater: str, rows: Sequence[tuple[int, RouteItem]]) -> None:
    workbook = Workbook()
    guide = workbook.active
    assert guide is not None
    guide.title = "Yönerge"
    guide.column_dimensions["A"].width = 110
    for line in (f"Değerlendirici: {rater}", *KIT_GUIDE):
        guide.append([line])
        guide.cell(guide.max_row, 1).alignment = Alignment(wrap_text=True, vertical="top")

    for package, title in KIT_TABS.items():
        mine = [(sira, item) for sira, item in rows if item.package == package]
        if not mine:
            continue
        sheet = workbook.create_sheet(title)
        entry = "cevabiniz" if package in ANSWER_PACKAGES else "karar"
        sheet.append(["sira", "soru", *_proposal(mine[0][1]), entry, "not"])
        for sira, item in mine:
            sheet.append([sira, item.prompt, *_proposal(item).values()])
        for column, cells in enumerate(sheet.iter_cols(max_col=sheet.max_column), start=1):
            header = str(cells[0].value)
            cells[0].font = Font(bold=True)
            sheet.column_dimensions[get_column_letter(column)].width = KIT_WIDTHS.get(header, 40)
            for cell in cells[1:]:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        sheet.freeze_panes = "A2"
        if package in ANSWER_PACKAGES:
            continue
        choices = DataValidation(
            type="list",
            formula1='"' + ",".join(REVIEW_LABELS) + '"',
            allow_blank=True,
            showErrorMessage=True,
            errorTitle="Geçersiz karar",
            error="Listeden seçin: " + ", ".join(REVIEW_LABELS),
        )
        sheet.add_data_validation(choices)
        letter = get_column_letter(sheet.max_column - 1)
        choices.add(f"{letter}2:{letter}{sheet.max_row}")
    workbook.save(path)


def export_blind(
    items: Sequence[RouteItem],
    *,
    out_dir: Path,
    n: int = 200,
    listed: Sequence[str] = (),
    seed: int = 42,
    raters: Sequence[str] = ("D1", "D2"),
    input_sha256: str = "",
) -> Path:
    """Write one gold-check workbook per rater and the key that joins them again.

    Questions in `listed` replace the random share of their package; the other packages fill the
    kit up to `n` with a random sample spread over their components.
    """
    by_id = {it.item_id: it for it in items}
    if unknown := [item_id for item_id in listed if item_id not in by_id]:
        msg = f"Listed questions are not in the dataset: {unknown[:5]}"
        raise ValueError(msg)
    chosen = [by_id[item_id] for item_id in dict.fromkeys(listed)]
    covered = {it.package for it in chosen}
    if n > len(chosen):
        others = [it for it in items if it.package not in covered]
        chosen += sample_stratified_items(others, n - len(chosen), seed=seed)
    random.Random(seed + 101).shuffle(chosen)
    order = list(KIT_TABS)
    chosen.sort(key=lambda it: order.index(it.package))
    rows = list(enumerate(chosen, start=1))

    out_dir.mkdir(parents=True, exist_ok=True)
    for rater in raters:
        _write_kit(out_dir / f"altin_kontrol_{rater}.xlsx", rater, rows)
    key_path = out_dir / "blind_key.jsonl"
    with key_path.open("w", encoding="utf-8", newline="\n") as fh:
        for sira, item in rows:
            record = {
                "sira": sira,
                "item_id": item.item_id,
                "package": item.package,
                "sample": "listed" if item.package in covered else "random",
                "template_id": item.template_id,
                "source_group_id": item.source_group_id,
                "difficulty": item.difficulty,
                "gold_answer": item.gold_answer,
                "options": numbered_options_from_prompt(item.prompt),
                "input_sha256": input_sha256,
            }
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return key_path


class Rating(NamedTuple):
    """One rater's view of one gold: the derived verdict, what was typed and the note."""

    verdict: str
    answer: str
    note: str


def _verdict(value: Any, row: dict[str, Any]) -> tuple[str, str]:
    """Return `(verdict, answer)` for a typed cell; raise ValueError when it is unreadable."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    package, gold = row["package"], row["gold_answer"]
    if package == "numeric":
        number = value if isinstance(value, (int, float)) else parse_turkish_number(text)
        if number is None:
            msg = f"{text!r} is not a number"
            raise ValueError(msg)
        return ("dogru" if numeric_tolerance_score(number, gold) else "hatali"), text
    if package == "classification":
        options = row["options"]
        for option in options:
            if exact_label_score(text, option, options=options):
                return ("dogru" if exact_label_score(option, gold) else "hatali"), option
        msg = f"{text!r} is not one of the {len(options)} options"
        raise ValueError(msg)
    if text.lower() not in REVIEW_LABELS:
        msg = f"{text!r} is not one of {REVIEW_LABELS}"
        raise ValueError(msg)
    return text.lower(), text.lower()


def _read_ratings(path: Path, key: dict[int, dict[str, Any]]) -> dict[int, Rating]:
    """Read one returned workbook; rows left without an answer and a note were not reached."""
    ratings: dict[int, Rating] = {}
    seen: set[int] = set()
    workbook = load_workbook(path, data_only=True, read_only=True)
    try:
        for sheet in workbook.worksheets:
            header, *body = list(sheet.iter_rows(values_only=True)) or [()]
            if "sira" not in header:
                continue
            entry = "cevabiniz" if "cevabiniz" in header else "karar"
            for cells in body:
                row = dict(zip(header, cells, strict=False))
                if not any(cells):
                    continue
                typed = row["sira"]
                sira = int(typed) if isinstance(typed, (int, float)) else 0
                if sira not in key or sira in seen:
                    msg = f"{path.name}, {sheet.title}: unknown or repeated sira {typed}"
                    raise ValueError(msg)
                seen.add(sira)
                value, note = row.get(entry), str(row.get("not") or "").strip()
                if value is None or not str(value).strip():
                    if note:
                        ratings[sira] = Rating("belirsiz", "", note)
                    continue
                try:
                    verdict, answer = _verdict(value, key[sira])
                except ValueError as exc:
                    msg = f"{path.name}, {sheet.title}, sira {sira}: {exc}"
                    raise ValueError(msg) from exc
                ratings[sira] = Rating(verdict, answer, note)
    finally:
        workbook.close()
    return ratings


def _rounded_kappa(first: Sequence[str], second: Sequence[str]) -> float | None:
    kappa = cohen_kappa(first, second)
    return None if kappa is None else round(kappa, 4)


def _agreement(pairs: Sequence[tuple[Rating, Rating]]) -> dict[str, Any]:
    first, second = [a.verdict for a, _ in pairs], [b.verdict for _, b in pairs]
    both = list(zip(first, second, strict=True))
    rejected, confirmed = both.count(("hatali", "hatali")), both.count(("dogru", "dogru"))
    return {
        "n_both": len(both),
        "observed_agreement": round(sum(a == b for a, b in both) / len(both), 4),
        "cohen_kappa": _rounded_kappa(first, second),
        "rejected_by_both": rejected,
        "rejected_by_both_ci95_pct": wilson_ci(rejected, len(both)),
        "not_confirmed": len(both) - confirmed,
        "not_confirmed_ci95_pct": wilson_ci(len(both) - confirmed, len(both)),
    }


def score_kappa(
    *,
    key_path: Path,
    rater_a_path: Path,
    rater_b_path: Path,
    threshold: float = KAPPA_THRESHOLD,
) -> dict[str, Any]:
    """Compare two returned kits: agreement, error-rate bounds and the questions to settle.

    Only questions both raters dealt with count. `rejected_by_both` is the lower and
    `not_confirmed` the upper bound of the number of wrong golds before settling.
    """
    lines = key_path.read_text(encoding="utf-8").splitlines()
    key = {int(row["sira"]): row for row in map(json.loads, lines)}
    first, second = (_read_ratings(path, key) for path in (rater_a_path, rater_b_path))
    shared = sorted(first.keys() & second.keys())
    if not shared:
        msg = f"{rater_a_path.name} and {rater_b_path.name} share no question"
        raise ValueError(msg)

    per_package: dict[str, dict[str, Any]] = {}
    for package in KIT_TABS:
        mine = [sira for sira in shared if key[sira]["package"] == package]
        if not mine:
            continue
        pairs = [(first[sira], second[sira]) for sira in mine]
        rows = [row for row in key.values() if row["package"] == package]
        summary = {"sample": rows[0]["sample"], "n_questions": len(rows), **_agreement(pairs)}
        if package == "classification":
            summary["option_kappa"] = _rounded_kappa(
                [a.answer for a, _ in pairs], [b.answer for _, b in pairs]
            )
        per_package[package] = summary

    overall = _agreement([(first[sira], second[sira]) for sira in shared])
    kappa = overall["cohen_kappa"]
    return {
        "threshold": threshold,
        "passed": kappa is not None and kappa >= threshold,
        "n_questions": len(key),
        **{name: overall[name] for name in ("n_both", "observed_agreement", "cohen_kappa")},
        "per_package": per_package,
        "to_settle": [
            {
                "sira": sira,
                "item_id": key[sira]["item_id"],
                "package": key[sira]["package"],
                "gold_answer": key[sira]["gold_answer"],
                "verdicts": [first[sira].verdict, second[sira].verdict],
                "answers": [first[sira].answer, second[sira].answer],
                "notes": [first[sira].note, second[sira].note],
            }
            for sira in shared
            if {first[sira].verdict, second[sira].verdict} != {"dogru"}
        ],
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

    p_blind = subparsers.add_parser("export-blind", help="Export the gold-check workbooks.")
    p_blind.add_argument("--input", type=Path, required=True)
    p_blind.add_argument("--out-dir", type=Path, required=True)
    p_blind.add_argument("--n", type=int, default=200)
    p_blind.add_argument(
        "--ids",
        type=Path,
        help="Text file of item ids that replace the random sample of their package",
    )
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
    p_cal.add_argument("--input", type=Path, required=True)
    p_cal.add_argument("--out-dir", type=Path, required=True)
    p_cal.add_argument("--n", type=int, default=100)
    p_cal.add_argument("--seed", type=int, default=42)

    args = parser.parse_args(argv)
    if args.command == "export-blind":
        key_path = export_blind(
            load_route_items(args.input),
            out_dir=args.out_dir,
            n=args.n,
            listed=args.ids.read_text(encoding="utf-8").split() if args.ids else (),
            seed=args.seed,
            raters=args.raters,
            input_sha256=_sha256_file(args.input),
        )
        logger.info("exported gold-check kit (%d questions) -> %s", args.n, key_path)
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
            "kappa=%s threshold=%.2f shared=%d to_settle=%d",
            report["cohen_kappa"],
            args.threshold,
            report["n_both"],
            len(report["to_settle"]),
        )
        return 0 if report["passed"] else 1

    items = load_route_items(args.input)
    cal_key = export_judge_cal(items, out_dir=args.out_dir, n=args.n, seed=args.seed)
    logger.info("exported ADR-010 judge calibration pack (%d items) -> %s", args.n, cal_key)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
