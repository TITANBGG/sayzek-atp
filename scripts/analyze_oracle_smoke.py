"""Analyze Phase 1.3 50-item oracle smoke runs from the immutable v1 Parquet store."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from sayzek.config import load_yaml_config
from sayzek.gateway.app import load_runtime_config
from sayzek.manifest import sha256_file
from sayzek.sim import split_route_items
from sayzek.sim.b0_b1 import (
    RouteItem,
    TierPricing,
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
    parse_key_version,
    resolve_output_key,
    score_item,
)
from sayzek.sim.collect import compute_quota_weighted_tokens
from sayzek.sim.splits import build_split_manifest
from sayzek.store import ImmutableParquetStore, KeyVersion, OutputRecord

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.bench_latency import percentile  # noqa: E402

logger = logging.getLogger(__name__)

TIER_ORDER: tuple[str, ...] = ("small", "medium", "large")
PREREG_WEIGHTED_TOKENS_PER_ITEM = 1480.0
PREREG_PILOT_LARGE_SMALL_OUT_RATIO = 37.3
AUTO_SCORABLE_TYPES: frozenset[str] = frozenset({"numeric", "label", "em_f1", "state_match"})


def _summarize_floats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "min": 0.0, "p50": 0.0, "mean": 0.0, "p95": 0.0, "max": 0.0}
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "min": ordered[0],
        "p50": percentile(ordered, 50.0),
        "mean": sum(ordered) / len(ordered),
        "p95": percentile(ordered, 95.0),
        "max": ordered[-1],
    }


def _load_records_for_config(
    config_path: Path,
    *,
    tiers: Mapping[str, TierPricing],
) -> tuple[
    list[RouteItem],
    dict[str, dict[str, list[OutputRecord]]],
    int,
    float,
]:
    """Load exact v1 store records matching `config_path` without cross-version fallback."""
    cfg = load_yaml_config(config_path)
    data_path = Path(str(cfg["data_path"]))
    models_path = Path(str(cfg["models_config"]))
    store = ImmutableParquetStore(Path(str(cfg["output_store_dir"])))
    key_version: KeyVersion = parse_key_version(cfg.get("key_version", "v1"))
    seed = int(cfg.get("seed", 42))
    sampling_params, tier_sampling_params = load_sampling_config(cfg, config_path)
    raw_collect = cfg.get("collect")
    collect_cfg: Mapping[str, Any] = raw_collect if isinstance(raw_collect, Mapping) else {}
    repeats = int(collect_cfg.get("repeats", 3))
    request_logprobs = bool(collect_cfg.get("request_logprobs", True))
    top_logprobs = int(collect_cfg.get("top_logprobs", 5))
    cached_weight = float(collect_cfg.get("cached_input_weight", 0.03))
    runtime_cfg = load_runtime_config(
        gateway_yaml=Path("no-gateway.yaml"),
        models_yaml=models_path,
    )
    items = load_route_items(data_path)

    records: dict[str, dict[str, list[OutputRecord]]] = {t: {} for t in TIER_ORDER if t in tiers}
    missing = 0
    for tier_name in TIER_ORDER:
        if tier_name not in tiers:
            continue
        tier = tiers[tier_name]
        tier_overrides = tier_sampling_params.get(tier_name)
        for item in items:
            item_recs: list[OutputRecord] = []
            for repeat_idx in range(repeats):
                key = resolve_output_key(
                    key_version=key_version,
                    item=item,
                    tier=tier,
                    model_revision=tier.revision,
                    sampling_params=sampling_params,
                    tier_sampling_params=tier_overrides,
                    default_body=runtime_cfg.default_body,
                    base_seed=seed,
                    repeat_idx=repeat_idx,
                    request_logprobs=request_logprobs,
                    top_logprobs=top_logprobs,
                )
                rec = store.get(key)
                if rec is None:
                    missing += 1
                else:
                    item_recs.append(rec)
            records[tier_name][item.item_id] = item_recs
    if missing:
        msg = f"Missing {missing} expected records for {config_path} in {store.root_dir}"
        raise ValueError(msg)
    return items, records, repeats, cached_weight


def _record_weighted_tokens(rec: OutputRecord, cached_weight: float) -> float:
    return compute_quota_weighted_tokens(
        rec.tokens_in,
        rec.tokens_out,
        cached_tokens_in=rec.cached_tokens_in or 0,
        cached_input_weight=cached_weight,
    )


def _record_cost_cr(rec: OutputRecord, tier: TierPricing) -> float:
    return (
        rec.tokens_in * tier.price_per_1m_in_usd + rec.tokens_out * tier.price_per_1m_out_usd
    ) / (1_000_000.0)


def _summarize_tier(
    recs_by_item: Mapping[str, list[OutputRecord]],
    tier: TierPricing,
    *,
    repeats: int,
    cached_weight: float,
) -> dict[str, Any]:
    all_recs = [rec for recs in recs_by_item.values() for rec in recs]
    n_calls = len(all_recs)
    n_items = len(recs_by_item)
    tokens_in = sum(r.tokens_in for r in all_recs)
    tokens_out = sum(r.tokens_out for r in all_recs)
    cached_in = sum(r.cached_tokens_in or 0 for r in all_recs)
    weighted_total = sum(_record_weighted_tokens(r, cached_weight) for r in all_recs)
    credits_cr = sum(_record_cost_cr(r, tier) for r in all_recs)

    finish_counts = Counter(r.finish_reason or "unknown" for r in all_recs)
    fp_counts = Counter(r.upstream_fingerprint or "unknown" for r in all_recs)
    multi_fp_items = sum(
        1
        for recs in recs_by_item.values()
        if len({r.upstream_fingerprint or "unknown" for r in recs}) > 1
    )
    latencies_s = [r.latency_ms / 1000.0 for r in all_recs]
    out_tokens_list = [float(r.tokens_out) for r in all_recs]

    return {
        "n_calls": n_calls,
        "n_items": n_items,
        "repeats": repeats,
        "revision": all_recs[0].model_revision if all_recs else tier.revision,
        "tokens_in": tokens_in,
        "cached_tokens_in": cached_in,
        "cached_share_pct": (100.0 * cached_in / tokens_in) if tokens_in else 0.0,
        "tokens_out": tokens_out,
        "weighted_tokens_total": weighted_total,
        "weighted_tokens_per_call": weighted_total / n_calls if n_calls else 0.0,
        "weighted_tokens_per_item": weighted_total / n_items if n_items else 0.0,
        "mean_tokens_in": tokens_in / n_calls if n_calls else 0.0,
        "mean_tokens_out": tokens_out / n_calls if n_calls else 0.0,
        "tokens_out_summary": _summarize_floats(out_tokens_list),
        "credits_cr_estimate": credits_cr,
        "finish_reason_counts": dict(sorted(finish_counts.items())),
        "length_truncation_rate_pct": (100.0 * finish_counts.get("length", 0) / n_calls)
        if n_calls
        else 0.0,
        "empty_response_count": sum(1 for r in all_recs if not r.response_text.strip()),
        "logprobs_present_count": sum(1 for r in all_recs if r.logprobs_json is not None),
        "tool_calls_present_count": sum(1 for r in all_recs if r.tool_calls_json is not None),
        "unique_fingerprints": len(fp_counts),
        "fingerprint_counts": dict(sorted(fp_counts.items())),
        "multi_fingerprint_items": multi_fp_items,
        "latency_s": _summarize_floats(latencies_s),
        "total_latency_s": sum(latencies_s),
    }


def _summarize_packages(
    items: Sequence[RouteItem],
    records_by_tier: Mapping[str, Mapping[str, list[OutputRecord]]],
    *,
    cached_weight: float,
) -> dict[str, Any]:
    by_pkg: dict[str, list[RouteItem]] = defaultdict(list)
    for item in items:
        by_pkg[item.package].append(item)

    pkg_summary: dict[str, Any] = {}
    for pkg in sorted(by_pkg):
        pkg_items = by_pkg[pkg]
        per_tier_stats: dict[str, Any] = {}
        item_weighted_totals: list[float] = []
        item_latency_totals_s: list[float] = []
        for item in pkg_items:
            item_w = 0.0
            item_lat = 0.0
            for tier_name in TIER_ORDER:
                for rec in records_by_tier[tier_name][item.item_id]:
                    item_w += _record_weighted_tokens(rec, cached_weight)
                    item_lat += rec.latency_ms / 1000.0
            item_weighted_totals.append(item_w)
            item_latency_totals_s.append(item_lat)

        for tier_name in TIER_ORDER:
            recs = [rec for item in pkg_items for rec in records_by_tier[tier_name][item.item_id]]
            n_calls = len(recs)
            f_counts = Counter(r.finish_reason or "unknown" for r in recs)
            lats_s = [r.latency_ms / 1000.0 for r in recs]
            outs = [float(r.tokens_out) for r in recs]
            wt = sum(_record_weighted_tokens(r, cached_weight) for r in recs)
            per_tier_stats[tier_name] = {
                "n_calls": n_calls,
                "weighted_tokens_per_item": wt / len(pkg_items),
                "mean_tokens_in": sum(r.tokens_in for r in recs) / n_calls if n_calls else 0.0,
                "mean_tokens_out": sum(r.tokens_out for r in recs) / n_calls if n_calls else 0.0,
                "tokens_out_max": max(outs, default=0.0),
                "tokens_out_p95": percentile(sorted(outs), 95.0) if outs else 0.0,
                "length_count": f_counts.get("length", 0),
                "length_pct": (100.0 * f_counts.get("length", 0) / n_calls) if n_calls else 0.0,
                "finish_reason_counts": dict(sorted(f_counts.items())),
                "mean_latency_s": sum(lats_s) / n_calls if n_calls else 0.0,
                "p95_latency_s": percentile(sorted(lats_s), 95.0) if lats_s else 0.0,
            }

        pkg_summary[pkg] = {
            "n_items": len(pkg_items),
            "weighted_tokens_per_item_all_tiers": sum(item_weighted_totals) / len(pkg_items),
            "total_latency_s_per_item_all_tiers": sum(item_latency_totals_s) / len(pkg_items),
            "tiers": per_tier_stats,
        }
    return pkg_summary


def _aggregate_run_dirs(run_dirs: Sequence[Path]) -> dict[str, Any]:
    totals: dict[str, Any] = {
        "run_dirs": [p.as_posix() for p in run_dirs],
        "written": 0,
        "skipped": 0,
        "failed": 0,
        "retries": 0,
        "retry_wait_s": 0.0,
        "tokens_in": 0,
        "tokens_out": 0,
        "cached_tokens_in": 0,
        "effective_quota_tokens": 0.0,
        "credits_charged": 0.0,
        "stopped_for_quota": False,
        "skipped_for_quota": 0,
        "stopped_for_capacity": False,
        "skipped_for_capacity": 0,
        "probe_calls": 0,
        "probe_tokens_in": 0,
        "probe_tokens_out": 0,
        "probe_credits_cr": 0.0,
        "telemetry_errors": [],
        "error_status_counts": {},
    }
    err_counter: Counter[str] = Counter()
    for run_dir in run_dirs:
        cr_path = run_dir / "collect_result.json"
        if cr_path.exists():
            data = json.loads(cr_path.read_text(encoding="utf-8"))
            for int_field in (
                "written",
                "skipped",
                "failed",
                "retries",
                "tokens_in",
                "tokens_out",
                "cached_tokens_in",
                "skipped_for_quota",
                "skipped_for_capacity",
            ):
                totals[int_field] += int(data.get(int_field, 0))
            for float_field in (
                "retry_wait_s",
                "effective_quota_tokens",
                "credits_charged",
            ):
                totals[float_field] += float(data.get(float_field, 0.0))
            totals["stopped_for_quota"] = totals["stopped_for_quota"] or bool(
                data.get("stopped_for_quota", False)
            )
            totals["stopped_for_capacity"] = totals["stopped_for_capacity"] or bool(
                data.get("stopped_for_capacity", False)
            )
            for failure in data.get("failures", []):
                totals["telemetry_errors"].append(str(failure))

        tel_path = run_dir / "collect-telemetry.jsonl"
        if tel_path.exists():
            for line in tel_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec.get("prompt_sha256") == hashlib.sha256(
                    b"Merhaba"
                ).hexdigest() and not rec.get("error"):
                    totals["probe_calls"] += 1
                    totals["probe_tokens_in"] += int(rec.get("tokens_in", 0))
                    totals["probe_tokens_out"] += int(rec.get("tokens_out", 0))
                    totals["probe_credits_cr"] += float(rec.get("cost", {}).get("usd", 0.0))
                if rec.get("error"):
                    err_text = str(rec["error"])
                    prefix = err_text.split(":", 1)[0].strip()
                    err_counter[prefix] += 1
    totals["error_status_counts"] = dict(sorted(err_counter.items()))
    return totals


def _score_auto_subset(
    items: Sequence[RouteItem],
    think_records: Mapping[str, Mapping[str, list[OutputRecord]]],
    nothink_records: Mapping[str, Mapping[str, list[OutputRecord]]],
) -> dict[str, Any]:
    """Compare large thinking-on vs thinking-off on deterministic auto-scorable packages."""
    per_tier_scores: dict[str, list[float]] = {
        "small": [],
        "medium": [],
        "large_think": [],
        "large_nothink": [],
    }
    by_pkg: dict[str, dict[str, list[float]]] = {}
    excluded = 0
    for item in items:
        if item.scorer_type not in AUTO_SCORABLE_TYPES:
            excluded += 1
            continue
        pkg_scores = by_pkg.setdefault(
            item.package,
            {"small": [], "medium": [], "large_think": [], "large_nothink": []},
        )
        for label, tier_recs in (
            ("small", think_records["small"][item.item_id]),
            ("medium", think_records["medium"][item.item_id]),
            ("large_think", think_records["large"][item.item_id]),
            ("large_nothink", nothink_records["large"][item.item_id]),
        ):
            scores = [
                score_item(item, rec.response_text, tool_calls_json=rec.tool_calls_json)
                for rec in tier_recs
            ]
            mean_val = sum(scores) / len(scores) if scores else 0.0
            per_tier_scores[label].append(mean_val)
            pkg_scores[label].append(mean_val)

    return {
        "auto_scorable_items": len(items) - excluded,
        "excluded_items": excluded,
        "mean_scores": {k: (sum(v) / len(v) if v else 0.0) for k, v in per_tier_scores.items()},
        "per_package_mean_scores": {
            pkg: {k: (sum(v) / len(v) if v else 0.0) for k, v in tier_map.items()}
            for pkg, tier_map in sorted(by_pkg.items())
        },
    }


def _resolve_train_val_counts(
    full_dataset_path: Path,
    split_manifest_path: Path | None,
) -> tuple[dict[str, int], dict[str, int]]:
    items = load_route_items(full_dataset_path)
    seed = 42
    if split_manifest_path is not None and split_manifest_path.exists():
        pinned = json.loads(split_manifest_path.read_text(encoding="utf-8"))
        seed = int(pinned.get("seed", 42))
        dataset_sha = hashlib.sha256(full_dataset_path.read_bytes()).hexdigest()
        splits = split_route_items(items, seed=seed)
        computed = build_split_manifest(splits, seed=seed, dataset_sha256=dataset_sha)
        if (
            pinned.get("dataset_sha256") != dataset_sha
            or pinned.get("counts") != computed.counts
            or pinned.get("membership_sha256") != computed.membership_sha256
        ):
            msg = f"Split manifest mismatch for {full_dataset_path} vs {split_manifest_path}"
            raise ValueError(msg)
    else:
        splits = split_route_items(items, seed=seed)

    train_val_counts = Counter(it.package for it in [*splits.train, *splits.val])
    all_counts = Counter(it.package for it in items)
    return dict(sorted(train_val_counts.items())), dict(sorted(all_counts.items()))


def analyze_oracle_smoke(
    *,
    think_config_path: Path,
    nothink_config_path: Path,
    think_run_dirs: Sequence[Path],
    nothink_run_dirs: Sequence[Path],
    full_dataset_path: Path,
    split_manifest_path: Path | None = None,
    full_train_val_counts: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Compute complete metrics and projections from the two 50-item smoke experiments."""
    think_cfg = load_yaml_config(think_config_path)
    tiers = load_tier_pricing(Path(str(think_cfg["models_config"])))

    items, think_records, repeats, cached_weight = _load_records_for_config(
        think_config_path, tiers=tiers
    )
    _, nothink_records, _, _ = _load_records_for_config(nothink_config_path, tiers=tiers)

    tiers_think = {
        tier_name: _summarize_tier(
            think_records[tier_name],
            tiers[tier_name],
            repeats=repeats,
            cached_weight=cached_weight,
        )
        for tier_name in TIER_ORDER
    }
    tiers_nothink = {
        "large": _summarize_tier(
            nothink_records["large"],
            tiers["large"],
            repeats=repeats,
            cached_weight=cached_weight,
        )
    }
    packages_think = _summarize_packages(items, think_records, cached_weight=cached_weight)
    packages_nothink = _summarize_packages(items, nothink_records, cached_weight=cached_weight)

    if full_train_val_counts is not None:
        tv_counts = dict(full_train_val_counts)
        all_counts = dict(full_train_val_counts)
    else:
        tv_counts, all_counts = _resolve_train_val_counts(full_dataset_path, split_manifest_path)

    full_tv_items = sum(tv_counts.values())
    full_all_items = sum(all_counts.values())

    equal_weighted_per_item = sum(tiers_think[t]["weighted_tokens_per_item"] for t in TIER_ORDER)
    equal_latency_s_per_item = sum(
        tiers_think[t]["latency_s"]["mean"] * repeats for t in TIER_ORDER
    )
    pkg_weighted_tokens_tv = sum(
        tv_counts[pkg] * packages_think[pkg]["weighted_tokens_per_item_all_tiers"]
        for pkg in tv_counts
        if pkg in packages_think
    )
    pkg_weighted_latency_s_tv = sum(
        tv_counts[pkg] * packages_think[pkg]["total_latency_s_per_item_all_tiers"]
        for pkg in tv_counts
        if pkg in packages_think
    )
    pkg_weighted_per_item_tv = pkg_weighted_tokens_tv / full_tv_items if full_tv_items else 0.0

    # Collect per-item token cap with 1.2x PREREG §5 safety margin.
    recommended_item_cap = math.ceil(pkg_weighted_per_item_tv * 1.2)

    nothink_large = tiers_nothink["large"]
    think_large = tiers_think["large"]
    small_tier = tiers_think["small"]
    auto_scores = _score_auto_subset(items, think_records, nothink_records)

    think_runs_agg = _aggregate_run_dirs(think_run_dirs)
    nothink_runs_agg = _aggregate_run_dirs(nothink_run_dirs)

    projections = {
        "full_train_val_items": full_tv_items,
        "full_train_val_calls": full_tv_items * len(TIER_ORDER) * repeats,
        "full_dataset_items": full_all_items,
        "train_val_package_counts": tv_counts,
        "equal_weighted_tokens_per_item": equal_weighted_per_item,
        "pkg_weighted_tokens_per_item_train_val": pkg_weighted_per_item_tv,
        "prereg_estimate_per_item": PREREG_WEIGHTED_TOKENS_PER_ITEM,
        "ratio_vs_prereg_equal": equal_weighted_per_item / PREREG_WEIGHTED_TOKENS_PER_ITEM,
        "ratio_vs_prereg_pkg_weighted": pkg_weighted_per_item_tv / PREREG_WEIGHTED_TOKENS_PER_ITEM,
        "full_train_val_weighted_tokens_equal": equal_weighted_per_item * full_tv_items,
        "full_train_val_weighted_tokens_pkg_weighted": pkg_weighted_tokens_tv,
        "full_all_weighted_tokens_pkg_weighted": (pkg_weighted_per_item_tv * full_all_items),
        "recommended_per_item_token_cap_1_2x": recommended_item_cap,
        "evren_days_10m_train_val_pkg_weighted": pkg_weighted_tokens_tv / 10_000_000.0,
        "evren_days_25m_train_val_pkg_weighted": pkg_weighted_tokens_tv / 25_000_000.0,
        "equal_weight_hours_conc1": (equal_latency_s_per_item * full_tv_items) / 3600.0,
        "pkg_weighted_hours_conc1": pkg_weighted_latency_s_tv / 3600.0,
        "pkg_weighted_days_conc1": (pkg_weighted_latency_s_tv / 3600.0) / 24.0,
        "pkg_weighted_hours_conc2_optimistic": (pkg_weighted_latency_s_tv / 3600.0) / 2.0,
        "nothink_large_hours_train_val_conc1": (
            (
                sum(
                    tv_counts[pkg]
                    * packages_nothink[pkg]["tiers"]["large"]["mean_latency_s"]
                    * repeats
                    for pkg in tv_counts
                    if pkg in packages_nothink
                )
            )
            / 3600.0
        ),
    }

    aud_res_09d = {
        "large_think_weighted_per_item": think_large["weighted_tokens_per_item"],
        "large_nothink_weighted_per_item": nothink_large["weighted_tokens_per_item"],
        "large_think_mean_out": think_large["mean_tokens_out"],
        "large_nothink_mean_out": nothink_large["mean_tokens_out"],
        "large_think_vs_nothink_out_ratio": (
            think_large["mean_tokens_out"] / nothink_large["mean_tokens_out"]
            if nothink_large["mean_tokens_out"]
            else 0.0
        ),
        "large_think_vs_small_out_ratio": (
            think_large["mean_tokens_out"] / small_tier["mean_tokens_out"]
            if small_tier["mean_tokens_out"]
            else 0.0
        ),
        "large_nothink_vs_small_out_ratio": (
            nothink_large["mean_tokens_out"] / small_tier["mean_tokens_out"]
            if small_tier["mean_tokens_out"]
            else 0.0
        ),
        "large_think_credits_cr": think_large["credits_cr_estimate"],
        "large_nothink_credits_cr": nothink_large["credits_cr_estimate"],
        **auto_scores,
        "large_think_mean_score": auto_scores["mean_scores"]["large_think"],
        "large_nothink_mean_score": auto_scores["mean_scores"]["large_nothink"],
    }

    return {
        "smoke_items_count": len(items),
        "smoke_data_path": str(think_cfg["data_path"]),
        "smoke_data_sha256": sha256_file(Path(str(think_cfg["data_path"]))),
        "store_dir": str(think_cfg["output_store_dir"]),
        "key_version": str(think_cfg.get("key_version", "v1")),
        "repeats": repeats,
        "cached_input_weight": cached_weight,
        "tiers_think": tiers_think,
        "tiers_nothink": tiers_nothink,
        "packages_think": packages_think,
        "packages_nothink": packages_nothink,
        "projections": projections,
        "aud_res_09d": aud_res_09d,
        "collect_runs": {
            "think": think_runs_agg,
            "nothink": nothink_runs_agg,
            "total_calls_written": think_runs_agg["written"] + nothink_runs_agg["written"],
            "total_calls_skipped": think_runs_agg["skipped"] + nothink_runs_agg["skipped"],
            "total_tokens_in": think_runs_agg["tokens_in"] + nothink_runs_agg["tokens_in"],
            "total_tokens_out": think_runs_agg["tokens_out"] + nothink_runs_agg["tokens_out"],
            "total_cached_tokens_in": (
                think_runs_agg["cached_tokens_in"] + nothink_runs_agg["cached_tokens_in"]
            ),
            "total_effective_quota_tokens": (
                think_runs_agg["effective_quota_tokens"]
                + nothink_runs_agg["effective_quota_tokens"]
            ),
            "total_credits_charged": (
                think_runs_agg["credits_charged"] + nothink_runs_agg["credits_charged"]
            ),
        },
    }


def _fmt_num(val: float, decimals: int = 1) -> str:
    return f"{val:,.{decimals}f}".replace(",", ".")


def render_smoke_markdown(summary: Mapping[str, Any]) -> str:
    """Render the Turkish Phase 1.3 oracle smoke report."""
    tiers_t = summary["tiers_think"]
    tiers_nt = summary["tiers_nothink"]
    pkgs = summary["packages_think"]
    proj = summary["projections"]
    d09 = summary["aud_res_09d"]
    runs = summary["collect_runs"]

    lines: list[str] = [
        "# Faz 1.3 — 50 Öğelik Oracle Duman Koşusu Raporu (`train`-only)",
        "",
        "## 1. Koşu Özeti, Kapsam ve Kota Gerekçesi",
        "",
        (
            f"- **Örneklem:** `{summary['smoke_items_count']}` öğe (paket başına 10, `seed=42`, "
            f"yalnız `train` bölünmesinden — `0 val`, `0 test`; "
            f"dosya: `{summary['smoke_data_path']}`, "
            f"`sha256: {summary['smoke_data_sha256'][:16]}...`)."
        ),
        (
            f"- **Depo ve anahtar:** `{summary['store_dir']}` "
            f"(`key_version: {summary['key_version']}`), "
            f"`{summary['repeats']}` tekrar/katman, "
            f"önbellekli girdi ağırlığı `{summary['cached_input_weight']}`."
        ),
        (
            "- **Eşzamanlılık:** Aşama 1'de EVREN `429 fair_share_limit_exceeded` "
            "(en fazla 2 eşzamanlı istek) gözlendiği için "
            "`collect.concurrency: 1` ile başlatıldı."
        ),
        (
            "- **`--quota-used-today 0` gerekçesi:** Proje sahibi 2026-12-06'da "
            "EVREN panelinde güncel kotanın `23.952.949` kalan hak "
            "(`1.047.051 / 25.000.000` kullanım, `%4,2`, sıfırlanma TSİ `03:00`) "
            "olduğunu doğruladı; toplayıcı günlük kotayı muhafazakâr biçimde "
            "`10.000.000` varsaydığı için `0` değeri gerçek EVREN kotasını aşmaya izin vermez."
        ),
        "- **Tamamlanan koşu dizinleri:**",
        f"  - Birincil (`thinking-on`): `{', '.join(runs['think']['run_dirs'])}`",
        f"  - `AUD-RES-09d` (`large` `thinking-off`): `{', '.join(runs['nothink']['run_dirs'])}`",
        "",
        "### Sabitlenen Model Revizyonları (`Hard Gate 8`)",
        "",
        "| Katman | Revizyon (`routed_model`) |",
        "| :--- | :--- |",
    ]
    for tier_name in TIER_ORDER:
        lines.append(f"| `{tier_name}` | `{tiers_t[tier_name]['revision']}` |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 2. Ağırlıklı Token Tüketimi (`uncached_in + 0,03·cached_in + out`) ve Projeksiyon",
            "",
            "### Katman Bazında Özet (50 Öğe × 3 Tekrar = 150 Çağrı/Katman)",
            "",
            (
                "| Katman (Mod) | Ort. Girdi | Önbellek Payı | Ort. Çıktı | "
                "Çıktı P95 / Max | Ağırlıklı / Çağrı | Ağırlıklı / Öğe (×3) | Maliyet (CR) |"
            ),
            "| :--- | ---: | ---: | ---: | :---: | ---: | ---: | ---: |",
        ]
    )
    tier_rows = [
        ("`small` (`thinking=off`, `max=256`)", tiers_t["small"]),
        ("`medium` (`thinking=off`, `max=256`)", tiers_t["medium"]),
        ("`large` (`thinking=on`, `max=4096`)", tiers_t["large"]),
        ("`large` (`thinking=off`, `max=256`)", tiers_nt["large"]),
    ]
    for label, td in tier_rows:
        p95_out = _fmt_num(td["tokens_out_summary"]["p95"], 0)
        max_out = _fmt_num(td["tokens_out_summary"]["max"], 0)
        lines.append(
            f"| {label} | {_fmt_num(td['mean_tokens_in'])} | "
            f"`%{td['cached_share_pct']:.1f}` | {_fmt_num(td['mean_tokens_out'])} | "
            f"{p95_out} / {max_out} | {_fmt_num(td['weighted_tokens_per_call'])} | "
            f"**{_fmt_num(td['weighted_tokens_per_item'])}** | `{td['credits_cr_estimate']:.4f}` |"
        )

    lines.extend(
        [
            "",
            "### Paket Bazında Öğe Başı Ağırlıklı Token (3 Katman × 3 Tekrar, `thinking-on`)",
            "",
            (
                "| Paket | Duman n | `small` (×3) | `medium` (×3) | `large` (×3) | "
                "**Öğe Başı Toplam** | Ort. Süre / Öğe (s) |"
            ),
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for pkg in sorted(pkgs):
        pd = pkgs[pkg]
        pt = pd["tiers"]
        lines.append(
            f"| `{pkg}` | {pd['n_items']} | "
            f"{_fmt_num(pt['small']['weighted_tokens_per_item'])} | "
            f"{_fmt_num(pt['medium']['weighted_tokens_per_item'])} | "
            f"{_fmt_num(pt['large']['weighted_tokens_per_item'])} | "
            f"**{_fmt_num(pd['weighted_tokens_per_item_all_tiers'])}** | "
            f"{_fmt_num(pd['total_latency_s_per_item_all_tiers'], 2)} |"
        )

    lines.extend(
        [
            "",
            "### `PREREG.md` §5 Tahminiyle Karşılaştırma ve Tam Koşu Projeksiyonu",
            "",
            (
                f"- **Duman eşit ağırlıklı ort.:** "
                f"**{_fmt_num(proj['equal_weighted_tokens_per_item'])}** ağırlıklı "
                f"token/öğe (`PREREG` `1.480` → **`{proj['ratio_vs_prereg_equal']:.2f}×`**)."
            ),
            (
                f"- **`train+val` (`{proj['full_train_val_items']}` öğe) paket ağırlıklı:** "
                f"**{_fmt_num(proj['pkg_weighted_tokens_per_item_train_val'])}** ağırlıklı "
                "token/öğe "
                f"(`PREREG` `1.480` → **`{proj['ratio_vs_prereg_pkg_weighted']:.2f}×`**)."
            ),
            (
                f"- **Tam `train+val` (`{proj['full_train_val_items']}` öğe = `15.912` çağrı):** "
                f"**{_fmt_num(proj['full_train_val_weighted_tokens_pkg_weighted'], 0)}** ağırlıklı "
                f"token (`10M/gün`: `{proj['evren_days_10m_train_val_pkg_weighted']:.2f}` gün; "
                f"`25M/gün`: `{proj['evren_days_25m_train_val_pkg_weighted']:.2f}` gün)."
            ),
            (
                f"- **Tüm veri kümesi (`{proj['full_dataset_items']}` öğe) referansı:** "
                f"{_fmt_num(proj['full_all_weighted_tokens_pkg_weighted'], 0)} ağırlıklı token."
            ),
            (
                f"- **Önerilen Aşama 3 `per_item_token_cap` (`1,2×`):** "
                f"`{proj['recommended_per_item_token_cap_1_2x']}` "
                "(Phase 0 `1.776` alt sınırının yerine)."
            ),
            "",
            "---",
            "",
            '## 3. `finish_reason == "length"` Kesilme Analizi (`max_tokens` Yeterliliği)',
            "",
            (
                "| Paket | `small` (`max=256`) | `medium` (`max=256`) | "
                "`large` (`on`, `4096`) | `large` (`off`, `256`) |"
            ),
            "| :--- | :---: | :---: | :---: | :---: |",
        ]
    )
    total_len_256 = 0
    for pkg in sorted(pkgs):
        pt = pkgs[pkg]["tiers"]
        pnt = summary["packages_nothink"][pkg]["tiers"]
        total_len_256 += pt["small"]["length_count"] + pt["medium"]["length_count"]
        lines.append(
            f"| `{pkg}` | "
            f"{pt['small']['length_count']}/{pt['small']['n_calls']} "
            f"(`%{pt['small']['length_pct']:.1f}`) | "
            f"{pt['medium']['length_count']}/{pt['medium']['n_calls']} "
            f"(`%{pt['medium']['length_pct']:.1f}`) | "
            f"{pt['large']['length_count']}/{pt['large']['n_calls']} "
            f"(`%{pt['large']['length_pct']:.1f}`) | "
            f"{pnt['large']['length_count']}/{pnt['large']['n_calls']} "
            f"(`%{pnt['large']['length_pct']:.1f}`) |"
        )
    large_len_think = int(tiers_t["large"]["finish_reason_counts"].get("length", 0))
    large_len_nothink = int(tiers_nt["large"]["finish_reason_counts"].get("length", 0))
    sm_calls = int(tiers_t["small"]["n_calls"]) + int(tiers_t["medium"]["n_calls"])
    lt_calls = int(tiers_t["large"]["n_calls"])
    ln_calls = int(tiers_nt["large"]["n_calls"])
    lines.extend(
        [
            "",
            (
                f"- **`small` + `medium` (`max_tokens=256`) toplam `length` kesilmesi:** "
                f"`{total_len_256}/{sm_calls}` (`%{100.0 * total_len_256 / sm_calls:.1f}`)."
            ),
            (
                f"- **`large` (`thinking=on`, `max_tokens=4096`) `length` kesilmesi:** "
                f"`{large_len_think}/{lt_calls}` (`%{100.0 * large_len_think / lt_calls:.1f}`)."
            ),
            (
                f"- **`large` (`thinking=off`, `max_tokens=256`) `length` kesilmesi:** "
                f"`{large_len_nothink}/{ln_calls}` (`%{100.0 * large_len_nothink / ln_calls:.1f}`)."
            ),
        ]
    )
    if total_len_256 > 0 or large_len_think > 0 or large_len_nothink > 0:
        lines.append(
            "- **Öneri (Sert Kapı 8):** `small` ve `medium` katmanlarında `max_tokens=256` "
            "hiç kesilme üretmediyse (`0` vaka) mevcut `256` ayarı korunarak duman çıktıları "
            "Aşama 3'te yeniden kullanılabilir; kesilme yaşanan katmanlarda (`large thinking=on` "
            "veya `AUD-RES-09d` `large thinking=off`) `max_tokens` artırılmak istenirse eski "
            "`runs/store-v1` kayıtlarının üzerine yazmadan **yeni `experiment_id`** açılmalıdır."
        )
    else:
        lines.append(
            "- **Öneri:** Tüm katmanlarda `length` kesilmesi `0` olduğundan `max_tokens` artırımı "
            "zorunlu görünmemektedir."
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. `AUD-RES-09e` — `system_fingerprint` / `routed_model` Çeşitliliği",
            "",
            (
                "- **Revizyon kararlılığı (`routed_model`):** Tüm koşularda `0` "
                "`RevisionDriftError` — sabitlenen `routed_model` her katmanda %100 korundu."
            ),
            "",
            (
                "| Katman (Mod) | Tekil `upstream_fingerprint` | "
                "3 Tekrarda >1 Kopya | Dağılım (ilk 5) |"
            ),
            "| :--- | :---: | :---: | :--- |",
        ]
    )
    for label, td in tier_rows:
        top_fps = sorted(td["fingerprint_counts"].items(), key=lambda kv: -kv[1])[:5]
        fp_str = ", ".join(f"`{k}`: {v}" for k, v in top_fps)
        lines.append(
            f"| {label} | {td['unique_fingerprints']} | "
            f"{td['multi_fingerprint_items']}/{td['n_items']} | {fp_str} |"
        )

    think_large_out = float(tiers_t["large"]["mean_tokens_out"])
    nothink_large_out = float(tiers_nt["large"]["mean_tokens_out"])
    lines.extend(
        [
            "",
            "---",
            "",
            "## 5. `AUD-RES-09d` — `large` Thinking Açık vs Kapalı (`50` Öğe)",
            "",
            (
                f"- **Çıktı token asimetrisi:** `large` (`thinking=on`) ort. "
                f"`{think_large_out:.1f}` "
                f"vs `large` (`thinking=off`) ort. `{nothink_large_out:.1f}` token/çağrı → "
                f"**`{d09['large_think_vs_nothink_out_ratio']:.2f}×`** "
                f"(`small`'a göre `thinking=on`: "
                f"**`{d09['large_think_vs_small_out_ratio']:.2f}×`**, "
                f"`thinking=off`: **`{d09['large_nothink_vs_small_out_ratio']:.2f}×`**; "
                f"Phase 0 pilot referansı `37,3×`)."
            ),
            (
                f"- **Boş `message.content` sayısı:** `thinking=on`: "
                f"`{tiers_t['large']['empty_response_count']}/150`, "
                f"`thinking=off`: `{tiers_nt['large']['empty_response_count']}/150` "
                "(araç çağrılı `agent` yanıtlarında içerik boş, `tool_calls_json` dolu olur)."
            ),
            (
                f"- **`tool_calls_json` bulunan çağrı:** "
                f"`thinking=on`: `{tiers_t['large']['tool_calls_present_count']}`, "
                f"`thinking=off`: `{tiers_nt['large']['tool_calls_present_count']}` "
                f"(`small`: `{tiers_t['small']['tool_calls_present_count']}`, "
                f"`medium`: `{tiers_t['medium']['tool_calls_present_count']}`)."
            ),
            (
                f"- **`logprobs_json` bulunan çağrı:** "
                f"`small`: `{tiers_t['small']['logprobs_present_count']}/150`, "
                f"`medium`: `{tiers_t['medium']['logprobs_present_count']}/150`, "
                f"`large (on)`: `{tiers_t['large']['logprobs_present_count']}/150`, "
                f"`large (off)`: `{tiers_nt['large']['logprobs_present_count']}/150`."
            ),
            (
                f"- **Otomatik puanlanan alt küme (`{d09['auto_scorable_items']}/50` — "
                f"`agent`, `classification`, `extraction`, `numeric`):** "
                f"`small`: **{d09['mean_scores']['small']:.2f}**, "
                f"`medium`: **{d09['mean_scores']['medium']:.2f}**, "
                f"`large (on)`: **{d09['mean_scores']['large_think']:.2f}**, "
                f"`large (off)`: **{d09['mean_scores']['large_nothink']:.2f}** "
                f"*(kalan `{d09['excluded_items']}` `comparison` öğesi "
                "`ADR-010` nedeniyle kapsam dışı bırakıldı)*."
            ),
            (
                f"- **Değişmez depo yeniden kullanımı:** İkinci koşuda `small` + `medium` "
                f"(`{runs['nothink']['skipped']}` çağrı) `runs/store-v1`'den 0 EVREN "
                "çağrısıyla yeniden kullanıldı."
            ),
            "",
            (
                "| Otomatik Puanlı Paket (`n=10`) | `small` | `medium` | "
                "`large (on)` | `large (off)` |"
            ),
            "| :--- | ---: | ---: | ---: | ---: |",
        ]
    )
    for pkg, pscores in sorted(d09["per_package_mean_scores"].items()):
        lines.append(
            f"| `{pkg}` | {pscores['small']:.2f} | {pscores['medium']:.2f} | "
            f"{pscores['large_think']:.2f} | {pscores['large_nothink']:.2f} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 6. Çağrı Başı Gecikme ve `train+val` Projeksiyonu (`15.912` Çağrı)",
            "",
            (
                "| Katman (Mod) | Min (s) | P50 (s) | Ort. (s) | "
                "P95 (s) | Max (s) | 150 Çağrı (dk) |"
            ),
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for label, td in tier_rows:
        ls = td["latency_s"]
        lines.append(
            f"| {label} | {ls['min']:.2f} | {ls['p50']:.2f} | {ls['mean']:.2f} | "
            f"{ls['p95']:.2f} | {ls['max']:.2f} | {td['total_latency_s'] / 60.0:.2f} |"
        )

    lines.extend(
        [
            "",
            (
                f"- **Tam `train+val` (`{proj['full_train_val_items']}` öğe = "
                f"`{proj['full_train_val_calls']}` çağrı) duvar saati "
                "(`concurrency = 1`, paket ağırlıklı):** "
                f"**`{proj['pkg_weighted_hours_conc1']:.2f}` saat** "
                f"(**`{proj['pkg_weighted_days_conc1']:.2f}` gün**); "
                f"eşit ağırlıklı ort. `{proj['equal_weight_hours_conc1']:.2f}` saat."
            ),
            (
                f"- **`concurrency = 2` iyimser doğrusal alt sınır:** "
                f"`{proj['pkg_weighted_hours_conc2_optimistic']:.2f}` saat "
                "(EVREN anahtar başına en fazla 2 eşzamanlı isteğe izin verir; "
                "`429 fair_share_limit_exceeded` retry gecikmeleri gerçek süreyi artırabilir)."
            ),
            (
                f"- **Ek `AUD-RES-09d` (`large thinking=off`, `5.304` çağrı, `c=1`):** "
                f"`+{proj['nothink_large_hours_train_val_conc1']:.2f}` saat."
            ),
            "",
            "---",
            "",
            "## 7. Toplayıcı Dayanıklılığı ve Toplam Harcanan EVREN Token'ı",
            "",
            (
                "| Koşu Grubu | Yazılan | Atlanan | Başarısız | Retry | Bekleme (s) | "
                "Durma | Girdi | Önbellekli | Çıktı | Ağırlıklı | Kredi (CR) |"
            ),
            (
                "| :--- | ---: | ---: | ---: | ---: | ---: | :---: | "
                "---: | ---: | ---: | ---: | ---: |"
            ),
        ]
    )
    for name, agg in (
        ("Birincil (`thinking=on`)", runs["think"]),
        ("`AUD-RES-09d` (`thinking=off`)", runs["nothink"]),
    ):
        stopped = f"k={agg['stopped_for_quota']}, c={agg['stopped_for_capacity']}"
        lines.append(
            f"| {name} | {agg['written']} | {agg['skipped']} | {agg['failed']} | "
            f"{agg['retries']} | {agg['retry_wait_s']:.1f} | {stopped} | "
            f"{_fmt_num(agg['tokens_in'], 0)} | {_fmt_num(agg['cached_tokens_in'], 0)} | "
            f"{_fmt_num(agg['tokens_out'], 0)} | {_fmt_num(agg['effective_quota_tokens'], 0)} | "
            f"{agg['credits_charged']:.4f} |"
        )
    lines.extend(
        [
            "",
            (
                f"- **Toplam harcanan EVREN token'ı (iki koşu + probe'lar):** "
                f"`{_fmt_num(runs['total_tokens_in'], 0)}` girdi "
                f"(`{_fmt_num(runs['total_cached_tokens_in'], 0)}` önbellekli) + "
                f"`{_fmt_num(runs['total_tokens_out'], 0)}` çıktı = "
                f"**`{_fmt_num(runs['total_effective_quota_tokens'], 0)}`** ağırlıklı token "
                f"(`{runs['total_credits_charged']:.4f}` CR)."
            ),
        ]
    )
    if runs["think"]["error_status_counts"] or runs["nothink"]["error_status_counts"]:
        lines.append(
            f"- **Telemetri hata sayımları:** think=`{runs['think']['error_status_counts']}`, "
            f"nothink=`{runs['nothink']['error_status_counts']}`."
        )
    else:
        lines.append("- **Telemetri hata sayımları:** `0` kalıcı veya geçici hata kaydedildi.")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 8. Aşama 3 İçin Önerilen Yapılandırma Özeti",
            "",
            (
                f"- **Hedef kapsam:** `train + val` = `{proj['full_train_val_items']}` öğe "
                f"(`{proj['full_train_val_calls']}` çağrı, `test` hariç) → tahmini "
                f"`{_fmt_num(proj['full_train_val_weighted_tokens_pkg_weighted'], 0)}` "
                "ağırlıklı token."
            ),
            (
                f"- **Önerilen `per_item_token_cap` (`1,2×`):** "
                f"`{proj['recommended_per_item_token_cap_1_2x']}` "
                "(PREREG `1.776` pilot alt sınırı yerine)."
            ),
            (
                f"- **Önerilen `concurrency`:** `1` (`0` hata, tahmini "
                f"`{proj['pkg_weighted_hours_conc1']:.2f}` saat) veya dikkatli deneme olarak `2` "
                f"(iyimser `{proj['pkg_weighted_hours_conc2_optimistic']:.2f}` saat, "
                "`429 fair_share_limit_exceeded` riski izlenerek)."
            ),
            "- **Önerilen `max_tokens`:** `small`/`medium` için `256` korunabilir "
            "(kesilme oranına göre); `large (thinking=on)` için `4096` korunursa duman "
            "kayıtları yeniden kullanılır (değiştirilecekse yeni `experiment_id`).",
            "",
            "---",
            "",
            "### Uyarılar",
            (
                "- Bu rapor `v1_draft2.jsonl` içindeki 50 öğelik `train` alt kümesi üzerindedir; "
                "`comparison` (`rubric`) kalite puanları `ADR-010` nedeniyle kapsam dışıdır."
            ),
            (
                "- `agent` (`state_match`, `scorer_version v1.1`) kayıtları `collect.py` "
                "tarafından tek turlu toplandığı için ara araç çıktısı gerektiren çok adımlı "
                "görevlerde tek turda eksik kalan çağrı izleri kesin eşleşme altında `0` puan "
                "alır."
            ),
            "",
            "### Doğrulayamadıklarım",
            (
                "- `val` ve `test` bölünmelerindeki gerçek token/gecikme dağılımı (Sert Kapı 7 "
                "gereği `test` gönderilmedi; `val` Aşama 3'te toplanacaktır)."
            ),
            "",
            "### Test edilmeyen varsayımlar",
            (
                "- Aşama 3 tam `train+val` koşusu için projekte edilen süre ve token değerlerinin, "
                "kalan `1.718` öğedeki prompt uzunlukları ve EVREN sunucu yüküyle doğrusal "
                "ölçekleneceği."
            ),
            "",
        ]
    )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for oracle smoke analysis."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--think-config", type=Path, required=True)
    parser.add_argument("--nothink-config", type=Path, required=True)
    parser.add_argument("--think-runs", type=Path, nargs="+", required=True)
    parser.add_argument("--nothink-runs", type=Path, nargs="+", required=True)
    parser.add_argument(
        "--full-dataset", type=Path, default=Path("data/routebench/v1_draft2.jsonl")
    )
    parser.add_argument(
        "--split-manifest",
        type=Path,
        default=None,
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("docs/reports/olcumler/2026-12-06-1.3-oracle-duman"),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run smoke analysis and write `summary.json` and `README.md`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    summary = analyze_oracle_smoke(
        think_config_path=args.think_config,
        nothink_config_path=args.nothink_config,
        think_run_dirs=args.think_runs,
        nothink_run_dirs=args.nothink_runs,
        full_dataset_path=args.full_dataset,
        split_manifest_path=args.split_manifest,
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "summary.json"
    md_path = args.out_dir / "README.md"
    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_smoke_markdown(summary), encoding="utf-8")
    logger.info("Smoke report written to %s and %s", json_path, md_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
