"""Export model responses for the comparison calibration set into a blind CSV labeling sheet."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sayzek.config import load_yaml_config
from sayzek.gateway.app import load_runtime_config
from sayzek.sim.b0_b1 import (
    RouteItem,
    TierPricing,
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
    parse_key_version,
    resolve_output_key,
)
from sayzek.sim.collect import filter_tiers, parse_tiers_arg
from sayzek.store import ImmutableParquetStore, OutputRecord

logger = logging.getLogger(__name__)

DEFAULT_CALIBRATION = Path("data/routebench/calibration/comparison_cal100_v1.jsonl")
DEFAULT_STORE = Path("runs/store-v1")
DEFAULT_MODELS = Path("configs/models.yaml")
DEFAULT_SHEET_OUT = Path("runs/comparison_calibration_blind_sheet.csv")
DEFAULT_KEY_OUT = Path("runs/comparison_calibration_key.csv")


@dataclass(frozen=True)
class ExportSummary:
    """Summary metrics from exporting a blind comparison human-labeling CSV sheet."""

    total_calibration_items: int
    exported_items: int
    skipped_items: int
    total_rows: int
    max_rubric_items: int
    sheet_path: Path
    key_path: Path


def split_prompt_sources_and_question(prompt: str) -> tuple[str, str]:
    """Split a comparison prompt into `(sources_text, question_text)` around `\\nSoru:`."""
    marker = "\nSoru:"
    idx = prompt.find(marker)
    if idx == -1:
        if prompt.startswith("Soru:"):
            return "", prompt[len("Soru:") :].strip()
        return "", prompt.strip()
    sources = prompt[:idx].strip()
    question = prompt[idx + len(marker) :].strip()
    return sources, question


def format_rubric_items(rubric: Sequence[str] | None) -> str:
    """Format rubric criteria as a numbered newline-separated checklist."""
    if not rubric:
        return ""
    return "\n".join(f"{idx}) {text}" for idx, text in enumerate(rubric, start=1))


def _record_priority(record: OutputRecord) -> tuple[int, str]:
    """Deterministic tie-breaker when selecting one record per `(item, tier, repeat)`."""
    try:
        params: dict[str, Any] = json.loads(record.sampling_params_json)
    except (json.JSONDecodeError, TypeError):
        params = {}
    thinking = bool((params.get("chat_template_kwargs") or {}).get("enable_thinking", False))
    expected_thinking = record.tier == "large"
    mismatch = 0 if thinking == expected_thinking else 1
    return (mismatch, record.content_hash)


def _collect_records_from_config(
    items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    config_path: Path,
    models_path: Path,
    repeats: Sequence[int],
    tiers: Mapping[str, TierPricing],
) -> dict[str, list[OutputRecord]]:
    cfg = load_yaml_config(config_path)
    key_version = parse_key_version(cfg.get("key_version", "v1"))
    seed = int(cfg.get("seed", 42))
    collect_raw = cfg.get("collect")
    collect_cfg = collect_raw if isinstance(collect_raw, dict) else {}
    request_logprobs = bool(collect_cfg.get("request_logprobs", True))
    top_logprobs = int(collect_cfg.get("top_logprobs", 5))
    sampling_params, tier_sampling_params = load_sampling_config(cfg, config_path)
    default_body = load_runtime_config(
        gateway_yaml=Path("configs/nonexistent-gateway.yaml"), models_yaml=models_path
    ).default_body

    by_item: dict[str, list[OutputRecord]] = defaultdict(list)
    for item in items:
        for tier_name in sorted(tiers):
            tier = tiers[tier_name]
            for rep in repeats:
                key = resolve_output_key(
                    key_version=key_version,
                    item=item,
                    tier=tier,
                    model_revision=tier.revision,
                    sampling_params=sampling_params,
                    repeat_idx=rep,
                    tier_sampling_params=tier_sampling_params.get(tier_name),
                    default_body=default_body,
                    base_seed=seed,
                    request_logprobs=request_logprobs,
                    top_logprobs=top_logprobs,
                )
                rec = store.get(key)
                if rec is not None:
                    # Keys do not hold the tier: another tier may have asked the same request.
                    by_item[item.item_id].append(rec.model_copy(update={"tier": tier_name}))
    return by_item


def _collect_records_from_store_scan(
    items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    repeats: Sequence[int],
    tiers: Mapping[str, TierPricing],
) -> dict[str, list[OutputRecord]]:
    wanted_ids = {it.item_id for it in items}
    wanted_repeats = set(repeats)
    grouped: dict[tuple[str, str, int], list[OutputRecord]] = defaultdict(list)
    for rec in store.iter_all():
        if rec.item_id in wanted_ids and rec.repeat_idx in wanted_repeats and rec.tier in tiers:
            grouped[(rec.item_id, rec.tier, rec.repeat_idx)].append(rec)

    by_item: dict[str, list[OutputRecord]] = defaultdict(list)
    for (item_id, _tier, _rep), candidates in sorted(grouped.items()):
        chosen = min(candidates, key=_record_priority)
        by_item[item_id].append(chosen)
    return by_item


def export_comparison_labeling_sheet(
    calibration_path: Path,
    store_dir: Path,
    sheet_path: Path,
    key_path: Path,
    *,
    seed: int = 42,
    repeats: Sequence[int] = (0, 1, 2),
    config_path: Path | None = None,
    models_path: Path = DEFAULT_MODELS,
    require_complete: bool = False,
    excel_bom: bool = False,
    tiers: Sequence[str] | None = None,
) -> ExportSummary:
    """Export blind model responses for calibration items to CSV plus a separate key CSV.

    Questions of other packages in the file are left out, so it may be a whole data file.
    `tiers` limits the sheet to the tiers that an experiment asked; the default is all of them.
    """
    items = sorted(
        (it for it in load_route_items(calibration_path) if it.scorer_type == "rubric"),
        key=lambda it: it.item_id,
    )
    if not items:
        msg = f"No items found in calibration file {calibration_path}"
        raise ValueError(msg)

    max_rubric = max((len(it.rubric or []) for it in items), default=0)
    if max_rubric < 1:
        msg = "Calibration items must contain at least one rubric criterion"
        raise ValueError(msg)

    store = ImmutableParquetStore(store_dir)
    wanted = filter_tiers(load_tier_pricing(models_path), tiers)
    if config_path is not None:
        records_by_item = _collect_records_from_config(
            items, store, config_path, models_path, repeats, wanted
        )
    else:
        records_by_item = _collect_records_from_store_scan(items, store, repeats, wanted)

    if require_complete:
        expected = {(it.item_id, tier, rep) for it in items for tier in wanted for rep in repeats}
        actual = Counter(
            (rec.item_id, rec.tier, rec.repeat_idx)
            for records in records_by_item.values()
            for rec in records
        )
        missing = sorted(expected - actual.keys())
        unexpected = sorted(actual.keys() - expected)
        duplicate = sorted(k for k, count in actual.items() if count > 1)
        if not expected or len(expected) != len(items) * len(wanted) * len(repeats):
            raise ValueError("Require distinct items, tiers and repeats, all non-empty")
        if missing or unexpected or duplicate:
            raise ValueError(
                f"Incomplete calibration export (item, tier, repeat): "
                f"missing={missing}, unexpected={unexpected}, duplicate={duplicate}"
            )

    rubric_cols = [f"R{idx}" for idx in range(1, max_rubric + 1)]
    sheet_fields = [
        "row_id",
        "item_id",
        "soru",
        "kaynaklar",
        "rubrik_maddeleri",
        "yanit",
        *rubric_cols,
        "genel_puan",
        "not",
    ]
    key_fields = [
        "row_id",
        "item_id",
        "tier",
        "model_name",
        "model_revision",
        "repeat_idx",
        "content_hash",
        "sampling_params_json",
    ]

    rng = random.Random(seed)
    sheet_rows: list[dict[str, str]] = []
    key_rows: list[dict[str, str]] = []
    exported_items = 0
    skipped_items = 0
    seq = 0

    for item in items:
        recs = list(records_by_item.get(item.item_id, []))
        if not recs:
            skipped_items += 1
            continue
        exported_items += 1
        recs.sort(key=lambda r: (r.tier, r.repeat_idx, r.content_hash))
        rng.shuffle(recs)

        sources, question = split_prompt_sources_and_question(item.prompt)
        rubric_text = format_rubric_items(item.rubric)
        k = len(item.rubric or [])

        for rec in recs:
            seq += 1
            row_id = f"CAL-{seq:04d}"
            sheet_row: dict[str, str] = {
                "row_id": row_id,
                "item_id": item.item_id,
                "soru": question,
                "kaynaklar": sources,
                "rubrik_maddeleri": rubric_text,
                "yanit": rec.response_text,
                "genel_puan": "",
                "not": "",
            }
            for idx in range(1, max_rubric + 1):
                sheet_row[f"R{idx}"] = "" if idx <= k else "N/A"
            sheet_rows.append(sheet_row)

            key_rows.append(
                {
                    "row_id": row_id,
                    "item_id": item.item_id,
                    "tier": rec.tier,
                    "model_name": rec.model_name,
                    "model_revision": rec.model_revision,
                    "repeat_idx": str(rec.repeat_idx),
                    "content_hash": rec.content_hash,
                    "sampling_params_json": rec.sampling_params_json,
                }
            )

    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    encoding = "utf-8-sig" if excel_bom else "utf-8"
    with sheet_path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=sheet_fields)
        writer.writeheader()
        writer.writerows(sheet_rows)

    key_path.parent.mkdir(parents=True, exist_ok=True)
    with key_path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=key_fields)
        writer.writeheader()
        writer.writerows(key_rows)

    logger.info(
        "Exported %d blind rows across %d/%d calibration items (%d missing/skipped) to %s; "
        "SECRET key written to %s (never commit key file!)",
        len(sheet_rows),
        exported_items,
        len(items),
        skipped_items,
        sheet_path,
        key_path,
    )
    return ExportSummary(
        total_calibration_items=len(items),
        exported_items=exported_items,
        skipped_items=skipped_items,
        total_rows=len(sheet_rows),
        max_rubric_items=max_rubric,
        sheet_path=sheet_path,
        key_path=key_path,
    )


def decode_blind_sheet(sheet_path: Path, key_path: Path) -> list[dict[str, str]]:
    """Join a blind labeling CSV sheet with its secret key CSV by `row_id`."""
    with sheet_path.open("r", encoding="utf-8-sig", newline="") as handle:
        sheet_rows = list(csv.DictReader(handle))
    with key_path.open("r", encoding="utf-8-sig", newline="") as handle:
        key_rows = list(csv.DictReader(handle))

    key_by_row: dict[str, dict[str, str]] = {}
    for krow in key_rows:
        rid = krow["row_id"]
        if rid in key_by_row:
            msg = f"Duplicate row_id {rid!r} in key file {key_path}"
            raise ValueError(msg)
        key_by_row[rid] = krow

    if len(sheet_rows) != len(key_by_row):
        msg = f"Row count mismatch: sheet has {len(sheet_rows)}, key has {len(key_by_row)}"
        raise ValueError(msg)

    decoded: list[dict[str, str]] = []
    for srow in sheet_rows:
        rid = srow["row_id"]
        matched_key = key_by_row.get(rid)
        if matched_key is None:
            msg = f"Missing row_id {rid!r} in key file {key_path}"
            raise ValueError(msg)
        if srow["item_id"] != matched_key["item_id"]:
            msg = (
                f"item_id mismatch for {rid}: "
                f"sheet={srow['item_id']!r} != key={matched_key['item_id']!r}"
            )
            raise ValueError(msg)
        decoded.append({**srow, **matched_key})
    return decoded


def _parse_repeats(raw: str) -> list[int]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if not parts:
        msg = "At least one repeat index is required"
        raise ValueError(msg)
    return [int(p) for p in parts]


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for exporting a blind comparison labeling CSV sheet."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calibration", type=Path, default=DEFAULT_CALIBRATION)
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--out", type=Path, default=DEFAULT_SHEET_OUT)
    parser.add_argument("--key-out", type=Path, default=DEFAULT_KEY_OUT)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--repeats", type=str, default="0,1,2")
    parser.add_argument("--tiers", type=parse_tiers_arg, help="For example `large`; default: all")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument(
        "--require-complete",
        action="store_true",
        help="Require exactly one record for every item, tier and repeat.",
    )
    parser.add_argument(
        "--excel-bom", action="store_true", help="Write both CSV files with a UTF-8 BOM for Excel."
    )
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint to export blind comparison labeling CSV and secret mapping key."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    repeats = _parse_repeats(args.repeats)
    export_comparison_labeling_sheet(
        args.calibration,
        args.store,
        args.out,
        args.key_out,
        seed=args.seed,
        repeats=repeats,
        config_path=args.config,
        models_path=args.models,
        require_complete=args.require_complete,
        excel_bom=args.excel_bom,
        tiers=args.tiers,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
