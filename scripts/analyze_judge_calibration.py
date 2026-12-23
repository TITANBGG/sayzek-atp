"""Offline judge calibration analyzer (kappa, Spearman length bias) and cost estimator."""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from sayzek.scoring.judge import JudgeInput, build_judge_prompt, parse_judge_json
from sayzek.sim.b0_b1 import (
    load_route_items,
    load_tier_pricing,
    resolve_output_key,
)
from sayzek.stats.agreement import cohen_kappa, spearman_correlation, weighted_cohen_kappa
from sayzek.store import ImmutableParquetStore, KeyVersion
from sayzek.tokens import upper_token_estimate

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.check_comparison_returns import read_rows, score_cells, validate_return  # noqa: E402

logger = logging.getLogger(__name__)

ADR_PATH = Path(__file__).resolve().parents[1] / "docs/adr/0010-llm-judge-calibration.md"
GATES = ("pass80", "criterion", "quadratic")
ADR010_KAPPA_MIN = 0.80
_TODO_PRICE = "TODO(proje sahibi)"


class TierBiasSummary(BaseModel):
    """Per-tier comparison between human scores and independent judge scores."""

    tier: str
    n: int
    mean_human: float
    mean_judge: float
    bias: float
    mae: float
    mean_response_chars: float


class JudgeCalibrationAnalysis(BaseModel):
    """Aggregate ADR-010 judge-vs-human agreement, length bias, and tier bias report."""

    n_rows: int
    weighted_kappa_quadratic: float | None
    weighted_kappa_linear: float | None
    pass80_kappa: float | None
    criterion_kappa: float | None
    gate: str | None
    passes: bool | None
    passes_adr010_kappa: bool | None
    invalid_count: int
    invalid_rate: float
    invalid_by_tier: dict[str, int]
    calibration_valid: bool
    invalid_reason: str | None
    length_score_spearman_human: float | None
    length_score_spearman_judge: float | None
    length_score_spearman_residual: float | None
    mean_human_score: float | None
    mean_judge_score: float | None
    mean_bias: float | None
    per_tier_bias: dict[str, TierBiasSummary] = Field(default_factory=dict)


class JudgeCostEstimate(BaseModel):
    """Offline token & cost estimate for judging `comparison` outputs in the store."""

    comparison_items: int
    expected_calls: int
    evaluated_calls: int
    missing_calls: int
    estimated_input_tokens: int
    estimated_output_tokens_per_call: int
    estimated_output_tokens_total: int
    price_per_1m_in_usd: float | str = _TODO_PRICE
    price_per_1m_out_usd: float | str = _TODO_PRICE
    estimated_cost_usd: float | str = _TODO_PRICE


def _read_csv_by_row_id(path: Path) -> dict[str, dict[str, str]]:
    _, rows = read_rows(path)
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        rid = str(row.get("row_id", "")).strip()
        if not rid:
            msg = f"Missing row_id in {path}"
            raise ValueError(msg)
        if rid in out:
            msg = f"Duplicate row_id {rid!r} in {path}"
            raise ValueError(msg)
        out[rid] = row
    return out


def _read_judge_jsonl(path: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    # Not `splitlines`: it also breaks at U+2028 and U+0085, which judge texts may hold.
    for line in path.read_text(encoding="utf-8").split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        rec = json.loads(stripped)
        if (
            not isinstance(rec, dict)
            or "row_id" not in rec
            or (rec.get("status") != "invalid" and "overall_score" not in rec)
        ):
            msg = f"Each line in {path} must be a JSON object with `row_id` and `overall_score`"
            raise ValueError(msg)
        rid = str(rec["row_id"]).strip()
        if rid in out:
            msg = f"Duplicate row_id {rid!r} in {path}"
            raise ValueError(msg)
        out[rid] = rec
    return out


def _human_cells(row: dict[str, str]) -> tuple[list[int], int]:
    """Return active cells and the score recomputed from them (blank `genel_puan` allowed)."""
    columns = sorted(int(k[1:]) for k in row if re.fullmatch(r"R[1-9]\d*", k))
    raw: list[str] = []
    for i in columns:
        value = (row[f"R{i}"] or "").strip()
        if value == "N/A":
            continue
        if value not in {"0", "1"} or i != len(raw) + 1:
            raise ValueError(f"Invalid R{i} for {row['row_id']}")
        raw.append(value)
    if not raw or (
        row.get("rubrik_maddeleri") and len(row["rubrik_maddeleri"].splitlines()) != len(raw)
    ):
        raise ValueError(f"Rubric count mismatch for {row['row_id']}")
    cells, score = score_cells(row["row_id"], raw, row.get("genel_puan") or "")
    return list(cells), score


def _decision(gate: str | None, metrics: dict[str, float | None], valid: bool) -> bool | None:
    """Use the ADR decision line as the sole source of the gate selection."""
    adr = ADR_PATH.read_text(encoding="utf-8")
    decisions = re.findall(r"^\*\*Karar\*\* `([^`]+)`\s*$", adr, re.MULTILINE)
    if len(decisions) != 1 or decisions[0] not in GATES:
        logger.warning("ADR-010 gate TODO or ambiguous; passes=null")
        return None
    if gate is None:
        logger.warning("No --gate supplied; passes=null")
        return None
    if gate != decisions[0]:
        raise ValueError("Requested gate does not match ADR-010")
    value = metrics[gate]
    return valid and value is not None and value >= ADR010_KAPPA_MIN


def analyze_calibration(
    human_csv_path: Path,
    judge_jsonl_path: Path,
    *,
    key_path: Path | None = None,
    invalid_path: Path | None = None,
    gate: str | None = None,
    blind_sheet: Path | None = None,
) -> JudgeCalibrationAnalysis:
    """Compute weighted Cohen kappa, length-score Spearman rho, and per-tier judge bias.

    With `blind_sheet`, the returned human CSV must match the untouched original and response
    lengths come from the original rather than from the spreadsheet round trip.
    """
    human_rows = _read_csv_by_row_id(human_csv_path)
    original_lengths: dict[str, int] = {}
    if blind_sheet is not None:
        validated = validate_return(blind_sheet, human_csv_path)
        original_lengths = {rid: row.response_chars for rid, row in validated.items()}
    else:
        logger.warning("No --blind-sheet; response lengths are read from the returned human CSV")
    judge_rows = _read_judge_jsonl(judge_jsonl_path)
    sibling = judge_jsonl_path.with_name("invalid.jsonl")
    if invalid_path is None and judge_jsonl_path.name == "scores.jsonl" and sibling.exists():
        invalid_path = sibling
    if invalid_path is not None:
        invalid_rows = _read_judge_jsonl(invalid_path)
        if judge_rows.keys() & invalid_rows.keys() or any(
            rec.get("status") != "invalid" for rec in invalid_rows.values()
        ):
            raise ValueError("Duplicate or non-invalid row in invalid.jsonl")
        judge_rows.update(invalid_rows)
    key_rows = _read_csv_by_row_id(key_path) if key_path is not None else {}

    if set(human_rows.keys()) != set(judge_rows.keys()):
        msg = (
            f"row_id mismatch between {human_csv_path} ({len(human_rows)}) "
            f"and {judge_jsonl_path} ({len(judge_rows)})"
        )
        raise ValueError(msg)
    if key_path is not None and not set(human_rows.keys()).issubset(set(key_rows.keys())):
        msg = f"Some row_ids from {human_csv_path} are missing in {key_path}"
        raise ValueError(msg)
    if not human_rows:
        msg = "Calibration dataset has zero rows"
        raise ValueError(msg)

    human_cells: list[int] = []
    judge_cells: list[int] = []
    invalid_by_tier: dict[str, int] = defaultdict(int)
    human_scores: list[float] = []
    judge_scores: list[float] = []
    lengths: list[int] = []
    residuals: list[float] = []
    tier_groups: dict[str, list[tuple[float, float, int]]] = defaultdict(list)

    for rid in sorted(human_rows):
        hrow = human_rows[rid]
        jrow = judge_rows[rid]
        if "item_id" in jrow and str(jrow["item_id"]) != str(hrow.get("item_id", "")):
            msg = f"item_id mismatch for {rid}"
            raise ValueError(msg)
        tier = "unknown"
        if key_rows and rid in key_rows:
            tier = str(key_rows[rid].get("tier") or "unknown")
        elif "tier" in jrow:
            tier = str(jrow["tier"] or "unknown")
        if rid in key_rows and key_rows[rid].get("item_id", hrow.get("item_id")) != hrow.get(
            "item_id"
        ):
            raise ValueError(f"Key item_id mismatch for {rid}")
        cells, h_score = _human_cells(hrow)
        if jrow.get("status") == "invalid":
            invalid_by_tier[tier] += 1
            continue
        verdicts, _ = parse_judge_json(json.dumps({"criteria": jrow.get("criteria")}), len(cells))
        human_cells.extend(cells)
        judge_cells.extend(v.score for v in verdicts)
        h_val = float(h_score)
        j_val = float(jrow["overall_score"])
        if not 0 <= j_val <= 100:
            raise ValueError(f"Invalid overall_score for {rid}")
        resp_len = original_lengths.get(rid, len(str(hrow.get("yanit", ""))))

        human_scores.append(h_val)
        judge_scores.append(j_val)
        lengths.append(resp_len)
        residuals.append(j_val - h_val)

        tier_groups[tier].append((h_val, j_val, resp_len))

    invalid_count = sum(invalid_by_tier.values())
    rate = invalid_count / len(human_rows)
    valid = rate <= 0.05
    reason = None if valid else "geçersiz kalibrasyon (invalid > %5)"
    if reason:
        logger.warning("%s", reason)
    n = len(human_scores)
    kappa_q = weighted_cohen_kappa(human_scores, judge_scores, weights="quadratic") if n else None
    kappa_l = weighted_cohen_kappa(human_scores, judge_scores, weights="linear") if n else None
    pass80 = (
        cohen_kappa([v >= 80 for v in human_scores], [v >= 80 for v in judge_scores]) if n else None
    )
    criterion = cohen_kappa(human_cells, judge_cells) if n else None
    passes = _decision(
        gate, {"pass80": pass80, "criterion": criterion, "quadratic": kappa_q}, valid
    )

    per_tier: dict[str, TierBiasSummary] = {}
    for tier, entries in sorted(tier_groups.items()):
        n_t = len(entries)
        mean_h = sum(h for h, _, _ in entries) / n_t
        mean_j = sum(j for _, j, _ in entries) / n_t
        mae = sum(abs(j - h) for h, j, _ in entries) / n_t
        mean_chars = sum(c for _, _, c in entries) / n_t
        per_tier[tier] = TierBiasSummary(
            tier=tier,
            n=n_t,
            mean_human=mean_h,
            mean_judge=mean_j,
            bias=mean_j - mean_h,
            mae=mae,
            mean_response_chars=mean_chars,
        )

    mean_h_all = sum(human_scores) / n if n else None
    mean_j_all = sum(judge_scores) / n if n else None
    return JudgeCalibrationAnalysis(
        n_rows=n,
        pass80_kappa=pass80,
        criterion_kappa=criterion,
        gate=gate,
        passes=passes,
        invalid_count=invalid_count,
        invalid_rate=rate,
        invalid_by_tier=invalid_by_tier,
        calibration_valid=valid,
        invalid_reason=reason,
        weighted_kappa_quadratic=kappa_q,
        weighted_kappa_linear=kappa_l,
        passes_adr010_kappa=passes,
        length_score_spearman_human=spearman_correlation(lengths, human_scores),
        length_score_spearman_judge=spearman_correlation(lengths, judge_scores),
        length_score_spearman_residual=spearman_correlation(lengths, residuals),
        mean_human_score=mean_h_all,
        mean_judge_score=mean_j_all,
        mean_bias=mean_j_all - mean_h_all
        if mean_j_all is not None and mean_h_all is not None
        else None,
        per_tier_bias=per_tier,
    )


def estimate_comparison_judge_cost(
    dataset_path: Path,
    store_dir: Path,
    models_yaml: Path,
    *,
    sampling_params: Mapping[str, Any] | None = None,
    tier_sampling_params: Mapping[str, Mapping[str, Any]] | None = None,
    default_body: Mapping[str, Any] | None = None,
    key_version: KeyVersion = "v1",
    repeats: int = 3,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
    estimated_output_tokens_per_call: int = 180,
    price_per_1m_in_usd: float | None = None,
    price_per_1m_out_usd: float | None = None,
) -> JudgeCostEstimate:
    """Estimate judge token volume and cost from stored `comparison` outputs (no API calls)."""
    items = [it for it in load_route_items(dataset_path) if it.package == "comparison"]
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(store_dir)
    base_sp = dict(sampling_params or {})
    per_tier_sp = {k: dict(v) for k, v in (tier_sampling_params or {}).items()}

    expected_calls = len(items) * len(tiers) * repeats
    evaluated_calls = 0
    missing_calls = 0
    est_in = 0

    for item in items:
        rubric = list(item.rubric or [])
        marker = "\nSoru:"
        idx = item.prompt.find(marker)
        sources = item.prompt[:idx].strip() if idx != -1 else ""
        question = item.prompt[idx + len(marker) :].strip() if idx != -1 else item.prompt.strip()
        for tier_name, tier in tiers.items():
            for rep in range(repeats):
                key = resolve_output_key(
                    key_version=key_version,
                    item=item,
                    tier=tier,
                    model_revision=tier.revision,
                    sampling_params=base_sp,
                    repeat_idx=rep,
                    tier_sampling_params=per_tier_sp.get(tier_name),
                    default_body=default_body,
                    base_seed=base_seed,
                    request_logprobs=request_logprobs,
                    top_logprobs=top_logprobs,
                )
                rec = store.get(key)
                if rec is None:
                    missing_calls += 1
                    continue
                evaluated_calls += 1
                prompt = build_judge_prompt(
                    JudgeInput(
                        item_id=item.item_id,
                        question=question,
                        sources=sources,
                        rubric=rubric or ["Genel doğruluk"],
                        response_text=rec.response_text,
                    )
                )
                est_in += upper_token_estimate(prompt.system_prompt) + upper_token_estimate(
                    prompt.user_prompt
                )

    est_out = evaluated_calls * estimated_output_tokens_per_call
    if price_per_1m_in_usd is not None and price_per_1m_out_usd is not None:
        in_p: float | str = float(price_per_1m_in_usd)
        out_p: float | str = float(price_per_1m_out_usd)
        total_cost: float | str = (est_in / 1_000_000.0) * float(price_per_1m_in_usd) + (
            est_out / 1_000_000.0
        ) * float(price_per_1m_out_usd)
    else:
        in_p = _TODO_PRICE
        out_p = _TODO_PRICE
        total_cost = _TODO_PRICE

    return JudgeCostEstimate(
        comparison_items=len(items),
        expected_calls=expected_calls,
        evaluated_calls=evaluated_calls,
        missing_calls=missing_calls,
        estimated_input_tokens=est_in,
        estimated_output_tokens_per_call=estimated_output_tokens_per_call,
        estimated_output_tokens_total=est_out,
        price_per_1m_in_usd=in_p,
        price_per_1m_out_usd=out_p,
        estimated_cost_usd=total_cost,
    )


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for offline judge calibration analysis & cost estimation."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    an = sub.add_parser("analyze", help="Analyze human CSV vs offline judge JSONL outputs.")
    an.add_argument("--human-csv", type=Path, required=True)
    an.add_argument("--judge-jsonl", type=Path, required=True)
    an.add_argument("--key-csv", type=Path, default=None)
    an.add_argument("--gate", choices=GATES)
    an.add_argument("--invalid-jsonl", type=Path)
    an.add_argument(
        "--blind-sheet",
        type=Path,
        help="Untouched original blind sheet; validates the return and supplies lengths.",
    )
    an.add_argument("--out-json", type=Path, default=None)

    est = sub.add_parser("estimate-cost", help="Estimate comparison judge token/cost from store.")
    est.add_argument("--dataset", type=Path, required=True)
    est.add_argument("--store", type=Path, default=Path("runs/store-v1"))
    est.add_argument("--models", type=Path, default=Path("configs/models.yaml"))
    est.add_argument("--price-in", type=float, default=None)
    est.add_argument("--price-out", type=float, default=None)
    est.add_argument("--out-json", type=Path, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for offline independent judge calibration & cost analysis."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    if args.command == "analyze":
        rep = analyze_calibration(
            args.human_csv,
            args.judge_jsonl,
            key_path=args.key_csv,
            gate=args.gate,
            invalid_path=args.invalid_jsonl,
            blind_sheet=args.blind_sheet,
        )
        payload = rep.model_dump_json(indent=2)
    else:
        est = estimate_comparison_judge_cost(
            args.dataset,
            args.store,
            args.models,
            price_per_1m_in_usd=args.price_in,
            price_per_1m_out_usd=args.price_out,
        )
        payload = est.model_dump_json(indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(payload + "\n", encoding="utf-8")
    logger.info("Result:\n%s", payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
