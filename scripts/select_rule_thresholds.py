"""CLI for train-only RuleRouter threshold grid selection (Kart H, Karar 3 = A)."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path

from sayzek.config import load_yaml_config
from sayzek.gateway.app import load_runtime_config
from sayzek.scoring.oracle import OracleLabel
from sayzek.sim import split_route_items
from sayzek.sim.b0_b1 import (
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
    parse_key_version,
)
from sayzek.sim.baselines import ScoreOverrides
from sayzek.sim.calibration import (
    RuleRouterThresholdSelection,
    ensure_non_test_items,
    select_rule_router_thresholds_on_dev,
)
from sayzek.store import DEFAULT_V1_STORE_DIR, ImmutableParquetStore

logger = logging.getLogger(__name__)


def _load_oracle_labels(path: Path) -> dict[str, OracleLabel]:
    labels: dict[str, OracleLabel] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        row = json.loads(stripped)
        if row.get("status") != "labeled" or not row.get("oracle_label"):
            continue
        labels[str(row["item_id"])] = OracleLabel(
            label=str(row["oracle_label"]),
            non_monotonic=bool(row.get("non_monotonic", False)),
        )
    return labels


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


def _render_markdown(sel: RuleRouterThresholdSelection) -> str:
    lines = [
        "# Kart H — `RuleRouter` Eşik Seçimi (`train`-only, Karar 3 = A)",
        "",
        f"- **Değerlendirilen `train` öğesi:** `{sel.n_evaluated}` "
        f"(çözülemez hariç tutulan: `{sel.n_excluded_unsolvable}`, ertelenen: `{sel.n_deferred}`)",
        f"- **B1 (`large`) referans:** `{sel.b1_mean_score:.2f}` "
        f"(maliyet `{sel.b1_total_cost_usd:.6f}` CR, `δ_max = {sel.margin_points}`)",
        f"- **Seçilen eşikler:** `small_threshold = {sel.selected_small_threshold:.2f}`, "
        f"`medium_threshold = {sel.selected_medium_threshold:.2f}` "
        f"(`meets_margin={sel.meets_margin}`)",
        f"- **Seçilen nokta:** skor `{sel.selected_point.mean_score:.2f}`, "
        f"maliyet `{sel.selected_point.total_cost_usd:.6f}` CR, "
        f"katman dağılımı `{sel.selected_point.tier_counts}`",
        "",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for train-only RuleRouter threshold grid search."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--oracle-labels", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, default=Path("runs/rule-thresholds"))
    parser.add_argument("--split-seed", type=int, default=42)
    parser.add_argument("--margin-points", type=float, default=3.0)
    parser.add_argument("--score-overrides", type=Path, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Select `RuleRouter` thresholds strictly on `splits.train` (Hard Gate 7)."""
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
    ensure_non_test_items(splits.train, splits.test)
    oracle_labels = _load_oracle_labels(args.oracle_labels)
    overrides = _load_overrides(args.score_overrides)

    sel = select_rule_router_thresholds_on_dev(
        splits.train,
        store,
        tiers,
        oracle_labels=oracle_labels,
        models_yaml=models_path,
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        margin_points=args.margin_points,
        score_overrides=overrides,
        key_version=key_version,
        default_body=runtime_cfg.default_body,
        base_seed=seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
        test_items=splits.test,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    with (args.out_dir / "rule_threshold_selection.json").open(
        "w", encoding="utf-8", newline="\n"
    ) as handle:
        handle.write(sel.model_dump_json(indent=2) + "\n")
    with (args.out_dir / "rule_threshold_selection.md").open(
        "w", encoding="utf-8", newline="\n"
    ) as handle:
        handle.write(_render_markdown(sel))
    logger.info(
        "RuleRouter thresholds selected: small=%.2f medium=%.2f (meets_margin=%s) -> %s",
        sel.selected_small_threshold,
        sel.selected_medium_threshold,
        sel.meets_margin,
        args.out_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
