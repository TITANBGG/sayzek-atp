"""TDD tests for Kart H: train-only RuleRouter threshold grid selection (Karar 3 = A)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from sayzek.router import RuleRouter
from sayzek.router.types import load_tier_capabilities
from sayzek.scoring.oracle import UNSOLVABLE, OracleLabel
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
                "supports_tools": True,
                "supports_logprobs": True,
                "price_per_1m_in_usd": 0.378,
                "price_per_1m_out_usd": 1.285,
            },
            "medium": {
                "name": "qwen3.8-flash-next",
                "revision": "qwen3.8-flash-next@qwen/qwen3.8-flash-next",
                "context_window": 262144,
                "supports_tools": True,
                "supports_logprobs": True,
                "price_per_1m_in_usd": 0.567,
                "price_per_1m_out_usd": 1.776,
            },
            "large": {
                "name": "glm-5.3",
                "revision": "glm-5.3@zai/glm-5.3-fp8",
                "context_window": 524288,
                "supports_tools": True,
                "supports_logprobs": True,
                "price_per_1m_in_usd": 5.293,
                "price_per_1m_out_usd": 16.635,
                "extra_body": {"chat_template_kwargs": {"enable_thinking": True}},
            },
        },
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def _seed_rule_threshold_fixture(
    tmp_path: Path,
) -> tuple[list[RouteItem], Path, Path, ImmutableParquetStore, dict[str, OracleLabel]]:
    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    caps = load_tier_capabilities(models_yaml)
    probe_router = RuleRouter(caps)

    store_dir = tmp_path / "store-v1"
    store = ImmutableParquetStore(store_dir)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}
    sampling = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tier_sampling = {
        "large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}
    }

    # Build 20 group-disjoint numeric/classification items whose RuleRouter difficulty lies
    # below 0.65 (due to no tools), with an easy group (~0.05), medium group (~0.30),
    # hard group (~0.48), plus 1 unsolvable item that must be excluded.
    items: list[RouteItem] = []
    for idx in range(20):
        bucket = idx % 4
        if bucket == 0:
            prompt = f"Soru {idx}?"
        elif bucket == 1:
            prompt = (
                f"Lütfen adım adım analiz et ve karşılaştır: neden maliyet 100 TL ve 200 TL "
                f"arasında değişti, fark nasıl açıklanır? ({idx})"
            )
        elif bucket == 2:
            prompt = (
                f"Lütfen gerekçe ve varsayım ile analiz et, karşılaştır ancak yalnızca neden "
                f"100 TL, 200 TL, 300 TL, %15 KDV ve 400 USD zarar oluştuğunu açıkla? ({idx})"
            )
        else:
            prompt = f"Çözülemez soru {idx}: 1+1?"
        items.append(
            RouteItem(
                item_id=f"it-{idx:02d}",
                package="numeric",
                prompt=prompt,
                gold_answer=str(idx + 1),
                scorer_type="numeric",
                template_id=f"tpl-{idx:02d}",
                source_group_id=f"grp-{idx:02d}",
            )
        )

    dataset_path = tmp_path / "dataset.jsonl"
    dataset_path.write_text("".join(it.model_dump_json() + "\n" for it in items), encoding="utf-8")

    splits = split_route_items(items, seed=42)
    oracle_labels: dict[str, OracleLabel] = {}
    for it in splits.train:
        idx_num = int(it.item_id.split("-")[1])
        bucket = idx_num % 4
        diff = probe_router.score(it.prompt).features["difficulty"]
        # Ensure our test items span [0, 0.75] without tools.
        assert 0.0 <= diff <= 0.75
        if bucket == 0:
            oracle_labels[it.item_id] = OracleLabel(label="small", non_monotonic=False)
            ok_tiers = {"small", "medium", "large"}
        elif bucket == 1:
            oracle_labels[it.item_id] = OracleLabel(label="medium", non_monotonic=False)
            ok_tiers = {"medium", "large"}
        elif bucket == 2:
            oracle_labels[it.item_id] = OracleLabel(label="large", non_monotonic=False)
            ok_tiers = {"large"}
        else:
            oracle_labels[it.item_id] = OracleLabel(label=UNSOLVABLE, non_monotonic=False)
            ok_tiers = set()

        for tier_name, tier in tiers.items():
            ans = it.gold_answer if tier_name in ok_tiers else "99999"
            key = resolve_output_key(
                key_version="v1",
                item=it,
                tier=tier,
                model_revision=tier.revision,
                sampling_params=sampling,
                tier_sampling_params=tier_sampling.get(tier_name),
                default_body=default_body,
                repeat_idx=0,
                base_seed=42,
            )
            store.put(
                OutputRecord(
                    content_hash=key,
                    item_id=it.item_id,
                    tier=tier_name,
                    model_name=tier.name,
                    model_revision=tier.revision,
                    sampling_params_json="{}",
                    repeat_idx=0,
                    response_text=ans,
                    tokens_in=60,
                    tokens_out=20,
                    latency_ms=40.0,
                    schema_version=2,
                )
            )

    return items, dataset_path, models_yaml, store, oracle_labels


def test_rule_router_defaults_remain_unchanged() -> None:
    """Kart H must not alter the default 0.35 / 0.68 thresholds in RuleRouter."""
    from inspect import signature

    sig = signature(RuleRouter.__init__)
    assert sig.parameters["small_threshold"].default == 0.35
    assert sig.parameters["medium_threshold"].default == 0.68


def test_select_rule_router_thresholds_on_dev_and_hard_gate_7(tmp_path: Path) -> None:
    """Grid search selects cheapest threshold pair within B1 - margin on train only."""
    from scripts.select_rule_thresholds import main as select_cli_main

    from sayzek.sim.calibration import select_rule_router_thresholds_on_dev

    items, dataset_path, models_yaml, store, oracle_labels = _seed_rule_threshold_fixture(tmp_path)
    splits = split_route_items(items, seed=42)
    tiers = load_tier_pricing(models_yaml)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}
    sampling = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tier_sampling = {
        "large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}
    }

    # Hard Gate 7: omitting test_items or passing empty / overlapping test items must fail.
    with pytest.raises(TypeError):
        select_rule_router_thresholds_on_dev(  # type: ignore[call-arg]
            splits.train,
            store,
            tiers,
            oracle_labels=oracle_labels,
            models_yaml=models_yaml,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            default_body=default_body,
        )

    with pytest.raises(ValueError, match="Hard Gate 7"):
        select_rule_router_thresholds_on_dev(
            splits.train,
            store,
            tiers,
            oracle_labels=oracle_labels,
            models_yaml=models_yaml,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            default_body=default_body,
            test_items=[],
        )

    with pytest.raises(ValueError, match="Hard Gate 7"):
        select_rule_router_thresholds_on_dev(
            [*splits.train, splits.test[0]],
            store,
            tiers,
            oracle_labels=oracle_labels,
            models_yaml=models_yaml,
            sampling_params=sampling,
            tier_sampling_params=tier_sampling,
            default_body=default_body,
            test_items=splits.test,
        )

    sel = select_rule_router_thresholds_on_dev(
        splits.train,
        store,
        tiers,
        oracle_labels=oracle_labels,
        models_yaml=models_yaml,
        sampling_params=sampling,
        tier_sampling_params=tier_sampling,
        small_thresholds=(0.15, 0.25, 0.35),
        medium_thresholds=(0.30, 0.40, 0.68),
        margin_points=3.0,
        key_version="v1",
        default_body=default_body,
        test_items=splits.test,
    )
    assert sel.n_excluded_unsolvable >= 1
    assert sel.n_evaluated == len(splits.train) - sel.n_excluded_unsolvable
    assert sel.meets_margin is True
    assert 0.0 < sel.selected_small_threshold < sel.selected_medium_threshold < 1.0
    # Default medium_threshold=0.68 cannot route bucket-2 items (diff ~0.48) to large,
    # so selection must pick a lower medium threshold (<= 0.40) to meet B1 - 3.0.
    assert sel.selected_medium_threshold <= 0.40
    assert sel.selected_point.mean_score >= sel.b1_mean_score - 3.0

    # Test CLI wrapper end-to-end on synthetic temp files.
    exp_yaml = tmp_path / "exp.yaml"
    exp_yaml.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "experiment_id": "rule-thresh-test",
                "seed": 42,
                "key_version": "v1",
                "data_path": str(dataset_path),
                "models_config": str(models_yaml),
                "output_store_dir": str(tmp_path / "store-v1"),
                "sampling_params": sampling,
                "tier_sampling_params": tier_sampling,
                "collect": {"repeats": 1, "request_logprobs": True, "top_logprobs": 5},
            }
        ),
        encoding="utf-8",
    )
    oracle_jsonl = tmp_path / "oracle_labels.jsonl"
    oracle_jsonl.write_text(
        "".join(
            json.dumps(
                {
                    "item_id": iid,
                    "package": "numeric",
                    "scorer_type": "numeric",
                    "status": "labeled",
                    "oracle_label": lbl.label,
                    "non_monotonic": lbl.non_monotonic,
                }
            )
            + "\n"
            for iid, lbl in sorted(oracle_labels.items())
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "rule_thresh_out"
    rc = select_cli_main(
        [
            "--config",
            str(exp_yaml),
            "--dataset",
            str(dataset_path),
            "--oracle-labels",
            str(oracle_jsonl),
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc == 0
    assert (out_dir / "rule_threshold_selection.json").exists()
    assert (out_dir / "rule_threshold_selection.md").exists()
