"""Unit tests for Faz 1.4/1.5/1.6 Hard-Gate-7 dev calibration & val evaluation harness."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
import yaml

from sayzek.sim import RouteItem, split_route_items
from sayzek.sim.b0_b1 import load_tier_pricing, resolve_output_key
from sayzek.store import ImmutableParquetStore, OutputRecord


def _write_models_yaml(path: Path) -> None:
    payload = {
        "schema_version": 1,
        "defaults": {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
        "tiers": {
            "small": {
                "name": "gemma-4-31b",
                "revision": "gemma-4-31b@google/gemma-4-31b",
                "context_window": 262144,
                "price_per_1m_in_usd": 0.378,
                "price_per_1m_out_usd": 1.285,
            },
            "medium": {
                "name": "qwen3.8-flash-next",
                "revision": "qwen3.8-flash-next@qwen/qwen3.8-flash-next",
                "context_window": 262144,
                "price_per_1m_in_usd": 0.567,
                "price_per_1m_out_usd": 1.776,
            },
            "large": {
                "name": "glm-5.3",
                "revision": "glm-5.3@zai/glm-5.3-fp8",
                "context_window": 524288,
                "price_per_1m_in_usd": 5.293,
                "price_per_1m_out_usd": 16.635,
                "extra_body": {"chat_template_kwargs": {"enable_thinking": True}},
            },
        },
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def _make_logprobs(mean_lp: float, thinking: bool = False) -> str:
    doubts = [{"token": "acaba", "logprob": -4.0}, {"token": "<channel|>", "logprob": -4.0}]
    return json.dumps(
        {
            "content": [
                *(doubts if thinking else []),
                {
                    "token": "x",
                    "logprob": mean_lp,
                    "top_logprobs": [{"token": "x", "logprob": mean_lp}],
                },
            ]
        }
    )


def _seed_synthetic_split_store(
    tmp_path: Path, thinking: bool = False
) -> tuple[list[RouteItem], Path, Path, ImmutableParquetStore, Path]:
    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store_dir = tmp_path / "store-v1"
    store = ImmutableParquetStore(store_dir)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}
    sampling = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tier_sampling = {
        "large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}
    }

    # Build 20 group-disjoint items so 50/10/40 split yields non-empty train, val, and test.
    items: list[RouteItem] = []
    for idx in range(20):
        pkg = ("numeric", "classification", "extraction")[idx % 3]
        if pkg == "numeric":
            items.append(
                RouteItem(
                    item_id=f"it-{idx:02d}",
                    package="numeric",
                    prompt=f"{idx}+1 kaç?",
                    gold_answer=str(idx + 1),
                    scorer_type="numeric",
                    template_id=f"tpl-{idx:02d}",
                    source_group_id=f"grp-{idx:02d}",
                )
            )
        elif pkg == "classification":
            items.append(
                RouteItem(
                    item_id=f"it-{idx:02d}",
                    package="classification",
                    prompt=f"Soru {idx} olumlu mu?",
                    gold_answer="olumlu",
                    scorer_type="label",
                    template_id=f"tpl-{idx:02d}",
                    source_group_id=f"grp-{idx:02d}",
                )
            )
        else:
            items.append(
                RouteItem(
                    item_id=f"it-{idx:02d}",
                    package="extraction",
                    prompt=f"Şehir {idx}: İzmir",
                    gold_answer="İzmir",
                    scorer_type="em_f1",
                    template_id=f"tpl-{idx:02d}",
                    source_group_id=f"grp-{idx:02d}",
                )
            )

    dataset_path = tmp_path / "dataset.jsonl"
    dataset_path.write_text("".join(it.model_dump_json() + "\n" for it in items), encoding="utf-8")

    # Populate store ONLY for non-test items (Hard Gate 7 proof: test never touched!).
    splits = split_route_items(items, seed=42)
    non_test = [*splits.train, *splits.val]
    for pos, item in enumerate(non_test):
        for tier_name, tier in tiers.items():
            # Make small wrong on first 40% (overconfident logprob) & right on last 60%;
            # medium wrong on first 20%; large always right.
            is_wrong = (tier_name == "small" and pos % 5 < 2) or (
                tier_name == "medium" and pos % 5 == 0
            )
            ans = "YANLIŞ" if is_wrong else item.gold_answer
            # For wrong answers, -0.25 => p~0.78, whereas for right -0.02 => p~0.98.
            lp = -0.25 if is_wrong else -0.02
            for rep in range(3):
                key = resolve_output_key(
                    key_version="v1",
                    item=item,
                    tier=tier,
                    model_revision=tier.revision,
                    sampling_params=sampling,
                    tier_sampling_params=tier_sampling.get(tier_name),
                    default_body=default_body,
                    repeat_idx=rep,
                    base_seed=42,
                )
                store.put(
                    OutputRecord(
                        content_hash=key,
                        item_id=item.item_id,
                        tier=tier_name,
                        model_name=tier.name,
                        model_revision=tier.revision,
                        sampling_params_json="{}",
                        repeat_idx=rep,
                        response_text=ans,
                        tokens_in=60,
                        tokens_out=20,
                        latency_ms=100.0,
                        schema_version=2,
                        logprobs_json=_make_logprobs(lp, thinking) if pos != 1 else None,
                        finish_reason="stop",
                    )
                )

    exp_yaml = tmp_path / "exp.yaml"
    exp_yaml.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "experiment_id": "cal-test",
                "seed": 42,
                "key_version": "v1",
                "data_path": str(dataset_path),
                "models_config": str(models_yaml),
                "output_store_dir": str(store_dir),
                "sampling_params": sampling,
                "tier_sampling_params": tier_sampling,
                "collect": {"repeats": 3, "request_logprobs": True, "top_logprobs": 5},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return items, dataset_path, models_yaml, store, exp_yaml


def test_ensure_non_test_items_enforces_hard_gate_7() -> None:
    """Hard Gate 7 guard raises on id, template_id, or source_group_id overlap with test."""
    from sayzek.sim.calibration import ensure_non_test_items

    t_item = RouteItem(
        item_id="t1",
        package="numeric",
        prompt="1+1?",
        gold_answer="2",
        scorer_type="numeric",
        template_id="tpl-t",
        source_group_id="grp-t",
    )
    ok_item = RouteItem(
        item_id="d1",
        package="numeric",
        prompt="2+2?",
        gold_answer="4",
        scorer_type="numeric",
        template_id="tpl-d",
        source_group_id="grp-d",
    )
    ensure_non_test_items([ok_item], [t_item])

    with pytest.raises(ValueError, match="Hard Gate 7"):
        ensure_non_test_items([t_item], [t_item])

    same_tpl = ok_item.model_copy(update={"item_id": "d2", "template_id": "tpl-t"})
    with pytest.raises(ValueError, match="Hard Gate 7"):
        ensure_non_test_items([same_tpl], [t_item])

    same_grp = ok_item.model_copy(update={"item_id": "d3", "source_group_id": "grp-t"})
    with pytest.raises(ValueError, match="Hard Gate 7"):
        ensure_non_test_items([same_grp], [t_item])


def test_temperature_is_calibrated_on_the_answer_not_on_the_thinking(tmp_path: Path) -> None:
    from sayzek.sim.calibration import calibrate_tier_temperature

    reports = []
    for thinking in (False, True):
        folder = tmp_path / str(thinking)
        folder.mkdir()
        items, _, models_yaml, store, _ = _seed_synthetic_split_store(folder, thinking)
        splits = split_route_items(items, seed=42)
        reports.append(
            calibrate_tier_temperature(
                splits.train,
                store,
                load_tier_pricing(models_yaml),
                sampling_params={"temperature": 0.7, "top_p": 0.95, "max_tokens": 256},
                default_body={"chat_template_kwargs": {"enable_thinking": False}},
                test_items=splits.test,
            )
        )
    assert reports[0] == reports[1]


def test_calibrate_temperature_select_threshold_and_val_cost_model(tmp_path: Path) -> None:
    """Dev calibration selects temperature/threshold, evaluates val + cost model without test."""
    from scripts.calibrate_dev import main as calibrate_cli_main

    from sayzek.sim.calibration import (
        calibrate_tier_temperature,
        evaluate_val_with_cost_model,
        select_cascade_threshold_on_dev,
    )

    items, dataset_path, models_yaml, store, exp_yaml = _seed_synthetic_split_store(tmp_path)
    splits = split_route_items(items, seed=42)
    tiers = load_tier_pricing(models_yaml)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}
    sampling = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tier_sampling = {
        "large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}
    }

    # Evaluate per-tier temperature calibration across non-large tiers (small + medium).
    from sayzek.sim.calibration import calibrate_non_large_temperatures

    per_tier_cals = calibrate_non_large_temperatures(
        splits.train,
        store,
        tiers,
        sampling_params=sampling,
        tier_sampling_params=tier_sampling,
        key_version="v1",
        default_body=default_body,
        test_items=splits.test,
    )
    assert set(per_tier_cals) == {"small", "medium"}
    temps_by_tier = {t: r.selected_temperature for t, r in per_tier_cals.items()}

    # Include a deferred rubric item in a copy to test n_deferred handling in temperature cal.
    cal = calibrate_tier_temperature(
        splits.train,
        store,
        tiers,
        tier_name="small",
        sampling_params=sampling,
        tier_sampling_params=tier_sampling,
        key_version="v1",
        default_body=default_body,
        test_items=splits.test,
    )
    assert cal.n_calibrated == len(splits.train) - 1  # pos == 1 has logprobs_json=None
    assert cal.n_missing_logprobs == 1
    assert cal.n_deferred == 0
    assert cal.ece_after <= cal.ece_before + 1e-12
    assert cal.selected_temperature > 0.0

    # When calibration picks per-tier Ts, test threshold sweep on dev only + Hard Gate 7 check.
    sel = select_cascade_threshold_on_dev(
        splits.train,
        store,
        tiers,
        sampling_params=sampling,
        tier_sampling_params=tier_sampling,
        temperatures_by_tier=temps_by_tier,
        margin_points=3.0,
        key_version="v1",
        default_body=default_body,
        test_items=splits.test,
    )
    assert len(sel.sweep) == 10
    assert sel.temperatures_by_tier == temps_by_tier
    assert sel.meets_margin is True
    assert sel.selected_threshold in {round(0.50 + 0.05 * i, 2) for i in range(10)}

    # Library-level Hard Gate 7 guard rejects test overlap directly inside calibration functions.
    with pytest.raises(ValueError, match="Hard Gate 7"):
        evaluate_val_with_cost_model(
            splits.test[:1],
            store,
            tiers,
            models_yaml=models_yaml,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            test_items=splits.test,
        )

    # Omitting required `test_items` is rejected at call time (Hard Gate 7).
    with pytest.raises(TypeError):
        evaluate_val_with_cost_model(  # type: ignore[call-arg]
            splits.val,
            store,
            tiers,
            models_yaml=models_yaml,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            temperatures_by_tier=temps_by_tier,
            selected_threshold=sel.selected_threshold,
            key_version="v1",
            default_body=default_body,
        )

    # Check graceful fallback when margin cannot be met (negative margin).
    impossible = select_cascade_threshold_on_dev(
        splits.train,
        store,
        tiers,
        sampling_params=sampling,
        tier_sampling_params=tier_sampling,
        thresholds=(0.10, 0.50),
        margin_points=-10.0,
        key_version="v1",
        default_body=default_body,
        test_items=splits.test,
    )
    assert impossible.meets_margin is False
    assert math.isfinite(impossible.b1_mean_score)

    # Evaluate val with cost model (even though test items are NOT in store!).
    val_rep = evaluate_val_with_cost_model(
        splits.val,
        store,
        tiers,
        models_yaml=models_yaml,
        sampling_params=sampling,
        tier_sampling_params=tier_sampling,
        temperatures_by_tier=temps_by_tier,
        selected_threshold=sel.selected_threshold,
        key_version="v1",
        default_body=default_body,
        test_items=splits.test,
    )
    assert val_rep.hard_gate_7_test_overlap == 0
    assert val_rep.temperatures_by_tier == temps_by_tier
    assert "B0_small" in val_rep.mix_summaries
    assert "B1_large" in val_rep.mix_summaries
    assert "B4_cascade" in val_rep.mix_summaries
    assert len(val_rep.price_ratio_curves["B4_cascade"]) >= 3

    out_dir = tmp_path / "cal_out"
    rc = calibrate_cli_main(
        [
            "--config",
            str(exp_yaml),
            "--dataset",
            str(dataset_path),
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc == 0
    rep_json = json.loads((out_dir / "calibration_report.json").read_text(encoding="utf-8"))
    assert rep_json["hard_gate_7_test_overlap"] == 0
    assert set(rep_json["temperature_calibrations"]) == {"small", "medium"}
    assert (out_dir / "calibration_report.md").exists()
