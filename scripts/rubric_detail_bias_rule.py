"""Kart N2: deterministic rubric-weight rule, blind 60-item train export, and precision/recall."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import random
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from sayzek.sim import RouteItem, split_route_items
from sayzek.sim.b0_b1 import load_route_items
from sayzek.stats.agreement import cohen_kappa

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.audit_comparison_rubric import (  # noqa: E402
    _ENTITY_PATTERNS,
    _GENERIC_LOCATION_WORDS,
    _LABEL_NUMBER_RE,
    _NUMBER_RE,
    normalize_turkish_lower,
)
from scripts.export_comparison_labeling_sheet import (  # noqa: E402
    format_rubric_items,
    split_prompt_sources_and_question,
)

logger = logging.getLogger(__name__)

DEFAULT_DATASET = Path("data/routebench/v1_draft3.jsonl")
DEFAULT_SHEET_OUT = Path(
    "docs/reports/olcumler/2026-12-07-comparison-rubrik-ayrinti-odulu/n2_kor_etiketleme_sayfasi.csv"
)
DEFAULT_KEY_OUT = Path("runs/kart_n2_rubric_rule_key.csv")

_KAYNAK_REF_RE = re.compile(r"\bkaynak\s+[1-9]\b", re.IGNORECASE)
_GUIDE_CONFIRM_RE = re.compile(
    r"\bkılavuz\w*\b.*\b(?:doğrula|teyit\s+et|ifade\s+ed)\w*"
    r"|\b(?:doğrula|teyit\s+et)\w*.*\bkılavuz\w*\b",
    re.IGNORECASE,
)
_OPEN_EXPLAIN_RE = re.compile(
    r"\b(?:gerekçelendir|değerlendir|açıkla|karşılaştır)\w*",
    re.IGNORECASE,
)
_SINGLE_WINNER_RE = re.compile(
    r"(?:\bhangis?\w*\b.*\b(?:en\s+(?:kısa|uzun|düşük|yüksek|erken|geç|büyük|küçük|hızlı|"
    r"yavaş|ucuz|pahalı|ağır|hafif|geniş|dar|sıkı|esnek)|belirtilmiştir|vardır|geçerlidir|"
    r"sorulmaktadır|uygundur|avantajlıdır|tercih|sunmuştur|sunmaktadır|sağlar|verir)\w*"
    r"|\ben\s+(?:kısa|uzun|düşük|yüksek|erken|geç|büyük|küçük|hızlı|yavaş|ucuz|pahalı|ağır|"
    r"hafif|geniş|dar|sıkı|esnek)\b.*\bhangis?\w*\b"
    r"|\bhangi\s+\w+(?:\s+\w+){0,3}\s+(?:en\s+|belirtilmiştir|vardır|geçerlidir|zorunluluğu)\w*)",
    re.IGNORECASE,
)
_SOURCE_Q_RE = re.compile(r"\bkayna[kğ]\w*", re.IGNORECASE)
_COMPARE_Q_RE = re.compile(r"\b(?:karşılaştır|kıyasla)\w*", re.IGNORECASE)
_DIFF_Q_RE = re.compile(r"\b(?:fark|artış|azalış|değişim)\w*", re.IGNORECASE)
_DIFF_RUBRIC_RE = re.compile(r"\barasındaki\s+fark\w*", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(20\d{2})\b")
_QUARTER_RE = re.compile(
    r"\b(?:birinci|ikinci|üçüncü|dördüncü|1\.|2\.|3\.|4\.)\s*çeyrek\w*",
    re.IGNORECASE,
)
_PERIOD_CONFIRM_RE = re.compile(
    r"\b(?:dönem\w*|yıl\w*|çeyre\w*)\b.*\b(?:belirt|doğrula|ifade|geç|vurgula)\w*"
    r"|\b(?:belirt|doğrula|ifade|geç|vurgula)\w*.*\b(?:dönem\w*|yıl\w*|çeyre\w*)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RubricWeightEvaluation:
    """Per-item rubric-weight assignment under the Kart N §3 detail-bias rule."""

    item_id: str
    difficulty: str
    rubric_weights: tuple[int, ...]
    flagged: bool
    fallback_last_kept: bool
    criteria_reasons: tuple[tuple[str, ...], ...]
    rules_triggered: tuple[str, ...]


class BlindSheetExportSummary(BaseModel):
    """Aggregate summary of a Kart N2 stratified 60-item train-only blind export."""

    total_train_comparison: int
    total_train_flagged: int
    total_train_unflagged: int
    total_exported: int
    flagged_exported: int
    unflagged_exported: int
    owner_overlap_count: int
    flagged_by_difficulty: dict[str, int] = Field(default_factory=dict)
    unflagged_by_difficulty: dict[str, int] = Field(default_factory=dict)
    sheet_path: Path
    key_path: Path


class N2StratumMetrics(BaseModel):
    """Precision/recall metrics within a difficulty or rule subset."""

    n: int
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float | None = None
    recall: float | None = None


class N2EvaluationReport(BaseModel):
    """Precision, recall, F1, accuracy, and optional owner inter-rater agreement."""

    n_total: int
    predicted_positive: int
    actual_positive: int
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float
    recall: float
    f1: float
    accuracy: float
    by_difficulty: dict[str, N2StratumMetrics] = Field(default_factory=dict)
    by_rule: dict[str, N2StratumMetrics] = Field(default_factory=dict)
    owner_overlap_n: int = 0
    owner_exact_agreement: float | None = None
    owner_cohen_kappa: float | None = None


def _extract_core_question(prompt: str) -> str:
    """Extract the question without source blocks or the standard comparison instruction."""
    _, question = split_prompt_sources_and_question(prompt)
    lines = [ln.strip() for ln in question.splitlines() if ln.strip()]
    if lines and normalize_turkish_lower(lines[-1]).startswith("kaynakları karşılaştırarak"):
        lines = lines[:-1]
    return " ".join(lines)


def _has_missing_entity_or_number(criterion: str, gold_norm: str, gold_nums: set[str]) -> bool:
    for kind, pattern in _ENTITY_PATTERNS:
        for match in pattern.finditer(criterion):
            needle = normalize_turkish_lower(
                match.group(1) if kind == "bolge_sube" else match.group(0)
            )
            if kind == "bolge_sube" and needle in _GENERIC_LOCATION_WORDS:
                continue
            if needle not in gold_norm:
                return True
    crit_nums = set(_NUMBER_RE.findall(_LABEL_NUMBER_RE.sub(" ", criterion)))
    return bool(crit_nums - gold_nums)


def evaluate_item_rubric_weights(item: RouteItem) -> RubricWeightEvaluation:
    """Apply the Kart N §3 deterministic question-scope rubric weight rule to one item."""
    criteria = list(item.rubric or [])
    if not criteria:
        return RubricWeightEvaluation(
            item_id=item.item_id,
            difficulty=item.difficulty or "unknown",
            rubric_weights=(),
            flagged=False,
            fallback_last_kept=False,
            criteria_reasons=(),
            rules_triggered=(),
        )

    q_core = _extract_core_question(item.prompt)
    q_norm = normalize_turkish_lower(q_core)
    g_norm = normalize_turkish_lower(item.gold_answer)
    g_nums = set(_NUMBER_RE.findall(_LABEL_NUMBER_RE.sub(" ", item.gold_answer)))
    q_years = set(_YEAR_RE.findall(q_norm))
    q_quarters = set(_QUARTER_RE.findall(q_norm))
    single_winner = bool(not _OPEN_EXPLAIN_RE.search(q_norm) and _SINGLE_WINNER_RE.search(q_norm))
    asks_for_sources = bool(_SOURCE_Q_RE.search(q_norm))
    asks_to_compare = bool(_COMPARE_Q_RE.search(q_norm))

    weights: list[int] = []
    reasons_per_crit: list[tuple[str, ...]] = []
    triggered_set: set[str] = set()

    for crit in criteria:
        c_norm = normalize_turkish_lower(crit)
        reasons: list[str] = []

        if not asks_for_sources and (
            _KAYNAK_REF_RE.search(c_norm) or _GUIDE_CONFIRM_RE.search(c_norm)
        ):
            reasons.append("unrequested_source_ref")

        if single_winner and _has_missing_entity_or_number(crit, g_norm, g_nums):
            reasons.append("eliminated_option_detail")

        has_diff_leak = bool(not _DIFF_Q_RE.search(q_norm) and _DIFF_RUBRIC_RE.search(c_norm))
        has_period_repeat = bool(
            (
                (q_years and any(yr in c_norm for yr in q_years))
                or (q_quarters and any(qt in c_norm for qt in q_quarters))
            )
            and _PERIOD_CONFIRM_RE.search(c_norm)
        )
        if not asks_to_compare and (has_diff_leak or has_period_repeat):
            reasons.append("unrequested_diff_or_period")

        if reasons:
            weights.append(0)
            triggered_set.update(reasons)
        else:
            weights.append(1)
        reasons_per_crit.append(tuple(reasons))

    fallback_last_kept = False
    if sum(weights) == 0:
        weights[-1] = 1
        fallback_last_kept = True

    return RubricWeightEvaluation(
        item_id=item.item_id,
        difficulty=item.difficulty or "unknown",
        rubric_weights=tuple(weights),
        flagged=bool(triggered_set),
        fallback_last_kept=fallback_last_kept,
        criteria_reasons=tuple(reasons_per_crit),
        rules_triggered=tuple(sorted(triggered_set)),
    )


def _apportion_targets(counts: Mapping[str, int], total_target: int) -> dict[str, int]:
    """Allocate `total_target` across strata proportionally via largest-remainder."""
    total_avail = sum(counts.values())
    if total_avail < total_target:
        msg = f"Insufficient items ({total_avail}) for requested sample size ({total_target})"
        raise ValueError(msg)
    if total_target == 0:
        return {k: 0 for k in counts}

    raw = {k: (counts[k] * total_target) / total_avail for k in counts}
    alloc = {k: min(counts[k], int(raw[k])) for k in counts}
    remaining = total_target - sum(alloc.values())
    order = sorted(
        counts.keys(),
        key=lambda k: (-(raw[k] - alloc[k]), -counts[k], k),
    )
    idx = 0
    while remaining > 0:
        key = order[idx % len(order)]
        if alloc[key] < counts[key]:
            alloc[key] += 1
            remaining -= 1
        idx += 1
    return alloc


def _stratified_sample(
    items: Sequence[RouteItem],
    target: int,
    rng: random.Random,
) -> list[RouteItem]:
    by_diff: dict[str, list[RouteItem]] = defaultdict(list)
    for it in items:
        by_diff[it.difficulty or "unknown"].append(it)
    counts = {k: len(v) for k, v in sorted(by_diff.items())}
    quotas = _apportion_targets(counts, target)

    picked: list[RouteItem] = []
    for diff in sorted(by_diff):
        pool = sorted(by_diff[diff], key=lambda it: it.item_id)
        rng.shuffle(pool)
        picked.extend(pool[: quotas[diff]])
    return picked


def export_n2_blind_sheet(
    dataset_path: Path,
    sheet_path: Path,
    key_path: Path,
    *,
    seed: int = 42,
    n_flagged: int = 30,
    n_unflagged: int = 30,
    owner_overlap_n: int = 15,
) -> BlindSheetExportSummary:
    """Export a 60-item train-only blind comparison labeling sheet and a separate secret key CSV."""
    items = load_route_items(dataset_path)
    splits = split_route_items(items, seed=seed)
    train_cmp = sorted(
        (it for it in splits.train if it.package == "comparison"),
        key=lambda it: it.item_id,
    )

    evals: dict[str, RubricWeightEvaluation] = {
        it.item_id: evaluate_item_rubric_weights(it) for it in train_cmp
    }
    flagged_pool = [it for it in train_cmp if evals[it.item_id].flagged]
    unflagged_pool = [it for it in train_cmp if not evals[it.item_id].flagged]

    rng = random.Random(seed)
    sampled_flagged = _stratified_sample(flagged_pool, n_flagged, rng)
    sampled_unflagged = _stratified_sample(unflagged_pool, n_unflagged, rng)
    combined = [*sampled_flagged, *sampled_unflagged]
    rng.shuffle(combined)

    if owner_overlap_n < 0 or owner_overlap_n > len(combined):
        msg = f"owner_overlap_n ({owner_overlap_n}) must be in [0, {len(combined)}]"
        raise ValueError(msg)

    flagged_indices = [i for i, it in enumerate(combined) if evals[it.item_id].flagged]
    unflagged_indices = [i for i, it in enumerate(combined) if not evals[it.item_id].flagged]
    n_ov_flagged = min(len(flagged_indices), (owner_overlap_n + 1) // 2)
    n_ov_unflagged = min(len(unflagged_indices), owner_overlap_n - n_ov_flagged)
    ov_indices = set(rng.sample(flagged_indices, n_ov_flagged)) | set(
        rng.sample(unflagged_indices, n_ov_unflagged)
    )

    # Blind sheet fields intentionally omit rule outputs, tier, split, and difficulty.
    sheet_fields = [
        "row_id",
        "item_id",
        "soru",
        "kaynaklar",
        "rubrik_maddeleri",
        "gold_answer",
        "ayrinti_odulu_var",
        "etkilenen_maddeler",
        "not",
    ]
    key_fields = [
        "row_id",
        "item_id",
        "split",
        "difficulty",
        "rule_flagged",
        "rubric_weights_json",
        "rules_triggered",
        "owner_overlap",
    ]

    sheet_rows: list[dict[str, str]] = []
    key_rows: list[dict[str, str]] = []
    for idx, item in enumerate(combined):
        row_id = f"N2-{idx + 1:03d}"
        sources, question = split_prompt_sources_and_question(item.prompt)
        ev = evals[item.item_id]
        sheet_rows.append(
            {
                "row_id": row_id,
                "item_id": item.item_id,
                "soru": question,
                "kaynaklar": sources,
                "rubrik_maddeleri": format_rubric_items(item.rubric),
                "gold_answer": item.gold_answer,
                "ayrinti_odulu_var": "",
                "etkilenen_maddeler": "",
                "not": "",
            }
        )
        key_rows.append(
            {
                "row_id": row_id,
                "item_id": item.item_id,
                "split": "train",
                "difficulty": ev.difficulty,
                "rule_flagged": "1" if ev.flagged else "0",
                "rubric_weights_json": json.dumps(list(ev.rubric_weights)),
                "rules_triggered": ";".join(ev.rules_triggered),
                "owner_overlap": "1" if idx in ov_indices else "0",
            }
        )

    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    with sheet_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=sheet_fields)
        writer.writeheader()
        writer.writerows(sheet_rows)

    key_path.parent.mkdir(parents=True, exist_ok=True)
    with key_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=key_fields)
        writer.writeheader()
        writer.writerows(key_rows)

    f_diff = dict(
        sorted(Counter(str(it.difficulty or "unknown") for it in sampled_flagged).items())
    )
    u_diff = dict(
        sorted(Counter(str(it.difficulty or "unknown") for it in sampled_unflagged).items())
    )
    logger.info(
        "Exported %d train blind rows (%d flagged, %d unflagged, %d owner-overlap) to %s; "
        "SECRET key written to %s (never commit key file!)",
        len(combined),
        len(sampled_flagged),
        len(sampled_unflagged),
        len(ov_indices),
        sheet_path,
        key_path,
    )
    return BlindSheetExportSummary(
        total_train_comparison=len(train_cmp),
        total_train_flagged=len(flagged_pool),
        total_train_unflagged=len(unflagged_pool),
        total_exported=len(combined),
        flagged_exported=len(sampled_flagged),
        unflagged_exported=len(sampled_unflagged),
        owner_overlap_count=len(ov_indices),
        flagged_by_difficulty=f_diff,
        unflagged_by_difficulty=u_diff,
        sheet_path=sheet_path,
        key_path=key_path,
    )


def _parse_binary_label(raw: str | None, *, row_id: str, path: Path) -> int:
    cleaned = (raw or "").strip()
    if cleaned not in {"0", "1"}:
        msg = f"Invalid or missing binary label {raw!r} for row_id={row_id!r} in {path}"
        raise ValueError(msg)
    return int(cleaned)


def _stratum_metrics(pairs: Sequence[tuple[int, int]]) -> N2StratumMetrics:
    tp = sum(1 for pred, gold in pairs if pred == 1 and gold == 1)
    fp = sum(1 for pred, gold in pairs if pred == 1 and gold == 0)
    fn = sum(1 for pred, gold in pairs if pred == 0 and gold == 1)
    tn = sum(1 for pred, gold in pairs if pred == 0 and gold == 0)
    prec = tp / (tp + fp) if (tp + fp) > 0 else None
    rec = tp / (tp + fn) if (tp + fn) > 0 else None
    return N2StratumMetrics(n=len(pairs), tp=tp, fp=fp, fn=fn, tn=tn, precision=prec, recall=rec)


def _read_label_rows(path: Path) -> dict[str, dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    by_row: dict[str, dict[str, str]] = {}
    for row in rows:
        rid = str(row.get("row_id", "")).strip()
        if not rid:
            msg = f"Missing row_id in {path}"
            raise ValueError(msg)
        if rid in by_row:
            msg = f"Duplicate row_id {rid!r} in {path}"
            raise ValueError(msg)
        by_row[rid] = row
    return by_row


def evaluate_n2_labels(
    sheet_path: Path,
    key_path: Path,
    *,
    second_labels_path: Path | None = None,
) -> N2EvaluationReport:
    """Compute precision, recall, F1, and optional second-annotator overlap agreement."""
    sheet_by_row = _read_label_rows(sheet_path)
    key_by_row = _read_label_rows(key_path)
    if set(sheet_by_row.keys()) != set(key_by_row.keys()):
        msg = (
            f"row_id set mismatch between {sheet_path} ({len(sheet_by_row)}) "
            f"and {key_path} ({len(key_by_row)})"
        )
        raise ValueError(msg)

    all_pairs: list[tuple[int, int]] = []
    by_diff: dict[str, list[tuple[int, int]]] = defaultdict(list)
    by_rule: dict[str, list[tuple[int, int]]] = defaultdict(list)
    human_by_row: dict[str, int] = {}

    for rid in sorted(key_by_row):
        srow = sheet_by_row[rid]
        krow = key_by_row[rid]
        if srow.get("item_id") != krow.get("item_id"):
            msg = (
                f"item_id mismatch for {rid}: "
                f"sheet={srow.get('item_id')!r} != key={krow.get('item_id')!r}"
            )
            raise ValueError(msg)
        pred = _parse_binary_label(krow.get("rule_flagged"), row_id=rid, path=key_path)
        gold = _parse_binary_label(srow.get("ayrinti_odulu_var"), row_id=rid, path=sheet_path)
        human_by_row[rid] = gold
        all_pairs.append((pred, gold))
        diff = str(krow.get("difficulty") or "unknown")
        by_diff[diff].append((pred, gold))
        rules = [r.strip() for r in str(krow.get("rules_triggered", "")).split(";") if r.strip()]
        for rule_name in rules:
            by_rule[rule_name].append((pred, gold))

    overall = _stratum_metrics(all_pairs)
    precision = overall.precision if overall.precision is not None else 0.0
    recall = overall.recall if overall.recall is not None else 0.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0.0 else 0.0
    accuracy = (overall.tp + overall.tn) / overall.n if overall.n > 0 else 0.0

    owner_n = 0
    owner_agree: float | None = None
    owner_kappa: float | None = None
    if second_labels_path is not None:
        second_by_row = _read_label_rows(second_labels_path)
        if not second_by_row:
            msg = f"No rows found in second labels file {second_labels_path}"
            raise ValueError(msg)
        seq_a: list[int] = []
        seq_b: list[int] = []
        for rid, row2 in sorted(second_by_row.items()):
            if rid not in key_by_row:
                msg = f"Unknown row_id {rid!r} in {second_labels_path}"
                raise ValueError(msg)
            if row2.get("item_id") != key_by_row[rid].get("item_id"):
                msg = f"item_id mismatch for {rid} in {second_labels_path}"
                raise ValueError(msg)
            seq_a.append(human_by_row[rid])
            seq_b.append(
                _parse_binary_label(
                    row2.get("ayrinti_odulu_var"), row_id=rid, path=second_labels_path
                )
            )
        owner_n = len(seq_a)
        owner_agree = sum(a == b for a, b in zip(seq_a, seq_b, strict=True)) / owner_n
        owner_kappa = cohen_kappa(seq_a, seq_b)

    return N2EvaluationReport(
        n_total=overall.n,
        predicted_positive=overall.tp + overall.fp,
        actual_positive=overall.tp + overall.fn,
        tp=overall.tp,
        fp=overall.fp,
        fn=overall.fn,
        tn=overall.tn,
        precision=precision,
        recall=recall,
        f1=f1,
        accuracy=accuracy,
        by_difficulty={k: _stratum_metrics(v) for k, v in sorted(by_diff.items())},
        by_rule={k: _stratum_metrics(v) for k, v in sorted(by_rule.items())},
        owner_overlap_n=owner_n,
        owner_exact_agreement=owner_agree,
        owner_cohen_kappa=owner_kappa,
    )


def evaluate_rule(items: Mapping[str, RouteItem], labels: Mapping[str, int]) -> N2EvaluationReport:
    """Apply the current rule to labelled questions and compare it with the labels."""
    pairs: list[tuple[int, int]] = []
    by_diff: dict[str, list[tuple[int, int]]] = defaultdict(list)
    by_rule: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for item_id, gold in sorted(labels.items()):
        ev = evaluate_item_rubric_weights(items[item_id])
        pair = (int(ev.flagged), gold)
        pairs.append(pair)
        by_diff[ev.difficulty].append(pair)
        for rule_name in ev.rules_triggered:
            by_rule[rule_name].append(pair)

    overall = _stratum_metrics(pairs)
    precision = overall.precision if overall.precision is not None else 0.0
    recall = overall.recall if overall.recall is not None else 0.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0.0 else 0.0
    accuracy = (overall.tp + overall.tn) / overall.n if overall.n > 0 else 0.0
    return N2EvaluationReport(
        n_total=overall.n,
        predicted_positive=overall.tp + overall.fp,
        actual_positive=overall.tp + overall.fn,
        tp=overall.tp,
        fp=overall.fp,
        fn=overall.fn,
        tn=overall.tn,
        precision=precision,
        recall=recall,
        f1=f1,
        accuracy=accuracy,
        by_difficulty={k: _stratum_metrics(v) for k, v in sorted(by_diff.items())},
        by_rule={k: _stratum_metrics(v) for k, v in sorted(by_rule.items())},
    )


def recheck_labelled_sheet(items_path: Path, sheet_path: Path) -> N2EvaluationReport:
    """Measure the current rule on a labelled sheet; the key only holds the first version."""
    items = {it.item_id: it for it in load_route_items(items_path)}
    labels = {
        row["item_id"]: _parse_binary_label(
            row.get("ayrinti_odulu_var"), row_id=row_id, path=sheet_path
        )
        for row_id, row in _read_label_rows(sheet_path).items()
    }
    return evaluate_rule(items, labels)


def evaluate_val_once(
    dataset_path: Path,
    val_labels_path: Path,
    *,
    split_seed: int = 42,
    confirm_single_val_pass: bool = False,
    only_val_items: bool = False,
) -> N2EvaluationReport:
    """Measure the frozen rule once on `splits.val` comparison items against human labels.

    With `only_val_items` the file already holds just the validation questions, so the full
    dataset with the test split is not opened.
    """
    if not confirm_single_val_pass:
        msg = "Pass confirm_single_val_pass=True only after train labels & single revision finish."
        raise ValueError(msg)
    items = load_route_items(dataset_path)
    val_items = items if only_val_items else split_route_items(items, seed=split_seed).val
    val_cmp = {it.item_id: it for it in val_items if it.package == "comparison"}

    rows_by_id = _read_label_rows(val_labels_path)
    if set(rows_by_id.keys()) != set(val_cmp.keys()):
        msg = (
            f"val labels keys ({len(rows_by_id)}) must match val comparison items ({len(val_cmp)})"
        )
        raise ValueError(msg)
    labels = {
        iid: _parse_binary_label(row.get("ayrinti_odulu_var"), row_id=iid, path=val_labels_path)
        for iid, row in rows_by_id.items()
    }
    return evaluate_rule(val_cmp, labels)


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for Kart N2 export, scoring, and single-pass val check."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    exp = sub.add_parser("export", help="Export 60-item train blind sheet + secret key CSV.")
    exp.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    exp.add_argument("--out", type=Path, default=DEFAULT_SHEET_OUT)
    exp.add_argument("--key-out", type=Path, default=DEFAULT_KEY_OUT)
    exp.add_argument("--seed", type=int, default=42)
    exp.add_argument("--n-flagged", type=int, default=30)
    exp.add_argument("--n-unflagged", type=int, default=30)
    exp.add_argument("--owner-overlap", type=int, default=15)

    sc = sub.add_parser("score", help="Compute precision/recall & owner agreement on blind sheet.")
    sc.add_argument("--sheet", type=Path, required=True)
    sc.add_argument("--key", type=Path, required=True)
    sc.add_argument("--second-labels", type=Path, default=None)
    sc.add_argument("--out-json", type=Path, default=None)

    val_p = sub.add_parser("eval-val", help="Single-pass precision/recall check on val items.")
    val_p.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    val_p.add_argument(
        "--only-val-items",
        action="store_true",
        help="--dataset holds just the validation questions; no split is computed",
    )
    val_p.add_argument("--val-labels", type=Path, required=True)
    val_p.add_argument("--seed", type=int, default=42)
    val_p.add_argument("--confirm-single-val-pass", action="store_true")
    val_p.add_argument("--out-json", type=Path, default=None)

    again = sub.add_parser("recheck", help="Apply the current rule to a labelled sheet again.")
    again.add_argument("--items", type=Path, required=True)
    again.add_argument("--sheet", type=Path, required=True)
    again.add_argument("--out-json", type=Path, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for Kart N2 rubric weight rule export and scoring."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    if args.command == "export":
        summary = export_n2_blind_sheet(
            args.dataset,
            args.out,
            args.key_out,
            seed=args.seed,
            n_flagged=args.n_flagged,
            n_unflagged=args.n_unflagged,
            owner_overlap_n=args.owner_overlap,
        )
        logger.info("Export summary: %s", summary.model_dump_json())
        return 0
    if args.command == "score":
        report = evaluate_n2_labels(
            args.sheet,
            args.key,
            second_labels_path=args.second_labels,
        )
        payload = report.model_dump_json(indent=2)
        if args.out_json is not None:
            args.out_json.parent.mkdir(parents=True, exist_ok=True)
            args.out_json.write_text(payload + "\n", encoding="utf-8")
        logger.info("N2 score summary:\n%s", payload)
        return 0
    if args.command == "recheck":
        report = recheck_labelled_sheet(args.items, args.sheet)
    else:
        report = evaluate_val_once(
            args.dataset,
            args.val_labels,
            split_seed=args.seed,
            confirm_single_val_pass=args.confirm_single_val_pass,
            only_val_items=args.only_val_items,
        )
    payload = report.model_dump_json(indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(payload + "\n", encoding="utf-8")
    logger.info("N2 %s summary:\n%s", args.command, payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
