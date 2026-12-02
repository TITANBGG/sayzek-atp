"""Golden tests for paired non-inferiority power analysis and oracle compute budget."""

import json
import math
from pathlib import Path
from statistics import NormalDist

import pytest
import yaml
from scripts.power_and_budget import main as power_cli_main

from sayzek.stats import (
    DeffBudgetRow,
    OracleBudgetEstimate,
    PowerAnalysisResult,
    build_deff_budget_grid,
    design_effect,
    estimate_oracle_budget,
    paired_non_inferiority_power,
)


def test_paired_non_inferiority_power_exact_formulas() -> None:
    """Binary discordance and continuous paired SD power formulas match analytical values."""
    # Construct 10 items with 1 discordant pair (p_disc = 0.10): diff = [0]*9 + [100.0]
    scores_a = [100.0] * 10
    scores_b = [100.0] * 9 + [0.0]
    res = paired_non_inferiority_power(
        scores_a,
        scores_b,
        margin_points=3.0,
        alpha=0.05,
        power=0.80,
        planned_test_size=440,
        min_test_size=400,
    )
    assert isinstance(res, PowerAnalysisResult)
    assert res.n_pilot == 10
    assert res.discordance_rate == pytest.approx(0.10)

    z = NormalDist().inv_cdf(0.95) + NormalDist().inv_cdf(0.80)
    expected_bin = math.ceil((z**2) * 0.10 / (0.03**2))
    diffs = [a - b for a, b in zip(scores_a, scores_b, strict=True)]
    mean_d = sum(diffs) / 10
    sd = math.sqrt(sum((d - mean_d) ** 2 for d in diffs) / 9)
    expected_cont = math.ceil((z**2) * (sd**2) / (3.0**2))

    assert res.paired_sd_points == pytest.approx(sd)
    assert res.n_required_binary == expected_bin
    assert res.n_required_continuous == expected_cont
    assert res.recommended_test_size == max(400, expected_bin, expected_cont)
    assert res.achievable_with_planned is False
    assert res.reporting_mode == "diff_plus_ci"


def test_paired_non_inferiority_power_floor_and_validation() -> None:
    """Tiny variance respects min_test_size=400 and supports non_inferiority when <= planned."""
    identical = [100.0] * 20
    res = paired_non_inferiority_power(
        identical,
        identical,
        margin_points=3.0,
        planned_test_size=440,
        min_test_size=400,
    )
    assert res.discordance_rate == 0.0
    assert res.paired_sd_points == 0.0
    assert res.recommended_test_size == 400
    assert res.achievable_with_planned is True
    assert res.reporting_mode == "non_inferiority"

    with pytest.raises(ValueError):
        paired_non_inferiority_power([], [])
    with pytest.raises(ValueError):
        paired_non_inferiority_power([100.0], [100.0, 0.0])
    with pytest.raises(ValueError):
        paired_non_inferiority_power([100.0], [100.0], margin_points=0.0)


def test_estimate_oracle_budget_exact_scaling() -> None:
    """Oracle budget scales per-tier mean tokens to 1100 × 3 × 3 = 9900 calls."""
    tier_means = {
        "small": (100.0, 10.0),
        "medium": (100.0, 20.0),
        "large": (100.0, 50.0),
    }
    tier_prices = {
        "small": (1.0, 2.0),
        "medium": (2.0, 4.0),
        "large": (5.0, 10.0),
    }
    est = estimate_oracle_budget(
        tier_mean_tokens=tier_means,
        tier_prices_per_1m=tier_prices,
        n_items=1100,
        repeats=3,
        daily_token_quota=10_000_000,
        safety_factor=1.2,
    )
    assert isinstance(est, OracleBudgetEstimate)
    assert est.n_tiers == 3
    assert est.total_calls == 9900
    assert est.estimated_tokens_in == 990_000
    assert est.estimated_tokens_out == 264_000
    assert est.estimated_total_tokens == 1_254_000

    # small: 330k*1 + 33k*2 = 0.396; med: 330k*2 + 66k*4 = 0.924; large: 330k*5 + 165k*10 = 3.300
    expected_offpeak = 0.396 + 0.924 + 3.300
    assert est.estimated_credits_offpeak == pytest.approx(expected_offpeak)
    assert est.estimated_credits_peak_x2 == pytest.approx(expected_offpeak * 2.0)
    assert est.estimated_days_at_quota == pytest.approx(1_254_000 / 10_000_000)
    assert est.per_run_token_cap == math.ceil(1_254_000 * 1.2)
    assert est.per_run_credit_cap == pytest.approx(expected_offpeak * 1.2)


def test_power_and_budget_cli_writes_reports(tmp_path: Path) -> None:
    """CLI parses pilot_oracle.json + models.yaml and writes JSON & Markdown summaries."""
    pilot_json = tmp_path / "pilot_oracle.json"
    pilot_payload = {
        "n_items": 2,
        "tiers": [
            {"tier": "small", "tokens_in": 600, "tokens_out": 60},
            {"tier": "large", "tokens_in": 600, "tokens_out": 120},
        ],
        "items": [
            {
                "item_id": "i1",
                "scores": {"small": [100.0, 100.0, 100.0], "large": [100.0, 100.0, 100.0]},
            },
            {"item_id": "i2", "scores": {"small": [0.0, 0.0, 0.0], "large": [100.0, 100.0, 100.0]}},
        ],
    }
    pilot_json.write_text(json.dumps(pilot_payload), encoding="utf-8")

    models_yaml = tmp_path / "models.yaml"
    models_yaml.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "tiers": {
                    "small": {"price_per_1m_in_usd": 0.5, "price_per_1m_out_usd": 1.0},
                    "large": {"price_per_1m_in_usd": 5.0, "price_per_1m_out_usd": 15.0},
                },
            }
        ),
        encoding="utf-8",
    )

    out_dir = tmp_path / "out"
    rc = power_cli_main(
        [
            "--pilot-json",
            str(pilot_json),
            "--models-config",
            str(models_yaml),
            "--out-dir",
            str(out_dir),
            "--n-items",
            "1100",
            "--repeats",
            "3",
        ]
    )
    assert rc == 0
    summary_json = out_dir / "power_budget_summary.json"
    summary_md = out_dir / "power_budget_summary.md"
    assert summary_json.exists()
    assert summary_md.exists()

    parsed = json.loads(summary_json.read_text(encoding="utf-8"))
    assert len(parsed["analyses"]) == 1
    assert parsed["analyses"][0]["power"]["n_pilot"] == 2
    assert parsed["analyses"][0]["budget"]["total_calls"] == 6600
    assert len(parsed["analyses"][0]["deff_budget_grid"]) == 12
    md_text = summary_md.read_text(encoding="utf-8")
    assert "Power & Oracle Compute Budget" in md_text
    assert "TODO(ölçülecek)" in md_text


def test_design_effect_formula_and_validation() -> None:
    """Kish design effect DEFF = 1 + (m - 1) * ICC matches analytical anchors."""
    assert design_effect(1.0, 0.25) == pytest.approx(1.0)
    assert design_effect(8.0, 0.25) == pytest.approx(2.75)
    assert design_effect(4.0, 0.25) == pytest.approx(1.75)
    assert design_effect(6.0, 0.15) == pytest.approx(1.75)

    with pytest.raises(ValueError):
        design_effect(0.5, 0.25)
    with pytest.raises(ValueError):
        design_effect(4.0, -0.01)
    with pytest.raises(ValueError):
        design_effect(4.0, 1.05)


def test_paired_non_inferiority_power_with_deff() -> None:
    """DEFF scales unrounded sample sizes before ceiling and preserves i.i.d. defaults."""
    scores_a = [100.0] * 10
    scores_b = [100.0] * 9 + [0.0]
    res_iid = paired_non_inferiority_power(scores_a, scores_b, margin_points=3.0)
    assert res_iid.icc == 0.0
    assert res_iid.mean_cluster_size == 1.0
    assert res_iid.design_effect == pytest.approx(1.0)
    assert res_iid.n_required_binary_deff == res_iid.n_required_binary
    assert res_iid.n_required_continuous_deff == res_iid.n_required_continuous

    res_deff = paired_non_inferiority_power(
        scores_a,
        scores_b,
        margin_points=3.0,
        icc=0.25,
        mean_cluster_size=8.0,
        planned_test_size=440,
        min_test_size=400,
    )
    assert res_deff.design_effect == pytest.approx(2.75)
    assert res_deff.n_required_binary == res_iid.n_required_binary

    z = NormalDist().inv_cdf(0.95) + NormalDist().inv_cdf(0.80)
    n_bin_raw = (z**2) * 0.10 / (0.03**2)
    diffs = [a - b for a, b in zip(scores_a, scores_b, strict=True)]
    mean_d = sum(diffs) / 10
    sd = math.sqrt(sum((d - mean_d) ** 2 for d in diffs) / 9)
    n_cont_raw = (z**2) * (sd**2) / (3.0**2)
    assert res_deff.n_required_binary_deff == math.ceil(n_bin_raw * 2.75)
    assert res_deff.n_required_continuous_deff == math.ceil(n_cont_raw * 2.75)
    assert res_deff.recommended_test_size == max(
        400, res_deff.n_required_binary_deff, res_deff.n_required_continuous_deff
    )


def test_build_deff_budget_grid_kosu2_anchors_and_missing_tokens() -> None:
    """DEFF budget grid computes exact counts for Koşu-2 rates and handles missing tokens."""
    # Construct n=81 items with 7/81 discordant threshold crossings and small continuous SD.
    scores_a = [100.0] * 74 + [90.0] * 7
    scores_b = [100.0] * 81
    tier_means = {
        "small": (100.0, 5.0),
        "medium": (104.0, 5.0),
        "large": (110.0, 170.0),
    }
    grid = build_deff_budget_grid(
        scores_a,
        scores_b,
        tier_mean_tokens=tier_means,
    )
    assert len(grid) == 12
    assert all(isinstance(row, DeffBudgetRow) for row in grid)

    by_key = {(round(r.icc, 2), r.mean_cluster_size): r for r in grid}
    row_m8 = by_key[(0.25, 8.0)]
    assert row_m8.design_effect == pytest.approx(2.75)
    assert row_m8.required_test_size == 1633
    assert row_m8.total_dataset_size == 4083
    assert row_m8.oracle_calls == 36747
    # K6 (2026-12-03): domain package removed -> 5 packages by default.
    assert row_m8.components_per_package == 103
    expected_tokens_m8 = math.ceil(314.0 * 4083 * 3) + math.ceil(180.0 * 4083 * 3)
    assert row_m8.estimated_total_tokens == expected_tokens_m8
    assert row_m8.estimated_days_at_quota == pytest.approx(expected_tokens_m8 / 10_000_000)

    row_m4 = by_key[(0.25, 4.0)]
    assert row_m4.design_effect == pytest.approx(1.75)
    assert row_m4.required_test_size == 1039
    assert row_m4.total_dataset_size == 2598
    assert row_m4.oracle_calls == 23382
    assert row_m4.components_per_package == 130

    grid_six = build_deff_budget_grid(scores_a, scores_b, tier_mean_tokens=tier_means, n_packages=6)
    by_key_six = {(round(r.icc, 2), r.mean_cluster_size): r for r in grid_six}
    assert by_key_six[(0.25, 8.0)].components_per_package == 86
    assert by_key_six[(0.25, 4.0)].components_per_package == 109

    grid_no_tokens = build_deff_budget_grid(scores_a, scores_b, tier_mean_tokens=None)
    assert all(row.estimated_total_tokens is None for row in grid_no_tokens)
    assert all(row.estimated_days_at_quota is None for row in grid_no_tokens)

    grid_partial = build_deff_budget_grid(
        scores_a,
        scores_b,
        tier_mean_tokens={"small": (100.0, 5.0), "large": (110.0, 170.0)},
        n_tiers=3,
    )
    assert all(row.estimated_days_at_quota is None for row in grid_partial)


def test_power_and_budget_cli_three_tiers_renders_numeric_days(tmp_path: Path) -> None:
    """CLI renders numeric EVREN quota days in DEFF grid when all 3 tiers have measured tokens."""
    pilot_json = tmp_path / "pilot_oracle.json"
    pilot_payload = {
        "n_items": 2,
        "tiers": [
            {"tier": "small", "tokens_in": 600, "tokens_out": 60},
            {"tier": "medium", "tokens_in": 600, "tokens_out": 90},
            {"tier": "large", "tokens_in": 600, "tokens_out": 300},
        ],
        "items": [
            {
                "item_id": "i1",
                "scores": {"small": [100.0, 100.0, 100.0], "large": [100.0, 100.0, 100.0]},
            },
            {"item_id": "i2", "scores": {"small": [0.0, 0.0, 0.0], "large": [100.0, 100.0, 100.0]}},
        ],
    }
    pilot_json.write_text(json.dumps(pilot_payload), encoding="utf-8")

    models_yaml = tmp_path / "models.yaml"
    models_yaml.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "tiers": {
                    "small": {"price_per_1m_in_usd": 0.5, "price_per_1m_out_usd": 1.0},
                    "medium": {"price_per_1m_in_usd": 1.0, "price_per_1m_out_usd": 2.0},
                    "large": {"price_per_1m_in_usd": 5.0, "price_per_1m_out_usd": 15.0},
                },
            }
        ),
        encoding="utf-8",
    )

    out_dir = tmp_path / "out_3tier"
    rc = power_cli_main(
        [
            "--pilot-json",
            str(pilot_json),
            "--models-config",
            str(models_yaml),
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc == 0
    md_text = (out_dir / "power_budget_summary.md").read_text(encoding="utf-8")
    assert "DEFF" in md_text
    assert "TODO(ölçülecek)" not in md_text.split("## 3.")[1]
    # K6 defaults: 900 items, 5 packages.
    assert "`900` soru" in md_text
    assert "5 paket" in md_text
    assert "6 paket" not in md_text

    out_dir_six = tmp_path / "out_6pkg"
    rc_six = power_cli_main(
        [
            "--pilot-json",
            str(pilot_json),
            "--models-config",
            str(models_yaml),
            "--out-dir",
            str(out_dir_six),
            "--n-packages",
            "6",
        ]
    )
    assert rc_six == 0
    md_six = (out_dir_six / "power_budget_summary.md").read_text(encoding="utf-8")
    assert "6 paket" in md_six
    parsed_six = json.loads((out_dir_six / "power_budget_summary.json").read_text(encoding="utf-8"))
    assert parsed_six["analyses"][0]["n_packages"] == 6
