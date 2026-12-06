"""CLI for Hard-Gate-7 dev temperature/threshold calibration and val cost evaluation."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path

from sayzek.config import load_yaml_config
from sayzek.gateway.app import load_runtime_config
from sayzek.sim import split_route_items
from sayzek.sim.b0_b1 import (
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
    parse_key_version,
)
from sayzek.sim.baselines import ScoreOverrides
from sayzek.sim.calibration import (
    CascadeThresholdSelection,
    TierCalibrationReport,
    ValCalibrationReport,
    calibrate_non_large_temperatures,
    ensure_non_test_items,
    evaluate_val_with_cost_model,
    select_cascade_threshold_on_dev,
)
from sayzek.store import DEFAULT_V1_STORE_DIR, ImmutableParquetStore

logger = logging.getLogger(__name__)


def _load_overrides(path: Path | None) -> ScoreOverrides | None:
    if path is None:
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        msg = f"Expected JSON list in {path}"
        raise ValueError(msg)
    return {
        (str(row["item_id"]), str(row["tier"]), int(row["repeat_idx"])): float(row["score"])
        for row in raw
    }


def _render_markdown(
    temp_cals: Mapping[str, TierCalibrationReport],
    thresh_sel: CascadeThresholdSelection,
    val_rep: ValCalibrationReport,
) -> str:
    lines = [
        "# Faz 1.4–1.6 `dev` Kalibrasyon ve `val` Maliyet Modeli Raporu",
        "",
        f"- **Sert Kapı 7 doğrulaması (`test` çakışması):** `{val_rep.hard_gate_7_test_overlap}`",
    ]
    for tier_name, temp_cal in temp_cals.items():
        lines.append(
            f"- **Sıcaklık kalibrasyonu (`{tier_name}`, `n={temp_cal.n_calibrated}`, "
            f"eksik logprob=`{temp_cal.n_missing_logprobs}`, ertelenen=`{temp_cal.n_deferred}`):** "
            f"`T = {temp_cal.selected_temperature}`, "
            f"ECE `{temp_cal.ece_before:.4f}` → `{temp_cal.ece_after:.4f}`"
        )
    lines.extend(
        [
            (
                f"- **`dev` Cascade eşik seçimi (`δ_max = {thresh_sel.margin_points}`):** "
                f"`τ = {thresh_sel.selected_threshold:.2f}` "
                f"(`meets_margin={thresh_sel.meets_margin}`, B1=`{thresh_sel.b1_mean_score:.2f}`)"
            ),
            "",
            "## `val` Politika Özeti (Trafik Ağırlıklı Karışım)",
            "",
            "| Politika | Ortalama Skor | Öğe Başı Maliyet (CR) | 1M Token Başı (CR) |",
            "| :--- | ---: | ---: | ---: |",
        ]
    )
    for name, mix in sorted(val_rep.mix_summaries.items()):
        lines.append(
            f"| `{name}` | {mix.mean_score:.2f} | {mix.cost_per_item_usd:.6f} | "
            f"{mix.cost_per_1m_tokens_usd:.4f} |"
        )
    lines.append("")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for Hard-Gate-7 dev calibration & val evaluation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, default=Path("runs/dev-calibration"))
    parser.add_argument("--split-seed", type=int, default=42)
    parser.add_argument("--score-overrides", type=Path, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Calibrate temperature & threshold on `train`/`dev` and evaluate cost/quality on `val`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    cfg = load_yaml_config(args.config)
    models_path = Path(str(cfg["models_config"]))
    store = ImmutableParquetStore(Path(str(cfg.get("output_store_dir", DEFAULT_V1_STORE_DIR))))
    key_version = parse_key_version(cfg.get("key_version", "v1"))
    seed = int(cfg.get("seed", 42))
    sampling_params, tier_sampling_params = load_sampling_config(cfg, args.config)
    raw_collect = cfg.get("collect")
    collect_cfg = raw_collect if isinstance(raw_collect, Mapping) else {}
    request_logprobs = bool(collect_cfg.get("request_logprobs", True))
    top_logprobs = int(collect_cfg.get("top_logprobs", 5))

    runtime_cfg = load_runtime_config(
        gateway_yaml=Path("no-gateway.yaml"),
        models_yaml=models_path,
    )
    tiers = load_tier_pricing(models_path)
    splits = split_route_items(load_route_items(args.dataset), seed=args.split_seed)
    ensure_non_test_items([*splits.train, *splits.val], splits.test)
    overrides = _load_overrides(args.score_overrides)

    temp_cals = calibrate_non_large_temperatures(
        splits.train,
        store,
        tiers,
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        score_overrides=overrides,
        key_version=key_version,
        default_body=runtime_cfg.default_body,
        base_seed=seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
        test_items=splits.test,
    )
    temps_by_tier = {t: rep.selected_temperature for t, rep in temp_cals.items()}
    thresh_sel = select_cascade_threshold_on_dev(
        splits.train,
        store,
        tiers,
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        temperatures_by_tier=temps_by_tier,
        score_overrides=overrides,
        key_version=key_version,
        default_body=runtime_cfg.default_body,
        base_seed=seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
        test_items=splits.test,
    )
    val_rep = evaluate_val_with_cost_model(
        splits.val,
        store,
        tiers,
        models_yaml=models_path,
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        temperatures_by_tier=temps_by_tier,
        selected_threshold=thresh_sel.selected_threshold,
        score_overrides=overrides,
        key_version=key_version,
        default_body=runtime_cfg.default_body,
        base_seed=seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
        test_items=splits.test,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    primary_cal = next(iter(temp_cals.values()))
    payload = {
        "hard_gate_7_test_overlap": val_rep.hard_gate_7_test_overlap,
        "temperature_calibration": primary_cal.model_dump(mode="json"),
        "temperature_calibrations": {
            t: rep.model_dump(mode="json") for t, rep in temp_cals.items()
        },
        "cascade_threshold_selection": thresh_sel.model_dump(mode="json"),
        "val_evaluation": val_rep.model_dump(mode="json"),
    }
    with (args.out_dir / "calibration_report.json").open(
        "w", encoding="utf-8", newline="\n"
    ) as handle:
        handle.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    with (args.out_dir / "calibration_report.md").open(
        "w", encoding="utf-8", newline="\n"
    ) as handle:
        handle.write(_render_markdown(temp_cals, thresh_sel, val_rep))
    logger.info("Calibration report written to %s", args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
