"""Compute Faz 0.15 power analysis and ~9,900-call oracle budget from pilot reports."""

import argparse
import json
import logging
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from sayzek.sim import load_tier_pricing
from sayzek.stats import (
    build_deff_budget_grid,
    estimate_oracle_budget,
    paired_non_inferiority_power,
)

logger = logging.getLogger(__name__)


def analyze_pilot_report(
    pilot_json_path: Path,
    models_config: Path,
    *,
    n_items: int = 900,
    repeats: int = 3,
    margin_points: float = 3.0,
    planned_test_size: int = 360,
    daily_token_quota: int = 10_000_000,
    n_packages: int = 5,
) -> dict[str, Any]:
    """Analyze one `pilot_oracle.json` file for sample-size power and compute budget."""
    data = json.loads(pilot_json_path.read_text(encoding="utf-8"))
    items = data.get("items", [])
    n_pilot = int(data.get("n_items", len(items)))
    if not items or n_pilot < 1:
        msg = f"No complete items found in {pilot_json_path}"
        raise ValueError(msg)

    small_scores = [float(item["scores"]["small"][0]) for item in items]
    large_scores = [float(item["scores"]["large"][0]) for item in items]
    power_res = paired_non_inferiority_power(
        small_scores,
        large_scores,
        margin_points=margin_points,
        planned_test_size=planned_test_size,
    )

    pilot_repeats = len(items[0]["scores"]["small"])
    calls_per_tier_pilot = n_pilot * pilot_repeats
    tier_mean_tokens: dict[str, tuple[float, float]] = {}
    for tier_row in data["tiers"]:
        tier_name = str(tier_row["tier"])
        mean_in = float(tier_row["tokens_in"]) / calls_per_tier_pilot
        mean_out = float(tier_row["tokens_out"]) / calls_per_tier_pilot
        tier_mean_tokens[tier_name] = (mean_in, mean_out)

    pricing = load_tier_pricing(models_config)
    tier_prices = {
        name: (t.price_per_1m_in_usd, t.price_per_1m_out_usd) for name, t in pricing.items()
    }
    budget_res = estimate_oracle_budget(
        tier_mean_tokens=tier_mean_tokens,
        tier_prices_per_1m=tier_prices,
        n_items=n_items,
        repeats=repeats,
        daily_token_quota=daily_token_quota,
    )
    deff_grid = build_deff_budget_grid(
        small_scores,
        large_scores,
        margin_points=margin_points,
        n_tiers=3,
        repeats=repeats,
        n_packages=n_packages,
        tier_mean_tokens=tier_mean_tokens,
        daily_token_quota=daily_token_quota,
    )

    return {
        "pilot_json": pilot_json_path.as_posix(),
        "n_items": n_items,
        "repeats": repeats,
        "n_packages": n_packages,
        "tier_mean_tokens_per_call": {
            k: {"in": round(v[0], 2), "out": round(v[1], 2)} for k, v in tier_mean_tokens.items()
        },
        "power": asdict(power_res),
        "budget": asdict(budget_res),
        "deff_budget_grid": [asdict(row) for row in deff_grid],
    }


def render_markdown(analyses: list[dict[str, Any]]) -> str:
    """Render Markdown summary tables for power analysis and compute budget."""
    first = analyses[0] if analyses else {}
    n_items = int(first.get("n_items", 900))
    repeats = int(first.get("repeats", 3))
    n_packages = int(first.get("n_packages", 5))
    planned = int(first.get("power", {}).get("planned_test_size", 360))
    lines = [
        "# Faz 0.15 · Power & Oracle Compute Budget Summary",
        "",
        "## 1. Paired Non-Inferiority Power Analysis (`δ_max = 3`, `α = 0.05`, `1 - β = 0.80`)",
        "",
        "| Pilot Report | N | Discordance | Paired SD (pt) | Req. Binary | Req. Continuous | "
        f"Recommended N | Mode (`planned={planned}`) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ]
    for entry in analyses:
        p = entry["power"]
        label = (
            Path(entry["pilot_json"]).parts[-3]
            if len(Path(entry["pilot_json"]).parts) >= 3
            else entry["pilot_json"]
        )
        lines.append(
            f"| `{label}` | {p['n_pilot']} | {p['discordance_rate']:.3f} | "
            f"{p['paired_sd_points']:.2f} | {p['n_required_binary']} | "
            f"{p['n_required_continuous']} | {p['recommended_test_size']} | "
            f"`{p['reporting_mode']}` |"
        )

    lines += [
        "",
        f"## 2. Oracle Compute Budget (`{n_items:,}` soru × `3` katman × `{repeats}` tekrar = "
        f"`{n_items * 3 * repeats:,}` çağrı)".replace(",", "."),
        "",
        "| Pilot Report | Est. In Tokens | Est. Out Tokens | Total Tokens | Off-Peak CR | "
        "Peak ×2 CR | Days @ 10M/day | Per-Run Token Cap (1.2×) | Per-Run CR Cap |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for entry in analyses:
        b = entry["budget"]
        label = (
            Path(entry["pilot_json"]).parts[-3]
            if len(Path(entry["pilot_json"]).parts) >= 3
            else entry["pilot_json"]
        )
        lines.append(
            f"| `{label}` | {b['estimated_tokens_in']:,} | {b['estimated_tokens_out']:,} | "
            f"{b['estimated_total_tokens']:,} | {b['estimated_credits_offpeak']:.2f} | "
            f"{b['estimated_credits_peak_x2']:.2f} | {b['estimated_days_at_quota']:.3f} | "
            f"{b['per_run_token_cap']:,} | {b['per_run_credit_cap']:.2f} |"
        )

    lines += [
        "",
        "## 3. Şablon Kümelenmesi (DEFF) Duyarlılık ve Bütçe Tablosu "
        f"(`DEFF = 1 + (m - 1)·ICC`, Test = `%40`, `3` katman × `{repeats}` tekrar, "
        f"`{n_packages}` paket)",
    ]
    for entry in analyses:
        label = (
            Path(entry["pilot_json"]).parts[-3]
            if len(Path(entry["pilot_json"]).parts) >= 3
            else entry["pilot_json"]
        )
        entry_repeats = int(entry.get("repeats", repeats))
        entry_packages = int(entry.get("n_packages", n_packages))
        lines += [
            "",
            f"### `{label}`",
            "",
            "| ICC | m | DEFF | Gerekli Test `n` | Toplam Veri (Test %40) | "
            f"Oracle Çağrı (×3×{entry_repeats}) | Bileşen / Paket ({entry_packages} paket) | "
            "EVREN Gün (10M/gün) |",
            "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for row in entry.get("deff_budget_grid", []):
            days_str = (
                f"{row['estimated_days_at_quota']:.3f}"
                if row["estimated_days_at_quota"] is not None
                else "TODO(ölçülecek)"
            )
            lines.append(
                f"| {row['icc']:.2f} | {int(row['mean_cluster_size'])} | "
                f"{row['design_effect']:.2f} | {row['required_test_size']:,} | "
                f"{row['total_dataset_size']:,} | {row['oracle_calls']:,} | "
                f"{row['components_per_package']} | {days_str} |"
            )

    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint writing `power_budget_summary.{json,md}`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Compute Faz 0.15 power and oracle budget.")
    parser.add_argument(
        "--pilot-json",
        type=Path,
        action="append",
        required=True,
        help="Path to a `pilot_oracle.json` report (repeatable).",
    )
    parser.add_argument("--models-config", type=Path, default=Path("configs/models.yaml"))
    parser.add_argument("--out-dir", type=Path, default=Path("runs/power-budget"))
    parser.add_argument("--n-items", type=int, default=900)
    parser.add_argument("--n-packages", type=int, default=5)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--margin-points", type=float, default=3.0)
    parser.add_argument("--planned-test-size", type=int, default=360)
    parser.add_argument("--daily-token-quota", type=int, default=10_000_000)
    args = parser.parse_args(argv)

    analyses = [
        analyze_pilot_report(
            pilot_path,
            args.models_config,
            n_items=args.n_items,
            repeats=args.repeats,
            margin_points=args.margin_points,
            planned_test_size=args.planned_test_size,
            daily_token_quota=args.daily_token_quota,
            n_packages=args.n_packages,
        )
        for pilot_path in args.pilot_json
    ]

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "power_budget_summary.json"
    md_path = args.out_dir / "power_budget_summary.md"
    json_path.write_text(
        json.dumps({"analyses": analyses}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    md_path.write_text(render_markdown(analyses), encoding="utf-8")
    logger.info("Power & budget summary written to %s", args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
