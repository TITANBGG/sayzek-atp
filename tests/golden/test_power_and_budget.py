"""Golden tests for paired non-inferiority power analysis and oracle compute budget."""

import json
import math
from pathlib import Path
from statistics import NormalDist

import pytest
import yaml
from scripts.power_and_budget import main as power_cli_main

from sayzek.stats import (
    OracleBudgetEstimate,
    PowerAnalysisResult,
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
    assert "Power & Oracle Compute Budget" in summary_md.read_text(encoding="utf-8")
