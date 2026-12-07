"""Unit tests for the Phase 1.3 oracle smoke analysis script."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from sayzek.sim import RouteItem
from sayzek.sim.b0_b1 import (
    load_sampling_config,
    load_tier_pricing,
    resolve_output_key,
)
from sayzek.store import ImmutableParquetStore, OutputRecord
from sayzek.telemetry import (
    CostRecord,
    JsonlTelemetryWriter,
    StageTimings,
    TelemetryRecord,
    hash_text,
)


def _write_models_yaml(path: Path) -> None:
    payload = {
        "schema_version": 1,
        "defaults": {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
        "tiers": {
            "small": {
                "name": "gemma-4-31b",
                "revision": "gemma-4-31b@google/gemma-4-31b",
                "quantization": "provider-managed",
                "server": "evren",
                "price_per_1m_in_usd": 0.378,
                "price_per_1m_out_usd": 1.285,
                "extra_body": {},
            },
            "medium": {
                "name": "qwen3.8-flash-next",
                "revision": "qwen3.8-flash-next@qwen/qwen3.8-flash-next",
                "quantization": "provider-managed",
                "server": "evren",
                "price_per_1m_in_usd": 0.567,
                "price_per_1m_out_usd": 1.776,
                "extra_body": {},
            },
            "large": {
                "name": "glm-5.3",
                "revision": "glm-5.3@zai/glm-5.3-fp8",
                "quantization": "FP8",
                "server": "evren",
                "price_per_1m_in_usd": 5.293,
                "price_per_1m_out_usd": 16.635,
                "extra_body": {"chat_template_kwargs": {"enable_thinking": True}},
            },
        },
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def _write_exp_yaml(
    path: Path,
    *,
    experiment_id: str,
    data_path: Path,
    models_path: Path,
    store_dir: Path,
    large_thinking: bool,
    large_max_tokens: int,
) -> None:
    payload = {
        "schema_version": 1,
        "experiment_id": experiment_id,
        "seed": 42,
        "key_version": "v1",
        "data_path": str(data_path),
        "models_config": str(models_path),
        "output_store_dir": str(store_dir),
        "sampling_params": {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256},
        "tier_sampling_params": {
            "large": {
                "max_tokens": large_max_tokens,
                "chat_template_kwargs": {"enable_thinking": large_thinking},
            }
        },
        "collect": {
            "repeats": 3,
            "concurrency": 1,
            "request_logprobs": True,
            "top_logprobs": 5,
            "cached_input_weight": 0.03,
        },
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def _seed_synthetic_smoke_env(tmp_path: Path) -> dict[str, Path]:
    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    store_dir = tmp_path / "store-v1"
    store = ImmutableParquetStore(store_dir)

    smoke_items = [
        RouteItem(
            item_id="num-1",
            package="numeric",
            prompt="2+2 kaç eder?",
            gold_answer="4",
            scorer_type="numeric",
            template_id="tpl-num",
            source_group_id="grp-num",
        ),
        RouteItem(
            item_id="cls-1",
            package="classification",
            prompt="Bu olumlu mu olumsuz mu?",
            gold_answer="olumlu",
            scorer_type="label",
            template_id="tpl-cls",
            source_group_id="grp-cls",
        ),
        RouteItem(
            item_id="ext-1",
            package="extraction",
            prompt="Metinden ili çıkar: Ankara",
            gold_answer="Ankara",
            scorer_type="em_f1",
            template_id="tpl-ext",
            source_group_id="grp-ext",
        ),
        RouteItem(
            item_id="cmp-1",
            package="comparison",
            prompt="A ile B'yi karşılaştır.",
            gold_answer="Karşılaştırma özeti",
            scorer_type="rubric",
            rubric=["madde 1"],
            template_id="tpl-cmp",
            source_group_id="grp-cmp",
        ),
        RouteItem(
            item_id="agn-1",
            package="agent",
            prompt="Kargoyu sorgula.",
            gold_answer="tamam",
            scorer_type="state_match",
            agent_spec={
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "kargo_bul",
                            "parameters": {"type": "object", "properties": {}},
                        },
                    }
                ]
            },
            template_id="tpl-agn",
            source_group_id="grp-agn",
        ),
    ]
    # Include extra val/test items in full_dataset to verify split filtering.
    full_items = [
        *smoke_items,
        RouteItem(
            item_id="num-val",
            package="numeric",
            prompt="3+3 kaç?",
            gold_answer="6",
            scorer_type="numeric",
            template_id="tpl-val",
            source_group_id="grp-val",
        ),
        RouteItem(
            item_id="num-test",
            package="numeric",
            prompt="5+5 kaç?",
            gold_answer="10",
            scorer_type="numeric",
            template_id="tpl-test",
            source_group_id="grp-test",
        ),
    ]
    smoke_path = tmp_path / "smoke.jsonl"
    smoke_path.write_text(
        "".join(it.model_dump_json() + "\n" for it in smoke_items), encoding="utf-8"
    )
    full_path = tmp_path / "full.jsonl"
    full_path.write_text(
        "".join(it.model_dump_json() + "\n" for it in full_items), encoding="utf-8"
    )

    think_yaml = tmp_path / "think.yaml"
    nothink_yaml = tmp_path / "nothink.yaml"
    _write_exp_yaml(
        think_yaml,
        experiment_id="smoke-think",
        data_path=smoke_path,
        models_path=models_yaml,
        store_dir=store_dir,
        large_thinking=True,
        large_max_tokens=4096,
    )
    _write_exp_yaml(
        nothink_yaml,
        experiment_id="smoke-nothink",
        data_path=smoke_path,
        models_path=models_yaml,
        store_dir=store_dir,
        large_thinking=False,
        large_max_tokens=256,
    )

    tiers = load_tier_pricing(models_yaml)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}
    for cfg_path, tiers_to_write in (
        (think_yaml, ("small", "medium", "large")),
        (nothink_yaml, ("large",)),
    ):
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        sp, tsp = load_sampling_config(cfg, cfg_path)
        for tier_name in tiers_to_write:
            tier = tiers[tier_name]
            for item in smoke_items:
                for r in range(3):
                    key = resolve_output_key(
                        key_version="v1",
                        item=item,
                        tier=tier,
                        model_revision=tier.revision,
                        sampling_params=sp,
                        tier_sampling_params=tsp.get(tier_name),
                        default_body=default_body,
                        repeat_idx=r,
                        base_seed=42,
                        request_logprobs=True,
                        top_logprobs=5,
                    )
                    is_think_large = tier_name == "large" and cfg["experiment_id"] == "smoke-think"
                    is_cmp_med = tier_name == "medium" and item.package == "comparison"
                    ans = (
                        "4"
                        if item.package == "numeric"
                        else ("olumlu" if item.package == "classification" else "Ankara")
                    )
                    if tier_name == "large" and not is_think_large and item.package == "numeric":
                        ans = "yanlış"
                    store.put(
                        OutputRecord(
                            content_hash=key,
                            item_id=item.item_id,
                            tier=tier_name,
                            model_name=tier.name,
                            model_revision=tier.revision,
                            sampling_params_json="{}",
                            repeat_idx=r,
                            response_text=""
                            if (item.package == "agent" and tier_name == "large")
                            else ans,
                            tokens_in=100,
                            tokens_out=256 if is_cmp_med else (500 if is_think_large else 20),
                            cached_tokens_in=50 if tier_name != "small" else 0,
                            latency_ms=4000.0 if is_think_large else 500.0,
                            upstream_fingerprint=f"fp-{tier_name}-{r % 2}",
                            schema_version=2,
                            logprobs_json='{"content": [{"logprob": -0.1}]}',
                            tool_calls_json='[{"id":"c1"}]' if item.package == "agent" else None,
                            finish_reason="length"
                            if is_cmp_med
                            else ("tool_calls" if item.package == "agent" else "stop"),
                        )
                    )

    think_run = tmp_path / "run-think"
    nothink_run = tmp_path / "run-nothink"
    for run_dir, written, skipped, retries in (
        (think_run, 15, 0, 1),
        (nothink_run, 5, 10, 0),
    ):
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "collect_result.json").write_text(
            json.dumps(
                {
                    "revisions": {k: v.revision for k, v in tiers.items()},
                    "written": written,
                    "skipped": skipped,
                    "failed": 0,
                    "retries": retries,
                    "retry_wait_s": 2.0 * retries,
                    "tokens_in": 1500,
                    "tokens_out": 800,
                    "cached_tokens_in": 200,
                    "effective_quota_tokens": 2106.0,
                    "credits_charged": 0.015,
                    "stopped_for_quota": False,
                    "skipped_for_quota": 0,
                    "stopped_for_capacity": False,
                    "skipped_for_capacity": 0,
                    "failures": [],
                }
            ),
            encoding="utf-8",
        )
        writer = JsonlTelemetryWriter(run_dir / "collect-telemetry.jsonl")
        writer.write_sync(
            TelemetryRecord(
                request_id="col-probe-1",
                tenant="oracle-collector",
                route_decision="oracle-collect",
                tier="small",
                model_revision=tiers["small"].revision,
                tokens_in=10,
                tokens_out=1,
                stage_ms=StageTimings(upstream=200.0, total=200.0),
                cost=CostRecord(usd=0.0001),
                redacted=True,
                prompt_sha256=hash_text("Merhaba"),
            )
        )

    return {
        "think_yaml": think_yaml,
        "nothink_yaml": nothink_yaml,
        "think_run": think_run,
        "nothink_run": nothink_run,
        "full_path": full_path,
        "smoke_path": smoke_path,
    }


def test_analyze_oracle_smoke_computes_tokens_truncation_fingerprints_and_latency(
    tmp_path: Path,
) -> None:
    """Smoke analyzer summarizes weighted tokens, length truncation, fingerprints, latency."""
    from scripts.analyze_oracle_smoke import analyze_oracle_smoke, main, render_smoke_markdown

    env = _seed_synthetic_smoke_env(tmp_path)
    summary = analyze_oracle_smoke(
        think_config_path=env["think_yaml"],
        nothink_config_path=env["nothink_yaml"],
        think_run_dirs=[env["think_run"]],
        nothink_run_dirs=[env["nothink_run"]],
        full_dataset_path=env["full_path"],
        full_train_val_counts={
            "numeric": 100,
            "classification": 100,
            "extraction": 100,
            "comparison": 100,
            "agent": 100,
        },
    )

    assert summary["smoke_items_count"] == 5
    # Verify weighted token formula: uncached_in + 0.03*cached_in + out.
    # For small: 100 uncached + 0 + 20 = 120.0; medium: 50 + 1.5 + 256 (cmp) or 20 (others).
    assert summary["tiers_think"]["small"]["weighted_tokens_per_call"] == pytest.approx(120.0)
    assert summary["tiers_think"]["medium"]["finish_reason_counts"]["length"] == 3
    assert summary["tiers_think"]["small"]["unique_fingerprints"] == 2
    assert summary["tiers_think"]["small"]["multi_fingerprint_items"] == 5
    # large think-on = 4.0s/call vs think-off = 0.5s/call
    assert summary["tiers_think"]["large"]["latency_s"]["mean"] == pytest.approx(4.0)
    assert summary["tiers_nothink"]["large"]["latency_s"]["mean"] == pytest.approx(0.5)
    # Auto-scorable subset = 4 packages (agent, numeric, classification, extraction);
    # only comparison is excluded.
    assert summary["aud_res_09d"]["auto_scorable_items"] == 4
    assert summary["aud_res_09d"]["excluded_items"] == 1
    assert "agent" in summary["aud_res_09d"]["per_package_mean_scores"]
    assert (
        summary["aud_res_09d"]["large_think_mean_score"]
        > summary["aud_res_09d"]["large_nothink_mean_score"]
    )
    # 500 train+val items * 3 repeats * (0.5 + 0.5 + 4.0)s = 7500s = 2.0833 hours at conc=1
    assert summary["projections"]["full_train_val_items"] == 500
    assert summary["projections"]["equal_weight_hours_conc1"] == pytest.approx(7500.0 / 3600.0)

    out_dir = tmp_path / "report"
    rc = main(
        [
            "--think-config",
            str(env["think_yaml"]),
            "--nothink-config",
            str(env["nothink_yaml"]),
            "--think-runs",
            str(env["think_run"]),
            "--nothink-runs",
            str(env["nothink_run"]),
            "--full-dataset",
            str(env["full_path"]),
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc == 0
    md = render_smoke_markdown(summary)
    assert (out_dir / "summary.json").exists()
    assert (out_dir / "README.md").exists()
    assert "AUD-RES-09d" in md
    assert "AUD-RES-09e" in md
    assert "finish_reason" in md
