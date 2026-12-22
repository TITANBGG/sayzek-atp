"""Audit the numeric golds of the train/validation split and write a corrected copy.

`build` compares every stored numeric gold with the second solution in
`scripts.numeric_gold_solutions`. It writes one audit record per question and a new dataset; the
source file stays as it is. A gold is replaced when the question has one answer and the gold is
not it. If the right value depends on how the question is read, `DECISIONS` says whether the gold
follows one reading or the question leaves the dataset. A wrong gold that no documented defect in
`DEFECTS` explains stops the build.

`labels` rebuilds `oracle_labels.jsonl` for the new golds from the stored train/validation
responses. It calls no model, reads no test data, and stops if the old golds do not reproduce the
official labels.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.scoring import numeric_tolerance_score
from sayzek.scoring.oracle import UNSOLVABLE, is_sufficient, oracle_label, threshold_for_scorer
from sayzek.sim.b0_b1 import RouteItem, load_route_items
from sayzek.sim.routebench import format_gold_number

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.numeric_gold_solutions import (  # noqa: E402
    Solver,
    down,
    excess,
    less,
    more,
    nearest,
    other_readings,
    question_numbers,
    share,
    solve,
    up,
    variant_key,
)

logger = logging.getLogger(__name__)

_DATA = Path("data/routebench")
_ID_PREFIX = "rb1-num-"

Status = Literal[
    "verified",  # the stored gold is right
    "corrected",  # the stored gold was wrong and the question has one answer
    "decided",  # the question allows several answers; the gold follows a decision
    "excluded",  # the question has no single answer; it is not in the new dataset
]
Cause = Literal[
    "unit_error",  # distance used where a duration is needed
    "other_question",  # the formula answers a different question
    "irrelevant_number",  # a number that does not matter changes the result
    "wrong_base",  # a percentage is applied to the wrong quantity
    "wrong_sign",
    "parameter_assumption",  # correct only for some of the sampled numbers
    "rounding_up",  # "how many are needed" without a round-up function
    "unstated_rounding",  # rounded although the question does not ask for it
]


class NumericGoldRecord(BaseModel):
    """Audit result of one numeric question."""

    item_id: str
    status: Status
    old_gold: str
    new_gold: str | None  # None for excluded questions
    solution: str
    other_readings: dict[str, str]
    decision: str | None = None  # key in DECISIONS
    cause: Cause | None = None
    note: str | None = None


@dataclass(frozen=True)
class Defect:
    """Why the formula of a template variant is wrong, and a formula that repeats the error.

    `faulty` reproduces every stored gold of the variant, so the described error is the actual one.
    """

    cause: Cause
    reason: str
    faulty: Solver


@dataclass(frozen=True)
class Decision:
    """How the items whose answer depends on the reading are treated.

    `use_solution` makes the solution the gold; otherwise the items leave the dataset.
    """

    items: tuple[str, ...]
    question: str
    use_solution: bool


def _one_decimal(value: Fraction) -> Fraction:
    return Fraction(str(round(float(value), 1)))


def _full_price_after_discount(
    full: Fraction, reduced: Fraction, cut: Fraction, total: Fraction
) -> Fraction:
    """`paid_months` without the check that the discounted months end before the contract."""
    return full + reduced * less(cut) + (total - full - reduced)


def _lines_needed(
    units: Fraction,
    minutes: Fraction,
    hours: Fraction,
    pause: Fraction,
    upkeep: Fraction,
    days: Fraction,
    cap: Fraction | None = None,
) -> Fraction:
    return nearest(units * minutes / (days * (hours * 60 - (hours - 1) * pause - upkeep)))


def _days_with_extra_session(
    people: Fraction,
    hours: Fraction,
    minutes: Fraction,
    cap: Fraction,
    pause: Fraction,
    daily: Fraction,
) -> Fraction:
    sessions = up(people / cap) * (down(hours * 60 / minutes) + 1)
    return up((sessions * (minutes + pause) - pause) / (daily * 60))


def _cancelled_vehicles(
    target: Fraction, cars: Fraction, rate: Fraction, hours: Fraction, pause: Fraction
) -> Fraction:
    per_car = rate * hours * (1 - pause / 60)
    return excess(down((target + cars * per_car - 1) / per_car) - cars)


def _double_counted_jobs(
    regions: Fraction,
    teams: Fraction,
    jobs: Fraction,
    price: Fraction,
    t1: Fraction,
    d1: Fraction,
    t2: Fraction,
    d2: Fraction,
    tax: Fraction,
) -> Fraction:
    count = regions * teams * jobs
    cost = min(count, t1) + excess(min(count, t2) - t1) * less(d1) + excess(count - t2) * less(d2)
    return cost * price * more(tax)


DEFECTS: dict[str, Defect] = {
    "014h": Defect(
        "rounding_up",
        "Program süresi oturum süresine tam bölününce formül her gruba fazladan bir oturum "
        "ekliyor (8 yerine 9).",
        _days_with_extra_session,
    ),
    "016m": Defect(
        "wrong_sign",
        "Formül azalışı pozitif yazıyor; soru azalışın negatif yazılmasını istiyor.",
        lambda kwh, price, lower, dearer: (1 - less(lower) * more(dearer)) * 100,
    ),
    "018m": Defect(
        "other_question",
        "Formül günlük ürün sayısını değil, gereken üretim hattı sayısını hesaplıyor.",
        _lines_needed,
    ),
    "018h": Defect(
        "other_question",
        "Formül günlük ürün sayısını değil, gereken üretim hattı sayısını hesaplıyor.",
        _lines_needed,
    ),
    "022e": Defect(
        "unstated_rounding",
        "Formül sonucu bir ondalığa yuvarlıyor; soru yuvarlama istemiyor.",
        lambda kg, capacity: _one_decimal(kg / capacity * 100),
    ),
    "022h": Defect(
        "unstated_rounding",
        "Formül sonucu bir ondalığa yuvarlıyor; soru yuvarlama istemiyor.",
        lambda kg, shifts, hours, pause, rate, workers: _one_decimal(
            abs(kg / (rate * workers) - shifts * (hours - pause / 60))
        ),
    ),
    "033e": Defect(
        "parameter_assumption",
        "İndirimli aylar sözleşme süresini aşıyor; formül kalan ay sayısını negatif alıyor.",
        lambda fee, full, reduced, cut, total: (
            fee * _full_price_after_discount(full, reduced, cut, total)
        ),
    ),
    "033h": Defect(
        "parameter_assumption",
        "İndirimli aylar sözleşme süresini aşıyor; formül kalan ay sayısını negatif alıyor.",
        lambda price, pallets, full, reduced, cut, fixed, vat, total, digits: (
            (
                price * pallets * _full_price_after_discount(full, reduced, cut, total)
                + fixed * total
            )
            * more(vat)
        ),
    ),
    "034h": Defect(
        "unstated_rounding",
        "Formül yol süresini ara adımda tam dakikaya yuvarlayıp sefer sayısıyla çarpıyor.",
        lambda cars, trips, km, kmh, pause, delay: trips * (nearest(km / kmh * 60) + pause + delay),
    ),
    "039m": Defect(
        "wrong_base",
        "Formül iade oranını fire veren ürünlere değil, sağlam ürünlere uyguluyor.",
        lambda rate, hours, loss, returned: rate * hours * less(loss) * less(returned),
    ),
    "039h": Defect(
        "wrong_base",
        "Formül iade ve yeniden işleme oranlarını fireye değil, sağlam ürünlere uyguluyor.",
        lambda rate, hours, loss, returned, reworked: (
            rate * hours * less(loss) * less(returned) * more(reworked)
        ),
    ),
    "042h": Defect(
        "irrelevant_number",
        "Vardiya başına miktar günlük toplamdan bellidir; formül onu ayrıca mola payı kadar "
        "azaltıyor.",
        lambda crates, kg, shifts, pause, length: nearest(
            crates * kg / shifts * (length - pause) / length
        ),
    ),
    "050h": Defect(
        "rounding_up",
        "Yukarı yuvarlama hilesinde mevcut araçlar sadeleşiyor; sonuç ek araç değil, yaklaşık "
        "toplam araç sayısı oluyor.",
        _cancelled_vehicles,
    ),
    "057h": Defect(
        "wrong_base",
        "Formül indirimi ek siparişin tutarına değil, modül adedine uyguluyor.",
        lambda budget, loss, offcut, price, ordered, cut: (
            down(budget * less(loss + offcut) / price) + ordered * less(cut)
        ),
    ),
    "065h": Defect(
        "parameter_assumption",
        "İkinci eşik (300) birinciden (350) küçük; formül aradaki 50 işlemi iki kez sayıyor.",
        _double_counted_jobs,
    ),
    "066m": Defect(
        "irrelevant_number",
        "Soru mola bitiminden sonrasını soruyor; formül mola günlerini de ekliyor.",
        lambda kg, days, daily, pause: (kg - days * daily) / daily + pause,
    ),
    "066h": Defect(
        "irrelevant_number",
        "Soru mola bitiminden sonrasını soruyor; formül mola günlerini de ekliyor.",
        lambda kg, days, before, pause, after: (kg - days * before) / after + pause,
    ),
    "067h": Defect(
        "parameter_assumption",
        "Tüketim sınırın altında; formül negatif aşımdan negatif ceza üretiyor.",
        lambda peak_price, price, limit, fine, peak, normal, limit_again: (
            peak * peak_price
            + normal * price
            + (peak + normal - limit) * (peak_price + price) / 2 * share(fine)
        ),
    ),
    "078m": Defect(
        "other_question",
        "Formül gereken günlük kapasiteyi değil, planlanan hıza göre artışı veriyor.",
        lambda units, rate, lost_days, planned_days: units / (planned_days - lost_days) - rate,
    ),
    "080e": Defect(
        "rounding_up",
        "Formül raf sayısını aşağı yuvarlıyor; artan ürünler için bir raf daha gerekir.",
        lambda units, set_aside, per_rack: down(units * less(set_aside) / per_rack),
    ),
    "082e": Defect(
        "unit_error",
        "Formül süre yerine gidilen yolu (km) 60 ile çarpıyor.",
        lambda kmh, hours, pause: kmh * hours * 60 + pause,
    ),
    "082m": Defect(
        "unit_error",
        "Formül süre yerine gidilen yolu (km) 60 ile çarpıyor. 'Kaç dakika yol almıştır' molayı "
        "dışarıda bırakır.",
        lambda v1, h1, v2, h2, pause: (v1 * h1 + v2 * h2) * 60 + pause,
    ),
    "082h": Defect(
        "unit_error",
        "Formül süre yerine gidilen yolu (km) 60 ile çarpıyor.",
        lambda v1, h1, v2, h2, v3, h3, pause: (
            (v1 * h1 + v2 * h2 + v3 * h3) * 60 + (h1 + h2 + h3) * pause
        ),
    ),
}

# Keys are the decision numbers in docs/proje-sahibi/20-sayisal-altin-kararlari.md. The owner
# reported the file as filled in, but no copy with marks was found. The options recommended there
# are applied (2026-12-23); to change one, edit it here and run `build` and `labels` again.
DECISIONS: dict[str, Decision] = {
    "20.1": Decision(
        ("018-01", "082-06", "082-07", "082-08"),
        "'Her saat başında mola' çalışma saati kadar mola mı, bir eksiği mi?",
        use_solution=True,
    ),
    "20.2": Decision(
        ("024-06", "024-07"),
        "'Kaç fazladır' sorusunda sayı daha azsa cevap negatif mi, farkın büyüklüğü mü?",
        use_solution=True,
    ),
    "20.3": Decision(
        ("039-03", "039-04", "039-05"),
        "İadeler net çıktıdan ayrıca mı düşülür, fire içinde zaten düşülmüş müdür?",
        use_solution=True,
    ),
    "20.4": Decision(
        ("051-06", "051-07", "051-08"),
        "İki günde iki ayrı parti mi var, tek parti iki kez mi fire veriyor?",
        use_solution=True,
    ),
    "20.5": Decision(
        ("066-03", "066-04"),
        "Kesirli gün mü yazılır, yukarı yuvarlanmış tam gün mü?",
        use_solution=True,
    ),
    "20.6": Decision(
        ("080-06", "080-07", "080-08"),
        "Yarım dolan raf gereken raflara sayılır mı?",
        use_solution=True,
    ),
    "20.7": Decision(
        ("066-06", "066-07", "066-08"),
        "Soru 'tüm değerler tam sayıdır' diyor ama sonuç kesirli; soru çıkarılsın mı?",
        use_solution=False,
    ),
    "20.8": Decision(
        ("014-05", "014-07", "014-08"),
        "Oturum molaları günlük eğitim sınırına dahil mi?",
        use_solution=False,
    ),
    "20.9": Decision(
        ("049-06", "049-07", "049-08"),
        "Kademe yüzdeleri neyin yüzdesi? Soru bunu söylemiyor.",
        use_solution=False,
    ),
    "20.10": Decision(
        ("057-06", "057-07", "057-08"),
        "Ek sipariş kalan bütçeden mi ödeniyor, bütçe dışından mı?",
        use_solution=False,
    ),
    "20.11": Decision(
        ("062-05",),
        "45 dakikada bir mola, toplam süreye göre mi çalışılan süreye göre mi sayılır?",
        use_solution=False,
    ),
    "20.12": Decision(
        ("067-07", "067-08"),
        "Aşım cezası hangi birim fiyat üzerinden? Soru bunu söylemiyor.",
        use_solution=False,
    ),
    "20.13": Decision(
        ("073-06", "073-07", "073-08"),
        "İndirim eşiği siparişin tamamına mı, her ürün türüne ayrı mı?",
        use_solution=False,
    ),
}
_DECISION_BY_ITEM = {item: key for key, decision in DECISIONS.items() for item in decision.items}

# The percentage gives a half work (212.5, 237.5); the stored gold keeps the whole number.
_WHOLE_COUNTS = {"008-01", "008-05"}
_WHOLE_COUNT_NOTE = "Yarım eser olamaz; altındaki tam sayı korundu, fark ±%1 toleransın içinde."


# --- Audit and corrected copy ------------------------------------------------------


def _text(value: Fraction) -> str:
    """`value` written like the stored golds."""
    return format_gold_number(float(value))


def _audit_item(item: RouteItem) -> NumericGoldRecord:
    gold = item.gold_answer
    solution = _text(solve(item))
    readings = {name: _text(value) for name, value in other_readings(item).items()}
    record = NumericGoldRecord(
        item_id=item.item_id,
        status="verified",
        old_gold=gold,
        new_gold=gold,
        solution=solution,
        other_readings={name: value for name, value in readings.items() if value != solution},
    )
    short_id = item.item_id.removeprefix(_ID_PREFIX)
    key = _DECISION_BY_ITEM.get(short_id)
    if key is None and gold == solution:
        return record
    if short_id in _WHOLE_COUNTS and gold == _text(down(solve(item))):
        return record.model_copy(update={"note": _WHOLE_COUNT_NOTE})

    update: dict[str, Any] = {"status": "corrected", "new_gold": solution}
    notes = []
    if gold not in {solution, *readings.values()} or key is None:
        defect = DEFECTS.get(variant_key(item))
        if defect is None or gold != _text(defect.faulty(*question_numbers(item.prompt))):
            msg = f"{item.item_id}: gold {gold}, solution {solution}; document it in DEFECTS"
            raise ValueError(msg)
        update["cause"] = defect.cause
        notes.append(defect.reason)
    if key is not None:
        decision = DECISIONS[key]
        update["status"] = "decided" if decision.use_solution else "excluded"
        update["new_gold"] = solution if decision.use_solution else None
        update["decision"] = key
        notes.append(f"Karar {key}: {decision.question}")
    return record.model_copy(update=update | {"note": " ".join(notes)})


def audit_numeric_golds(items: Iterable[RouteItem]) -> list[NumericGoldRecord]:
    """Audit the numeric items in order; raise on a mismatch that is not documented."""
    return [_audit_item(item) for item in items if item.scorer_type == "numeric"]


def build(src: Path, dst: Path, audit_out: Path) -> list[NumericGoldRecord]:
    """Write the audit records and a copy of `src` with the new golds, without excluded items."""
    if src.resolve() in {dst.resolve(), audit_out.resolve()}:
        msg = f"Refusing to overwrite the source dataset {src}"
        raise ValueError(msg)
    items = load_route_items(src)
    records = audit_numeric_golds(items)
    new_golds = {record.item_id: record.new_gold for record in records}
    fixed = [
        item.model_copy(update={"gold_answer": gold})
        for item in items
        if (gold := new_golds.get(item.item_id, item.gold_answer)) is not None
    ]
    dst.write_bytes("".join(it.model_dump_json() + "\n" for it in fixed).encode("utf-8"))
    audit_out.write_bytes("".join(r.model_dump_json() + "\n" for r in records).encode("utf-8"))
    return records


# --- New oracle labels --------------------------------------------------------------


def _label(gold: str, answers: Mapping[str, Sequence[str]]) -> dict[str, Any]:
    """The fields of an `oracle_labels.jsonl` row that depend on the gold."""
    threshold = threshold_for_scorer("numeric")
    scores = {
        tier: [numeric_tolerance_score(answer, gold) for answer in answers[tier]]
        for tier in DEFAULT_TIER_ORDER
    }
    sufficient = {
        tier: is_sufficient(values, correct_threshold=threshold) for tier, values in scores.items()
    }
    label = oracle_label(sufficient, DEFAULT_TIER_ORDER)
    return {
        "oracle_label": label.label,
        "non_monotonic": label.non_monotonic,
        "sufficient_by_tier": sufficient,
        "repeat_scores_by_tier": scores,
    }


def _summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    counts = Counter(row["oracle_label"] for row in rows)
    scores = {
        tier: [score for row in rows for score in row["repeat_scores_by_tier"][tier]]
        for tier in DEFAULT_TIER_ORDER
    }
    return {
        "n": len(rows),
        "labels": {label: counts[label] for label in (*DEFAULT_TIER_ORDER, UNSOLVABLE)},
        "mean_score": {
            tier: sum(values) / len(values) if values else None for tier, values in scores.items()
        },
    }


def _views(changes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    undecided = [change for change in changes if change["record"].decision is None]
    return {
        "before": _summary([change["before"] for change in changes]),
        "after": _summary([change["after"] for change in changes if change["after"]]),
        "undecided_before": _summary([change["before"] for change in undecided]),
        "undecided_after": _summary([change["after"] for change in undecided]),
    }


def relabel(
    records: Sequence[NumericGoldRecord],
    outputs: Iterable[Mapping[str, Any]],
    official: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return the official label rows under the new golds and a summary of what changed.

    `outputs` are release rows (train/validation responses), `official` the rows of
    `oracle_labels.jsonl`. Rows of excluded questions are left out. Raises if the responses are
    not the labeled ones or if the old golds do not reproduce the official row.
    """
    by_item: dict[str, dict[str, list[Mapping[str, Any]]]] = {}
    for row in outputs:
        by_item.setdefault(str(row["item_id"]), {}).setdefault(str(row["tier"]), []).append(row)
    official_by_id = {str(row["item_id"]): row for row in official}

    changes: dict[str, dict[str, Any]] = {}
    for record in records:
        expected = official_by_id[record.item_id]
        answers: dict[str, list[str]] = {}
        split = ""
        for tier in DEFAULT_TIER_ORDER:
            repeats = sorted(by_item[record.item_id][tier], key=lambda r: int(r["repeat_idx"]))
            if [r["content_hash"] for r in repeats] != expected["content_hashes_by_tier"][tier]:
                msg = f"content hash mismatch for {record.item_id}/{tier}: not the labeled outputs"
                raise ValueError(msg)
            answers[tier] = [str(r["response_text"] or "") for r in repeats]
            split = str(repeats[0]["split"])
        before = _label(record.old_gold, answers)
        if any(expected[field] != value for field, value in before.items()):
            msg = f"official label not reproduced for {record.item_id}: {before}"
            raise ValueError(msg)
        after = None if record.new_gold is None else _label(record.new_gold, answers)
        changes[record.item_id] = {
            "record": record,
            "split": split,
            "before": before,
            "after": after,
        }

    rows = []
    for row in official:
        change = changes.get(str(row["item_id"]))
        if change is None:
            rows.append(dict(row))
        elif change["after"] is not None:
            rows.append(dict(row) | change["after"])

    kept = [change for change in changes.values() if change["after"] is not None]
    moved = [c for c in kept if c["before"]["oracle_label"] != c["after"]["oracle_label"]]
    effect = {
        "views": {
            "all": _views(list(changes.values())),
            **{
                name: _views([change for change in changes.values() if change["split"] == name])
                for name in ("train", "validation")
            },
        },
        "transitions": dict(
            sorted(
                Counter(
                    f"{c['before']['oracle_label']} -> {c['after']['oracle_label']}" for c in moved
                ).items()
            )
        ),
        "excluded_old_labels": dict(
            Counter(
                change["before"]["oracle_label"]
                for change in changes.values()
                if change["after"] is None
            )
        ),
        "changed_labels": [
            {
                "item_id": change["record"].item_id,
                "split": change["split"],
                "old_gold": change["record"].old_gold,
                "new_gold": change["record"].new_gold,
                "before": change["before"]["oracle_label"],
                "after": change["after"]["oracle_label"],
            }
            for change in moved
        ],
    }
    return rows, effect


# --- Command line ------------------------------------------------------------------


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def cmd_build(args: argparse.Namespace) -> None:
    """Write the corrected dataset and the audit records."""
    records = build(args.src, args.dst, args.audit_out)
    counts = Counter(record.status for record in records)
    logger.info("Audited %d numeric golds: %s", len(records), dict(counts))
    logger.info("Wrote %s and %s", args.dst, args.audit_out)


def cmd_labels(args: argparse.Namespace) -> None:
    """Write `oracle_labels.jsonl` and `label_effect.json` into a new directory."""
    if args.out_dir.exists():
        msg = f"Output directory already exists: {args.out_dir}"
        raise ValueError(msg)
    records = [NumericGoldRecord.model_validate(row) for row in _read_jsonl(args.audit)]
    outputs = [
        row
        for name in ("train.jsonl", "validation.jsonl")
        for row in _read_jsonl(args.outputs_dir / name)
    ]
    rows, effect = relabel(records, outputs, _read_jsonl(args.labels))
    args.out_dir.mkdir(parents=True)
    (args.out_dir / "oracle_labels.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
        newline="\n",
    )
    (args.out_dir / "label_effect.json").write_text(
        json.dumps(effect, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    logger.info("Label changes: %s", effect["transitions"])
    logger.info("Wrote %d labels to %s", len(rows), args.out_dir)


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)

    fix = commands.add_parser("build", help="Write the audit records and the corrected dataset.")
    fix.add_argument("--src", type=Path, default=_DATA / "train_val_1768_v1_draft4.jsonl")
    fix.add_argument("--dst", type=Path, default=_DATA / "train_val_1750_v1_draft4_numfix2.jsonl")
    fix.add_argument(
        "--audit-out", type=Path, default=_DATA / "numeric_gold_audit_v1_draft4_numfix2.jsonl"
    )
    fix.set_defaults(run=cmd_build)

    labels = commands.add_parser("labels", help="Rebuild oracle_labels.jsonl for the new golds.")
    labels.add_argument(
        "--audit", type=Path, default=_DATA / "numeric_gold_audit_v1_draft4_numfix2.jsonl"
    )
    labels.add_argument("--labels", type=Path, required=True, help="Official oracle_labels.jsonl.")
    labels.add_argument(
        "--outputs-dir", type=Path, required=True, help="Release outputs/ dir (train+validation)."
    )
    labels.add_argument("--out-dir", type=Path, required=True, help="New output directory.")
    labels.set_defaults(run=cmd_labels)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    try:
        args.run(args)
    except (FileNotFoundError, KeyError, ValueError) as exc:
        logger.error("Numeric gold audit failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
