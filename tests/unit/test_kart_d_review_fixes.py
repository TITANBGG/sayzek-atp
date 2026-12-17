"""Regression tests for Kart D review findings (version constants & mandatory test_items)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from tests.unit.test_dev_calibration import _seed_synthetic_split_store

from sayzek.sim import split_route_items
from sayzek.sim.b0_b1 import load_tier_pricing


def test_normalizer_and_scorer_version_constants() -> None:
    """Normalizer (v1.1) and scorer (v1.4) expose explicit version constants; Stage 3 stays v1.2."""
    from sayzek.normalize import NORMALIZER_VERSION
    from sayzek.normalize.turkish import NORMALIZER_VERSION as TURKISH_NORMALIZER_VERSION
    from sayzek.scoring import SCORER_VERSION

    assert NORMALIZER_VERSION == "v1.1"
    assert TURKISH_NORMALIZER_VERSION == "v1.1"
    assert SCORER_VERSION == "v1.4"

    cfg_path = Path("configs/experiments/routebench-v1-draft3-trainval-think.yaml")
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    assert cfg["scorer_version"] == "v1.2"


def test_calibration_functions_require_non_empty_test_items(tmp_path: Path) -> None:
    """All calibration/val functions enforce mandatory non-empty `test_items` (Hard Gate 7)."""
    from sayzek.sim.calibration import (
        calibrate_non_large_temperatures,
        calibrate_tier_temperature,
        ensure_non_test_items,
        evaluate_val_with_cost_model,
        select_cascade_threshold_on_dev,
    )

    items, _dataset_path, models_yaml, store, _exp_yaml = _seed_synthetic_split_store(tmp_path)
    splits = split_route_items(items, seed=42)
    tiers = load_tier_pricing(models_yaml)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}
    sampling = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tier_sampling = {
        "large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}
    }

    # Omitting `test_items` must fail with TypeError on every public calibration entrypoint.
    with pytest.raises(TypeError):
        calibrate_tier_temperature(  # type: ignore[call-arg]
            splits.train,
            store,
            tiers,
            tier_name="small",
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            key_version="v1",
            default_body=default_body,
        )

    with pytest.raises(TypeError):
        calibrate_non_large_temperatures(  # type: ignore[call-arg]
            splits.train,
            store,
            tiers,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            key_version="v1",
            default_body=default_body,
        )

    with pytest.raises(TypeError):
        select_cascade_threshold_on_dev(  # type: ignore[call-arg]
            splits.train,
            store,
            tiers,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            key_version="v1",
            default_body=default_body,
        )

    with pytest.raises(TypeError):
        evaluate_val_with_cost_model(  # type: ignore[call-arg]
            splits.val,
            store,
            tiers,
            models_yaml=models_yaml,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            key_version="v1",
            default_body=default_body,
        )

    # Empty `test_items` must also be rejected as a Hard Gate 7 violation.
    with pytest.raises(ValueError, match="Hard Gate 7"):
        ensure_non_test_items(splits.train, [])

    with pytest.raises(ValueError, match="Hard Gate 7"):
        calibrate_tier_temperature(
            splits.train,
            store,
            tiers,
            tier_name="small",
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            key_version="v1",
            default_body=default_body,
            test_items=[],
        )

    with pytest.raises(ValueError, match="Hard Gate 7"):
        calibrate_non_large_temperatures(
            splits.train,
            store,
            tiers,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            key_version="v1",
            default_body=default_body,
            test_items=[],
        )

    with pytest.raises(ValueError, match="Hard Gate 7"):
        select_cascade_threshold_on_dev(
            splits.train,
            store,
            tiers,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            key_version="v1",
            default_body=default_body,
            test_items=[],
        )

    with pytest.raises(ValueError, match="Hard Gate 7"):
        evaluate_val_with_cost_model(
            splits.val,
            store,
            tiers,
            models_yaml=models_yaml,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            key_version="v1",
            default_body=default_body,
            test_items=[],
        )

    # Overlapping test item inside calibrate_non_large_temperatures must fail Hard Gate 7.
    with pytest.raises(ValueError, match="Hard Gate 7"):
        calibrate_non_large_temperatures(
            [*splits.train, splits.test[0]],
            store,
            tiers,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            key_version="v1",
            default_body=default_body,
            test_items=splits.test,
        )
