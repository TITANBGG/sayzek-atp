"""Pilot analysis: 2/3 oracle labels, per-tier accuracy and B0/B1 discordance from the store.

Reads only the immutable store (no model calls), so it is part of L1 reproduction.
Usage: ``uv run python scripts/pilot_report.py --config <exp.yaml> --run-dir runs/collect-...``
"""

import argparse
import json
import logging
import statistics
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from sayzek.config import load_yaml_config
from sayzek.scoring.oracle import (
    DEFAULT_SCORER_THRESHOLDS,
    UNSOLVABLE,
    Discordance,
    is_sufficient,
    oracle_label,
    paired_discordance,
    threshold_for_scorer,
)
from sayzek.sim import (
    RouteItem,
    TierPricing,
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
    parse_key_version,
    resolve_output_key,
    score_item,
)
from sayzek.store import ImmutableParquetStore, KeyVersion, OutputRecord

logger = logging.getLogger(__name__)

TIER_ORDER = ("small", "medium", "large")
REPEATS = 3


class ItemRow(BaseModel):
    """Oracle verdict and per-tier repeat scores for one item."""

    item_id: str
    package: str
    difficulty: str | None
    threshold: float = 100.0
    scores: dict[str, list[float]]
    sufficient: dict[str, bool]
    label: str
    non_monotonic: bool


class TierRow(BaseModel):
    """Per-tier aggregate over all complete items."""

    tier: str
    model: str
    revision: str
    accuracy_repeat0: float
    accuracy_all_repeats: float
    sufficient_rate: float
    tokens_in: int
    tokens_out: int
    latency_p50_ms: float
    latency_p95_ms: float
    by_package_repeat0: dict[str, float]


class PilotReport(BaseModel):
    """Full pilot report."""

    correct_threshold: float | None = None
    scorer_thresholds: dict[str, float] = Field(
        default_factory=lambda: dict(DEFAULT_SCORER_THRESHOLDS)
    )
    n_items: int
    missing: int
    n_unsolvable: int
    n_non_monotonic: int
    label_counts: dict[str, int]
    label_counts_by_package: dict[str, dict[str, int]]
    discordance_b0_b1: Discordance
    tiers: list[TierRow]
    items: list[ItemRow]


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    pos = (pct / 100.0) * (len(ordered) - 1)
    lo, hi = int(pos), min(int(pos) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def build_report(
    items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: dict[str, TierPricing],
    tier_order: Sequence[str] = TIER_ORDER,
    *,
    sampling_params: dict[str, Any],
    tier_sampling_params: dict[str, dict[str, Any]] | None = None,
    correct_threshold: float | None = None,
    scorer_thresholds: Mapping[str, float] | None = None,
    key_version: KeyVersion = "v0",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
) -> PilotReport:
    """Score stored outputs and apply the 2/3 oracle rule; incomplete items are excluded."""
    resolved_thresholds = (
        dict(scorer_thresholds)
        if scorer_thresholds is not None
        else dict(DEFAULT_SCORER_THRESHOLDS)
    )
    rows: list[ItemRow] = []
    records: dict[str, list[OutputRecord]] = defaultdict(list)
    missing = 0
    for item in items:
        item_threshold = (
            correct_threshold
            if correct_threshold is not None
            else threshold_for_scorer(item.scorer_type, resolved_thresholds)
        )
        per_tier: dict[str, list[OutputRecord]] = {}
        for tier in tier_order:
            outputs = [
                store.get(
                    resolve_output_key(
                        key_version=key_version,
                        item=item,
                        tier=tiers[tier],
                        model_revision=tiers[tier].revision,
                        sampling_params=sampling_params,
                        repeat_idx=r,
                        tier_sampling_params=(tier_sampling_params or {}).get(tier),
                        default_body=default_body,
                        base_seed=base_seed,
                        request_logprobs=request_logprobs,
                        top_logprobs=top_logprobs,
                    )
                )
                for r in range(REPEATS)
            ]
            if any(o is None for o in outputs):
                break
            per_tier[tier] = [o for o in outputs if o is not None]
        if len(per_tier) != len(tier_order):
            missing += 1
            continue
        scores = {
            tier: [score_item(item, o.response_text) for o in outs]
            for tier, outs in per_tier.items()
        }
        sufficient = {
            tier: is_sufficient(s, correct_threshold=item_threshold) for tier, s in scores.items()
        }
        verdict = oracle_label(sufficient, tier_order)
        rows.append(
            ItemRow(
                item_id=item.item_id,
                package=item.package,
                difficulty=item.difficulty,
                threshold=item_threshold,
                scores=scores,
                sufficient=sufficient,
                label=verdict.label,
                non_monotonic=verdict.non_monotonic,
            )
        )
        for tier, outs in per_tier.items():
            records[tier].extend(outs)

    def correct(row: ItemRow, tier: str, repeat: int = 0) -> bool:
        return row.scores[tier][repeat] >= row.threshold

    def pct(part: float, whole: float) -> float:
        return 100.0 * part / whole if whole else 0.0

    tier_rows: list[TierRow] = []
    for tier in tier_order:
        by_package: dict[str, list[bool]] = defaultdict(list)
        for row in rows:
            by_package[row.package].append(correct(row, tier))
        all_checks = [s >= row.threshold for row in rows for s in row.scores[tier]]
        latencies = [o.latency_ms for o in records[tier]]
        tier_rows.append(
            TierRow(
                tier=tier,
                model=tiers[tier].name,
                revision=tiers[tier].revision,
                accuracy_repeat0=pct(sum(correct(r, tier) for r in rows), len(rows)),
                accuracy_all_repeats=pct(sum(all_checks), len(all_checks)),
                sufficient_rate=pct(sum(r.sufficient[tier] for r in rows), len(rows)),
                tokens_in=sum(o.tokens_in for o in records[tier]),
                tokens_out=sum(o.tokens_out for o in records[tier]),
                latency_p50_ms=statistics.median(latencies) if latencies else 0.0,
                latency_p95_ms=_percentile(latencies, 95.0),
                by_package_repeat0={p: pct(sum(v), len(v)) for p, v in sorted(by_package.items())},
            )
        )

    by_package_labels: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        by_package_labels[row.package][row.label] += 1
    first, last = tier_order[0], tier_order[-1]
    return PilotReport(
        correct_threshold=correct_threshold,
        scorer_thresholds=resolved_thresholds,
        n_items=len(rows),
        missing=missing,
        n_unsolvable=sum(r.label == UNSOLVABLE for r in rows),
        n_non_monotonic=sum(r.non_monotonic for r in rows),
        label_counts=dict(Counter(r.label for r in rows)),
        label_counts_by_package={p: dict(c) for p, c in sorted(by_package_labels.items())},
        discordance_b0_b1=paired_discordance(
            [correct(r, first) for r in rows], [correct(r, last) for r in rows]
        ),
        tiers=tier_rows,
        items=rows,
    )


def render_markdown(report: PilotReport) -> str:
    """Render a Turkish markdown summary of the pilot report."""
    labels = ["small", "medium", "large", UNSOLVABLE]
    if report.correct_threshold is not None:
        thresh_line = (
            f"- Doğruluk eşiği: skor ≥ {report.correct_threshold:g} (0–100); "
            "yeterlilik: 3 tekrarın en az 2'si doğru."
        )
    else:
        thresh_summary = ", ".join(
            f"`{name}` ≥ {val:g}" for name, val in sorted(report.scorer_thresholds.items())
        )
        thresh_line = (
            f"- Doğruluk eşiği (görev türüne göre, PREREG §2): {thresh_summary}; "
            "yeterlilik: 3 tekrarın en az 2'si doğru."
        )
    lines = [
        "# Mikro Pilot · Oracle ve Katman Sonuçları",
        "",
        thresh_line,
        f"- Tam öğe: {report.n_items}; eksik çıktılı (hariç tutulan): {report.missing}.",
        f"- Çözülemez (`unsolvable`): {report.n_unsolvable}; monoton olmayan: "
        f"{report.n_non_monotonic}.",
        f"- B0/B1 uyuşmazlığı (tekrar 0): {report.discordance_b0_b1.rate:.3f} "
        f"(yalnız küçük doğru: {report.discordance_b0_b1.only_a}, yalnız büyük doğru: "
        f"{report.discordance_b0_b1.only_b}, n={report.discordance_b0_b1.n}).",
        "",
        "## Katmanlar",
        "",
        "| Katman | Model | Doğruluk (tekrar 0) | Doğruluk (tüm tekrarlar) | Yeterli oranı | "
        "Token girdi/çıktı | Gecikme P50/P95 (ms, tek koşu) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for t in report.tiers:
        lines.append(
            f"| {t.tier} | `{t.model}` | {t.accuracy_repeat0:.1f} | "
            f"{t.accuracy_all_repeats:.1f} | {t.sufficient_rate:.1f} | "
            f"{t.tokens_in}/{t.tokens_out} | {t.latency_p50_ms:.0f}/{t.latency_p95_ms:.0f} |"
        )
    packages = sorted({p for t in report.tiers for p in t.by_package_repeat0})
    lines += [
        "",
        "## Paket bazında doğruluk (tekrar 0)",
        "",
        "| Paket | " + " | ".join(t.tier for t in report.tiers) + " |",
        "| :--- | " + " | ".join("---:" for _ in report.tiers) + " |",
    ]
    for p in packages:
        cells = " | ".join(f"{t.by_package_repeat0.get(p, 0.0):.1f}" for t in report.tiers)
        lines.append(f"| {p} | {cells} |")
    lines += [
        "",
        "## Oracle etiket dağılımı",
        "",
        "| Paket | " + " | ".join(labels) + " |",
        "| :--- | " + " | ".join("---:" for _ in labels) + " |",
    ]
    for p, counts in report.label_counts_by_package.items():
        lines.append(f"| {p} | " + " | ".join(str(counts.get(lbl, 0)) for lbl in labels) + " |")
    lines.append(
        "| **toplam** | "
        + " | ".join(str(report.label_counts.get(lbl, 0)) for lbl in labels)
        + " |"
    )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: read config + collect manifest, write `tables/pilot_oracle.{md,json}`."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True, help="collect-* run directory")
    parser.add_argument("--correct-threshold", type=float, default=None)
    args = parser.parse_args(argv)

    cfg = load_yaml_config(args.config)
    manifest_text = (args.run_dir / "manifest.json").read_text(encoding="utf-8")
    manifest: dict[str, Any] = json.loads(manifest_text)
    key_version = parse_key_version(manifest.get("key_version", "v0"))
    store_dir = Path(str(manifest.get("store_path") or cfg["output_store_dir"]))
    raw_server_settings = manifest.get("server_settings")
    server_settings: dict[str, Any] = (
        {str(k): v for k, v in raw_server_settings.items()}
        if isinstance(raw_server_settings, Mapping)
        else {}
    )
    default_body_raw = server_settings.get("default_body")
    default_body = (
        {str(k): v for k, v in default_body_raw.items()}
        if isinstance(default_body_raw, Mapping)
        else None
    )
    tier_extra_raw = server_settings.get("tier_extra_body")
    tier_extra_map = (
        {str(k): v for k, v in tier_extra_raw.items()}
        if isinstance(tier_extra_raw, Mapping)
        else {}
    )
    config_tiers = (
        load_tier_pricing(Path(str(cfg["models_config"])))
        if key_version == "v1" and not tier_extra_map and "models_config" in cfg
        else {}
    )
    raw_collect = cfg.get("collect")
    collect_cfg: dict[str, Any] = (
        {str(k): v for k, v in raw_collect.items()} if isinstance(raw_collect, Mapping) else {}
    )
    base_seed = int(manifest.get("seed", cfg.get("seed", 42)))
    request_logprobs = bool(
        server_settings.get("request_logprobs", collect_cfg.get("request_logprobs", True))
    )
    raw_top_lp = server_settings.get("top_logprobs", collect_cfg.get("top_logprobs", 5))
    top_logprobs = int(raw_top_lp if raw_top_lp is not None else 5)
    tiers: dict[str, TierPricing] = {}
    for m in manifest["models"]:
        tier_name = str(m["tier"])
        raw_te = tier_extra_map.get(tier_name)
        tier_extra = (
            {str(k): v for k, v in raw_te.items()}
            if isinstance(raw_te, Mapping)
            else (dict(config_tiers[tier_name].extra_body) if tier_name in config_tiers else {})
        )
        tiers[tier_name] = TierPricing(
            tier=tier_name,
            name=str(m["name"]),
            revision=str(m["revision"]),
            extra_body=tier_extra,
        )
    sampling_params, tier_sampling_params = load_sampling_config(cfg, args.config)
    report = build_report(
        load_route_items(Path(str(cfg["data_path"]))),
        ImmutableParquetStore(store_dir),
        tiers,
        [t for t in TIER_ORDER if t in tiers],
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        correct_threshold=args.correct_threshold,
        key_version=key_version,
        default_body=default_body,
        base_seed=base_seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
    )
    out_dir = args.run_dir / "tables"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "pilot_oracle.md").write_text(render_markdown(report), encoding="utf-8")
    (out_dir / "pilot_oracle.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    logger.info("Pilot report written to %s", out_dir)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
