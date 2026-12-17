"""TDD unit tests for Kart R oracle labeling prep."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml

from sayzek.manifest import sha256_file
from sayzek.sim.b0_b1 import (
    RouteItem,
    load_sampling_config,
    load_tier_pricing,
    resolve_output_key,
    score_item,
)
from sayzek.sim.splits import build_split_manifest, split_route_items
from sayzek.store import ImmutableParquetStore, OutputRecord


def _write_synthetic_split_files(
    tmp_path: Path,
    items: Sequence[RouteItem],
    *,
    seed: int = 42,
    prefix: str = "split",
) -> tuple[Path, Path]:
    """Write synthetic split source JSONL and matching SplitManifest JSON."""
    src_path = tmp_path / f"{prefix}_source.jsonl"
    src_path.write_text(
        "".join(item.model_dump_json() + "\n" for item in items),
        encoding="utf-8",
    )
    splits = split_route_items(items, seed=seed)
    manifest = build_split_manifest(splits, seed=seed, dataset_sha256=sha256_file(src_path))
    manifest_path = tmp_path / f"{prefix}_manifest.json"
    manifest_path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return src_path, manifest_path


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
            },
            "medium": {
                "name": "qwen3.8-flash-next",
                "revision": "qwen3.8-flash-next@qwen/qwen3.8-flash-next",
                "quantization": "provider-managed",
                "server": "evren",
                "price_per_1m_in_usd": 0.567,
                "price_per_1m_out_usd": 1.776,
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
    data_path: Path,
    models_path: Path,
    store_dir: Path,
    scorer_version: str = "v1.2",
) -> None:
    payload = {
        "schema_version": 1,
        "experiment_id": "oracle-kart-r-test",
        "seed": 42,
        "key_version": "v1",
        "data_path": str(data_path),
        "models_config": str(models_path),
        "output_store_dir": str(store_dir),
        "scorer_version": scorer_version,
        "sampling_params": {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256},
        "tier_sampling_params": {
            "large": {
                "max_tokens": 4096,
                "chat_template_kwargs": {"enable_thinking": True},
            }
        },
        "collect": {"repeats": 3, "request_logprobs": True, "top_logprobs": 5},
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def _make_record(
    key: str,
    item: RouteItem,
    tier_name: str,
    rev: str,
    rep: int,
    text: str,
    *,
    finish_reason: str | None = "stop",
    tool_calls_json: str | None = None,
    upstream_fingerprint: str | None = None,
) -> OutputRecord:
    return OutputRecord(
        content_hash=key,
        item_id=item.item_id,
        tier=tier_name,
        model_name=tier_name,
        model_revision=rev,
        sampling_params_json="{}",
        repeat_idx=rep,
        response_text=text,
        tokens_in=50,
        tokens_out=10,
        latency_ms=120.0,
        upstream_fingerprint=upstream_fingerprint,
        schema_version=2,
        tool_calls_json=tool_calls_json,
        finish_reason=finish_reason,
    )


def _populate_item_records(
    store: ImmutableParquetStore,
    item: RouteItem,
    tiers: dict[str, Any],
    sp: dict[str, Any],
    tsp: dict[str, dict[str, Any]],
    default_body: dict[str, Any],
    spec: dict[str, list[tuple[str, str | None, str | None, str | None]]],
) -> dict[str, list[str]]:
    """Populate store records; spec[tier] = list of (text, finish_reason, tool_calls_json, fp)."""
    hashes_by_tier: dict[str, list[str]] = {}
    for tier_name, entries in spec.items():
        tier = tiers[tier_name]
        tier_hashes: list[str] = []
        for rep, (text, finish_reason, tc_json, fp) in enumerate(entries):
            key = resolve_output_key(
                key_version="v1",
                item=item,
                tier=tier,
                model_revision=tier.revision,
                sampling_params=sp,
                tier_sampling_params=tsp.get(tier_name),
                default_body=default_body,
                repeat_idx=rep,
                base_seed=42,
            )
            store.put(
                _make_record(
                    key,
                    item,
                    tier_name,
                    tier.revision,
                    rep,
                    text,
                    finish_reason=finish_reason,
                    tool_calls_json=tc_json,
                    upstream_fingerprint=fp,
                )
            )
            tier_hashes.append(key)
        hashes_by_tier[tier_name] = tier_hashes
    return hashes_by_tier


def test_duplicate_content_hash_selects_only_current_config_hash(tmp_path: Path) -> None:
    """Only records matching the current config content_hash are selected when duplicates exist."""
    from sayzek.sim.oracle_pipeline import build_oracle_labels, build_oracle_manifest

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")

    current_item = RouteItem(
        item_id="cls-dup-1",
        package="classification",
        prompt="Bu metnin kategorisi nedir? Güncel metin.",
        gold_answer="finans",
        scorer_type="label",
        template_id="t-cls-1",
        source_group_id="g-cls-1",
    )
    old_prompt_item = current_item.model_copy(
        update={"prompt": "Bu metnin kategorisi nedir? Eski metin."}
    )

    data_path = tmp_path / "items.jsonl"
    data_path.write_text(current_item.model_dump_json() + "\n", encoding="utf-8")
    exp_yaml = tmp_path / "exp.yaml"
    _write_exp_yaml(
        exp_yaml, data_path=data_path, models_path=models_yaml, store_dir=store.root_dir
    )
    sp, tsp = load_sampling_config(yaml.safe_load(exp_yaml.read_text(encoding="utf-8")), exp_yaml)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    # 1) Stale old-prompt records in all 3 tiers (wrong answer, should be ignored).
    _populate_item_records(
        store,
        old_prompt_item,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [("spor", "stop", None, "fp-old")] * 3,
            "medium": [("spor", "stop", None, "fp-old")] * 3,
            "large": [("spor", "stop", None, "fp-old")] * 3,
        },
    )

    # 2) Stale large thinking-off records for current item (should be ignored).
    large_thinking_off_tsp = {
        "large": {"max_tokens": 256, "chat_template_kwargs": {"enable_thinking": False}}
    }
    _populate_item_records(
        store,
        current_item,
        tiers,
        sp,
        large_thinking_off_tsp,
        default_body,
        {"large": [("saglik", "stop", None, "fp-nothink")] * 3},
    )

    # 3) Current config records for current item.
    expected_hashes = _populate_item_records(
        store,
        current_item,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [("finans", "stop", None, "fp-s")] * 3,
            "medium": [("spor", "stop", None, "fp-m")] * 3,
            "large": [("finans", "stop", None, "fp-l")] * 3,
        },
    )

    labels, summary = build_oracle_labels(
        [current_item],
        store,
        tiers,
        sampling_params=sp,
        tier_sampling_params=tsp,
        key_version="v1",
        default_body=default_body,
    )
    assert len(labels) == 1
    row = labels[0]
    assert row.oracle_label == "small"
    assert row.non_monotonic is True
    assert row.content_hashes_by_tier == expected_hashes
    assert summary.total_items == 1
    assert summary.labeled_items == 1

    manifest = build_oracle_manifest(
        labels,
        config_path=exp_yaml,
        data_path=data_path,
        store_dir=store.root_dir,
        agent_scoring="first_step",
        collection_scorer_version="v1.2",
        collection_scorer_version_source="collection_manifest",
        collection_manifest_paths=[],
        allow_partial=False,
    )
    expected_all_hashes = sorted(h for tier_hs in expected_hashes.values() for h in tier_hs)
    assert manifest.used_content_hashes == expected_all_hashes
    assert manifest.used_content_hashes_count == 9


def test_quality_flags_tool_calls_non_empty_with_blank_text() -> None:
    """tool_calls populated with blank text must mark is_empty=False."""
    from sayzek.sim.oracle_pipeline import compute_quality_flags

    item = RouteItem(
        item_id="agn-1",
        package="agent",
        prompt="Arama yap",
        gold_answer="{}",
        scorer_type="state_match",
        template_id="t1",
        source_group_id="g1",
    )
    tc = '[{"id":"c1","type":"function","function":{"name":"lookup","arguments":"{}"}}]'
    rec_tc = _make_record(
        "hash1",
        item,
        "small",
        "rev",
        0,
        "   ",
        finish_reason="tool_calls",
        tool_calls_json=tc,
    )
    flags_tc = compute_quality_flags(rec_tc)
    assert flags_tc.finish_reason == "tool_calls"
    assert flags_tc.is_truncated is False
    assert flags_tc.is_empty is False

    for empty_tc in (None, "", "  ", "[]"):
        rec_empty = _make_record(
            "hash2",
            item,
            "small",
            "rev",
            0,
            "  \n",
            finish_reason="stop",
            tool_calls_json=empty_tc,
        )
        flags_empty = compute_quality_flags(rec_empty)
        assert flags_empty.is_empty is True
        assert flags_empty.is_truncated is False


def test_quality_flags_length_and_empty_both_true_and_primary_fails(tmp_path: Path) -> None:
    """length+empty fails naturally via scorer; truncated non-empty keeps raw primary score."""
    from sayzek.sim.oracle_pipeline import build_oracle_labels

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")

    item = RouteItem(
        item_id="num-trunc-1",
        package="numeric",
        prompt="5+5=?",
        gold_answer="10",
        scorer_type="numeric",
        template_id="t-num-1",
        source_group_id="g-num-1",
    )
    sp = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tsp = {"large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}}
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    _populate_item_records(
        store,
        item,
        tiers,
        sp,
        tsp,
        default_body,
        {
            # small: 2/3 length+empty (fails naturally in scorer -> 0.0), 1 stop correct
            "small": [
                ("", "length", None, "fp-s"),
                ("", "length", None, "fp-s"),
                ("10", "stop", None, "fp-s"),
            ],
            # medium: 2/3 length with valid answer "10" -> raw primary score preserved (100.0)
            "medium": [
                ("10", "length", None, "fp-m"),
                ("10", "length", None, "fp-m"),
                ("10", "stop", None, "fp-m"),
            ],
            "large": [("10", "stop", None, "fp-l")] * 3,
        },
    )

    labels, _summary = build_oracle_labels(
        [item],
        store,
        tiers,
        sampling_params=sp,
        tier_sampling_params=tsp,
        key_version="v1",
        default_body=default_body,
    )
    row = labels[0]
    assert row.repeat_flags_by_tier["small"][0].is_truncated is True
    assert row.repeat_flags_by_tier["small"][0].is_empty is True
    assert row.repeat_flags_by_tier["medium"][0].is_truncated is True
    assert row.repeat_flags_by_tier["medium"][0].is_empty is False

    # length+empty naturally scores 0.0 via scorer; medium length+"10" keeps raw 100.0.
    assert row.sufficient_by_tier["small"] is False
    assert row.repeat_scores_by_tier["small"] == [0.0, 0.0, 100.0]
    assert row.sufficient_by_tier["medium"] is True
    assert row.repeat_scores_by_tier["medium"] == [100.0, 100.0, 100.0]
    assert row.oracle_label == "medium"


def test_primary_preserves_raw_score_for_truncated_non_empty_response(tmp_path: Path) -> None:
    """Fix 1a: truncated response containing correct numeric answer keeps scorer score (>0)."""
    from sayzek.sim.oracle_pipeline import build_oracle_labels

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")

    item = RouteItem(
        item_id="num-trunc-raw",
        package="numeric",
        prompt="6+6=?",
        gold_answer="12",
        scorer_type="numeric",
        template_id="t-tr-raw",
        source_group_id="g-tr-raw",
    )
    sp = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tsp = {"large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}}
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    _populate_item_records(
        store,
        item,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [
                ("12", "length", None, "fp-s"),
                ("12", "length", None, "fp-s"),
                ("12", "stop", None, "fp-s"),
            ],
            "medium": [("12", "stop", None, "fp-m")] * 3,
            "large": [("12", "stop", None, "fp-l")] * 3,
        },
    )

    labels, _summary = build_oracle_labels(
        [item],
        store,
        tiers,
        sampling_params=sp,
        tier_sampling_params=tsp,
        key_version="v1",
        default_body=default_body,
    )
    row = labels[0]
    assert row.repeat_flags_by_tier["small"][0].is_truncated is True
    assert row.repeat_flags_by_tier["small"][0].is_empty is False
    assert row.repeat_scores_by_tier["small"] == [100.0, 100.0, 100.0]
    assert row.sufficient_by_tier["small"] is True
    assert row.oracle_label == "small"


def test_primary_preserves_score_overrides_on_truncated_record(tmp_path: Path) -> None:
    """Fix 1b: score_overrides value on a truncated record is preserved as-is in primary."""
    from sayzek.sim.oracle_pipeline import build_oracle_labels

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")

    item = RouteItem(
        item_id="num-ov-trunc",
        package="numeric",
        prompt="1+1=?",
        gold_answer="2",
        scorer_type="numeric",
        template_id="t-ov",
        source_group_id="g-ov",
    )
    sp = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tsp = {"large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}}
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    _populate_item_records(
        store,
        item,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [("", "length", None, "fp-s")] * 3,
            "medium": [("0", "stop", None, "fp-m")] * 3,
            "large": [("2", "stop", None, "fp-l")] * 3,
        },
    )

    overrides = {("num-ov-trunc", "small", r): 1.0 for r in range(3)}
    labels, _summary = build_oracle_labels(
        [item],
        store,
        tiers,
        sampling_params=sp,
        tier_sampling_params=tsp,
        key_version="v1",
        default_body=default_body,
        score_overrides=overrides,
    )
    assert labels[0].repeat_scores_by_tier["small"] == [1.0, 1.0, 1.0]


def test_empty_response_naturally_fails_all_auto_scorers() -> None:
    """Fix 1c: empty text without tool_calls scores < threshold in every auto scorer."""
    from sayzek.scoring.oracle import threshold_for_scorer

    cases: list[tuple[RouteItem, tuple[str, ...]]] = [
        (
            RouteItem(
                item_id="emp-num",
                package="numeric",
                prompt="2+2?",
                gold_answer="4",
                scorer_type="numeric",
                template_id="t1",
                source_group_id="g1",
            ),
            ("full_trace",),
        ),
        (
            RouteItem(
                item_id="emp-lbl",
                package="classification",
                prompt="Kategori?",
                gold_answer="finans",
                scorer_type="label",
                template_id="t2",
                source_group_id="g2",
            ),
            ("full_trace",),
        ),
        (
            RouteItem(
                item_id="emp-emf1",
                package="extraction",
                prompt="Başkent?",
                gold_answer="Ankara",
                scorer_type="em_f1",
                template_id="t3",
                source_group_id="g3",
            ),
            ("full_trace",),
        ),
        (
            RouteItem(
                item_id="emp-agn",
                package="agent",
                prompt="Ara",
                gold_answer=json.dumps(
                    {
                        "expected_final_state": {"ok": True},
                        "expected_tool_trace": [{"name": "lookup", "arguments": {"id": "1"}}],
                    }
                ),
                scorer_type="state_match",
                agent_spec={
                    "tools": [
                        {
                            "type": "function",
                            "function": {
                                "name": "lookup",
                                "parameters": {
                                    "type": "object",
                                    "properties": {"id": {"type": "string"}},
                                    "required": ["id"],
                                },
                            },
                        }
                    ]
                },
                template_id="t4",
                source_group_id="g4",
            ),
            ("first_step", "full_trace"),
        ),
    ]

    for item, modes in cases:
        thresh = threshold_for_scorer(item.scorer_type)
        for mode in modes:
            for blank in ("", "   \n"):
                for tc in (None, "[]"):
                    sc = score_item(
                        item,
                        blank,
                        tool_calls_json=tc,
                        agent_scoring=mode,  # type: ignore[arg-type]
                    )
                    assert sc < thresh, (
                        f"{item.scorer_type} ({mode}) passed empty response with score={sc}"
                    )


def test_sensitivity_excl_truncated_variants_and_undetermined(tmp_path: Path) -> None:
    """Sensitivity excludes truncated repeats, preserves 2/3, marks 0-valid as undetermined."""
    from sayzek.sim.oracle_pipeline import build_oracle_labels

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")
    sp = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tsp = {"large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}}
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    # Item A: small 1 truncated + 1 correct + 1 wrong -> primary=1/3 False, sensitivity=1/2 False.
    # medium 2 truncated + 1 correct -> primary=1/3 False, sensitivity=1/1 True (medium).
    # large 3 stop correct -> primary=large, sensitivity=medium (variant changed).
    item_changed = RouteItem(
        item_id="num-sens-change",
        package="numeric",
        prompt="2+2=?",
        gold_answer="4",
        scorer_type="numeric",
        template_id="t-a",
        source_group_id="g-a",
    )
    # Item B: 1 truncated + 2 correct on small (n_valid=2 -> True); large 3/3 -> undetermined.
    item_undet = RouteItem(
        item_id="num-sens-undet",
        package="numeric",
        prompt="3+3=?",
        gold_answer="6",
        scorer_type="numeric",
        template_id="t-b",
        source_group_id="g-b",
    )
    # Item C: comparison (rubric) remains deferred, flags still populated
    item_cmp = RouteItem(
        item_id="cmp-def-1",
        package="comparison",
        prompt="Kıyasla",
        gold_answer="x",
        scorer_type="rubric",
        rubric=["kriter 1"],
        template_id="t-c",
        source_group_id="g-c",
    )

    _populate_item_records(
        store,
        item_changed,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [
                ("", "length", None, "fp-s"),
                ("4", "stop", None, "fp-s"),
                ("0", "stop", None, "fp-s"),
            ],
            "medium": [
                ("", "length", None, "fp-m"),
                ("", "length", None, "fp-m"),
                ("4", "stop", None, "fp-m"),
            ],
            "large": [("4", "stop", None, "fp-l")] * 3,
        },
    )
    _populate_item_records(
        store,
        item_undet,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [
                ("6", "length", None, "fp-s"),
                ("6", "stop", None, "fp-s"),
                ("6", "stop", None, "fp-s"),
            ],
            "medium": [("0", "stop", None, "fp-m")] * 3,
            "large": [("", "length", None, "fp-l")] * 3,
        },
    )
    _populate_item_records(
        store,
        item_cmp,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [("kısa", "length", None, "fp-s")] * 3,
            "medium": [("orta", "stop", None, "fp-m")] * 3,
            "large": [("uzun", "stop", None, "fp-l")] * 3,
        },
    )

    labels, summary = build_oracle_labels(
        [item_changed, item_undet, item_cmp],
        store,
        tiers,
        sampling_params=sp,
        tier_sampling_params=tsp,
        key_version="v1",
        default_body=default_body,
    )
    by_id = {row.item_id: row for row in labels}

    row_a = by_id["num-sens-change"]
    assert row_a.oracle_label == "large"
    assert row_a.sensitivity_excl_truncated is not None
    assert row_a.sensitivity_excl_truncated.n_valid_repeats_by_tier == {
        "small": 2,
        "medium": 1,
        "large": 3,
    }
    assert row_a.sensitivity_excl_truncated.sufficient_by_tier == {
        "small": False,
        "medium": True,
        "large": True,
    }
    assert row_a.sensitivity_excl_truncated.oracle_label == "medium"

    row_b = by_id["num-sens-undet"]
    assert row_b.oracle_label == "small"
    assert row_b.sensitivity_excl_truncated is not None
    assert row_b.sensitivity_excl_truncated.n_valid_repeats_by_tier == {
        "small": 2,
        "medium": 3,
        "large": 0,
    }
    assert row_b.sensitivity_excl_truncated.sufficient_by_tier == {
        "small": True,
        "medium": False,
        "large": None,
    }
    assert row_b.sensitivity_excl_truncated.oracle_label == "undetermined"
    assert row_b.sensitivity_excl_truncated.non_monotonic is None

    row_c = by_id["cmp-def-1"]
    assert row_c.status == "deferred"
    assert row_c.defer_reason == "rubric_scorer_pending"
    assert row_c.oracle_label is None
    assert len(row_c.repeat_flags_by_tier["small"]) == 3
    assert all(f.is_truncated for f in row_c.repeat_flags_by_tier["small"])
    assert row_c.sensitivity_excl_truncated is not None
    assert row_c.sensitivity_excl_truncated.oracle_label is None
    assert row_c.sensitivity_excl_truncated.n_valid_repeats_by_tier == {
        "small": 0,
        "medium": 3,
        "large": 3,
    }

    assert summary.default_label_variant == "primary"
    assert summary.label_variants == ["primary", "sensitivity_excl_truncated"]
    assert summary.label_counts == {"large": 1, "small": 1}
    assert summary.sensitivity_label_counts == {"medium": 1, "undetermined": 1}
    assert summary.sensitivity_undetermined_count == 1
    assert summary.variant_changed_items == 2


def test_missing_record_default_errors_and_allow_partial_marks_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Missing records fail by default; --allow-partial marks pending_collection."""
    from scripts.label_oracle import main as label_cli_main

    from sayzek.sim.oracle_pipeline import build_oracle_labels

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")

    item = RouteItem(
        item_id="num-part-1",
        package="numeric",
        prompt="7+8=?",
        gold_answer="15",
        scorer_type="numeric",
        template_id="t-p",
        source_group_id="g-p",
    )
    data_path = tmp_path / "items.jsonl"
    data_path.write_text(item.model_dump_json() + "\n", encoding="utf-8")
    exp_yaml = tmp_path / "exp.yaml"
    _write_exp_yaml(
        exp_yaml, data_path=data_path, models_path=models_yaml, store_dir=store.root_dir
    )
    sp, tsp = load_sampling_config(yaml.safe_load(exp_yaml.read_text(encoding="utf-8")), exp_yaml)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    # Only populate small and medium; leave large missing.
    _populate_item_records(
        store,
        item,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [("15", "stop", None, "fp-s")] * 3,
            "medium": [("15", "stop", None, "fp-m")] * 3,
        },
    )

    with pytest.raises(KeyError):
        build_oracle_labels(
            [item],
            store,
            tiers,
            sampling_params=sp,
            tier_sampling_params=tsp,
            key_version="v1",
            default_body=default_body,
            allow_partial=False,
        )

    split_src, split_mf = _write_synthetic_split_files(tmp_path, [item])
    out_err = tmp_path / "out_err"
    with caplog.at_level("ERROR"):
        rc_err = label_cli_main(
            [
                "--config",
                str(exp_yaml),
                "--split-source",
                str(split_src),
                "--split-manifest",
                str(split_mf),
                "--out-dir",
                str(out_err),
            ]
        )
    assert rc_err == 1
    assert "Missing" in caplog.text

    def _forbid_put(_self: Any, _rec: Any) -> Path:
        raise AssertionError("store.put must not be called when allow_partial=True")

    monkeypatch.setattr(ImmutableParquetStore, "put", _forbid_put)

    out_ok = tmp_path / "out_partial"
    rc_ok = label_cli_main(
        [
            "--config",
            str(exp_yaml),
            "--split-source",
            str(split_src),
            "--split-manifest",
            str(split_mf),
            "--allow-partial",
            "--out-dir",
            str(out_ok),
        ]
    )
    assert rc_ok == 0

    rows = [
        json.loads(line)
        for line in (out_ok / "oracle_labels.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "pending_collection"
    assert row["tier_status_by_tier"] == {
        "small": "complete",
        "medium": "complete",
        "large": "pending_collection",
    }
    assert len(row["repeat_flags_by_tier"]["small"]) == 3
    assert len(row["repeat_flags_by_tier"]["large"]) == 0

    summary_data = json.loads((out_ok / "oracle_summary.json").read_text(encoding="utf-8"))
    assert summary_data["allow_partial"] is True
    assert summary_data["pending_collection_items"] == 1
    assert summary_data["overwrite_protection_verified"] is False
    assert summary_data["tier_coverage"]["small"]["complete_items"] == 1
    assert summary_data["tier_coverage"]["small"]["pending_collection_items"] == 0
    assert summary_data["tier_coverage"]["large"]["complete_items"] == 0
    assert summary_data["tier_coverage"]["large"]["pending_collection_items"] == 1
    assert summary_data["tier_coverage"]["large"]["collected_repeats"] == 0
    assert summary_data["tier_coverage"]["large"]["expected_repeats"] == 3


def test_hard_gate_7_rejects_test_split_items(tmp_path: Path) -> None:
    """Hard Gate 7: test split items/paths/overlaps must raise or exit non-zero."""
    from scripts.label_oracle import main as label_cli_main

    from sayzek.sim.oracle_pipeline import build_oracle_labels, load_route_items_non_test

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")
    sp = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tsp = {"large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}}
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    item = RouteItem(
        item_id="num-hg7-1",
        package="numeric",
        prompt="1+1=?",
        gold_answer="2",
        scorer_type="numeric",
        template_id="t-hg7",
        source_group_id="g-hg7",
    )

    # 1) Direct item_splits={"num-hg7-1": "test"} raises ValueError
    with pytest.raises(ValueError, match="Hard Gate 7"):
        build_oracle_labels(
            [item],
            store,
            tiers,
            sampling_params=sp,
            tier_sampling_params=tsp,
            key_version="v1",
            default_body=default_body,
            item_splits={item.item_id: "test"},
        )

    # 2) test_items overlap raises ValueError
    with pytest.raises(ValueError, match="Hard Gate 7"):
        build_oracle_labels(
            [item],
            store,
            tiers,
            sampling_params=sp,
            tier_sampling_params=tsp,
            key_version="v1",
            default_body=default_body,
            test_items=[item],
        )

    # 3) JSONL path under .../test/... raises ValueError
    test_dir = tmp_path / "test"
    test_dir.mkdir()
    test_dir_file = test_dir / "items.jsonl"
    test_dir_file.write_text(item.model_dump_json() + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Hard Gate 7"):
        load_route_items_non_test(test_dir_file)

    # 4) JSONL row with "split": "test" causes CLI exit 1
    split_test_file = tmp_path / "has_test_split.jsonl"
    payload = item.model_dump()
    payload["split"] = "test"
    split_test_file.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    exp_yaml = tmp_path / "exp.yaml"
    _write_exp_yaml(
        exp_yaml, data_path=split_test_file, models_path=models_yaml, store_dir=store.root_dir
    )
    rc = label_cli_main(["--config", str(exp_yaml), "--out-dir", str(tmp_path / "out_hg7")])
    assert rc == 1


def test_verify_non_test_split_membership_synthetic_cases(tmp_path: Path) -> None:
    """Fix 2: membership check rejects test/unknown items, hash mismatch, and --test-items."""
    from scripts.label_oracle import build_parser
    from scripts.label_oracle import main as label_cli_main

    from sayzek.sim.oracle_pipeline import verify_non_test_split_membership

    synthetic_items = [
        RouteItem(
            item_id=f"syn-{idx}",
            package="numeric",
            prompt=f"SECRET_PROMPT_{idx}",
            gold_answer=str(idx),
            scorer_type="numeric",
            template_id=f"tpl-{idx}",
            source_group_id=f"grp-{idx}",
        )
        for idx in range(10)
    ]
    split_src, split_mf = _write_synthetic_split_files(tmp_path, synthetic_items, seed=42)
    splits = split_route_items(synthetic_items, seed=42)
    assert len(splits.train) > 0
    assert len(splits.test) > 0
    train_val = [*splits.train, *splits.val]

    # 1) Valid train ∪ val passes.
    verified = verify_non_test_split_membership(
        train_val,
        split_source=split_src,
        split_manifest=split_mf,
        split_seed=42,
    )
    assert verified.counts["test"] == len(splits.test)

    # 2) Test split item raises ValueError without leaking prompt/gold_answer content.
    test_item = splits.test[0]
    with pytest.raises(ValueError, match="Hard Gate 7") as exc_info:
        verify_non_test_split_membership(
            [*train_val, test_item],
            split_source=split_src,
            split_manifest=split_mf,
            split_seed=42,
        )
    msg = str(exc_info.value)
    assert test_item.item_id in msg
    assert "SECRET_PROMPT" not in msg

    # 3) Unknown item_id outside train ∪ val raises ValueError without content leak.
    unknown = RouteItem(
        item_id="unknown-999",
        package="numeric",
        prompt="SECRET_UNKNOWN_PROMPT",
        gold_answer="999",
        scorer_type="numeric",
        template_id="tpl-unk",
        source_group_id="grp-unk",
    )
    with pytest.raises(ValueError, match="unknown-999") as unk_exc:
        verify_non_test_split_membership(
            [*train_val, unknown],
            split_source=split_src,
            split_manifest=split_mf,
            split_seed=42,
        )
    assert "SECRET_UNKNOWN_PROMPT" not in str(unk_exc.value)

    # 4) Manifest membership_sha256 mismatch raises ValueError.
    bad_mf = tmp_path / "bad_manifest.json"
    mf_payload = json.loads(split_mf.read_text(encoding="utf-8"))
    mf_payload["membership_sha256"]["test"] = "0" * 64
    bad_mf.write_text(json.dumps(mf_payload), encoding="utf-8")
    with pytest.raises(ValueError, match="membership_sha256"):
        verify_non_test_split_membership(
            train_val,
            split_source=split_src,
            split_manifest=bad_mf,
            split_seed=42,
        )

    # 5) --test-items option is removed from CLI parser.
    with pytest.raises(SystemExit) as sys_exc:
        build_parser().parse_args(["--config", "c.yaml", "--test-items", "t.jsonl"])
    assert sys_exc.value.code == 2

    # 6) CLI rejects test item even when --allow-partial is enabled.
    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    bad_data = tmp_path / "includes_test.jsonl"
    bad_data.write_text(
        "".join(it.model_dump_json() + "\n" for it in [splits.train[0], test_item]),
        encoding="utf-8",
    )
    exp_yaml = tmp_path / "exp_hg7.yaml"
    _write_exp_yaml(
        exp_yaml,
        data_path=bad_data,
        models_path=models_yaml,
        store_dir=tmp_path / "store-v1",
    )
    rc_partial = label_cli_main(
        [
            "--config",
            str(exp_yaml),
            "--split-source",
            str(split_src),
            "--split-manifest",
            str(split_mf),
            "--allow-partial",
            "--out-dir",
            str(tmp_path / "out_partial_hg7"),
        ]
    )
    assert rc_partial == 1


def test_verify_non_test_split_membership_real_train_val_1768() -> None:
    """Fix 2: real train_val_1768_v1_draft3.jsonl passes canonical v1_draft3 split manifest."""
    from sayzek.sim.oracle_pipeline import (
        load_route_items_non_test,
        verify_non_test_split_membership,
    )

    items, item_splits = load_route_items_non_test(
        Path("data/routebench/train_val_1768_v1_draft3.jsonl")
    )
    assert len(items) == 1768
    assert item_splits == {}
    manifest = verify_non_test_split_membership(items)
    assert manifest.counts == {"train": 1456, "val": 312, "test": 1176}


def test_oracle_manifest_provenance_and_collection_scorer_version(tmp_path: Path) -> None:
    """oracle_manifest.json records provenance: versions, sha256, config, hashes, git SHA."""
    from scripts.label_oracle import main as label_cli_main

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")

    item = RouteItem(
        item_id="num-prov-1",
        package="numeric",
        prompt="9+1=?",
        gold_answer="10",
        scorer_type="numeric",
        template_id="t-prov",
        source_group_id="g-prov",
    )
    data_path = tmp_path / "items.jsonl"
    data_path.write_text(item.model_dump_json() + "\n", encoding="utf-8")
    exp_yaml = tmp_path / "exp.yaml"
    _write_exp_yaml(
        exp_yaml,
        data_path=data_path,
        models_path=models_yaml,
        store_dir=store.root_dir,
        scorer_version="v1.2",
    )
    sp, tsp = load_sampling_config(yaml.safe_load(exp_yaml.read_text(encoding="utf-8")), exp_yaml)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    hashes = _populate_item_records(
        store,
        item,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [("10", "stop", None, "fp-s")] * 3,
            "medium": [("10", "stop", None, "fp-m")] * 3,
            "large": [("10", "stop", None, "fp-l")] * 3,
        },
    )

    collect_manifest = tmp_path / "collect_manifest.json"
    collect_manifest.write_text(
        json.dumps({"scorer_version": "v1.2", "data_sha256": sha256_file(data_path)}),
        encoding="utf-8",
    )

    split_src, split_mf = _write_synthetic_split_files(tmp_path, [item])
    out_dir = tmp_path / "oracle_out"
    rc = label_cli_main(
        [
            "--config",
            str(exp_yaml),
            "--split-source",
            str(split_src),
            "--split-manifest",
            str(split_mf),
            "--collection-manifest",
            str(collect_manifest),
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc == 0

    manifest_path = out_dir / "oracle_manifest.json"
    assert manifest_path.exists()
    assert b"\r\n" not in manifest_path.read_bytes()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["scorer_version"] == "v1.4"
    assert manifest["agent_scoring"] == "first_step"
    assert manifest["collection_scorer_version"] == "v1.2"
    assert manifest["collection_scorer_version_source"] == "collection_manifest"
    assert manifest["data_sha256"] == sha256_file(data_path)
    assert manifest["config_path"] == exp_yaml.as_posix()
    assert manifest["default_label_variant"] == "primary"
    assert manifest["label_variants"] == ["primary", "sensitivity_excl_truncated"]
    assert bool(manifest["git_commit"])
    expected_hashes = sorted(h for hs in hashes.values() for h in hs)
    assert manifest["used_content_hashes"] == expected_hashes
    assert manifest["used_content_hashes_count"] == 9


def test_report_oracle_labels_script_all_tables_and_section_filter(tmp_path: Path) -> None:
    """Read-only report script produces tables (a)-(d) and respects --sections filter."""
    from scripts.report_oracle_labels import main as report_cli_main

    from sayzek.sim.oracle_pipeline import build_oracle_labels, write_oracle_artifacts

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")
    sp = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tsp = {"large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}}
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    it_num = RouteItem(
        item_id="num-rep-1",
        package="numeric",
        prompt="4+4=?",
        gold_answer="8",
        scorer_type="numeric",
        template_id="t1",
        source_group_id="g1",
    )
    it_cmp = RouteItem(
        item_id="cmp-rep-1",
        package="comparison",
        prompt="Kıyasla",
        gold_answer="x",
        scorer_type="rubric",
        rubric=["k1"],
        template_id="t2",
        source_group_id="g2",
    )

    _populate_item_records(
        store,
        it_num,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [
                ("8", "stop", None, "vllm-a"),
                ("0", "stop", None, "vllm-b"),
                ("8", "stop", None, "vllm-a"),
            ],
            "medium": [
                ("8", "length", None, "vllm-m"),
                ("8", "stop", None, "vllm-m"),
                ("8", "stop", None, "vllm-m"),
            ],
            "large": [
                ("", "length", None, "vllm-l"),
                ("8", "stop", None, "vllm-l"),
                ("8", "stop", None, "vllm-l"),
            ],
        },
    )
    _populate_item_records(
        store,
        it_cmp,
        tiers,
        sp,
        tsp,
        default_body,
        {
            "small": [("cevap", "length", None, "vllm-a")] * 3,
            "medium": [("cevap", "stop", None, "vllm-m")] * 3,
            # large missing -> pending_collection
        },
    )

    labels, summary = build_oracle_labels(
        [it_num, it_cmp],
        store,
        tiers,
        sampling_params=sp,
        tier_sampling_params=tsp,
        key_version="v1",
        default_body=default_body,
        allow_partial=True,
    )
    labels_dir = tmp_path / "labels"
    write_oracle_artifacts(labels, summary, labels_dir)

    out_md_all = tmp_path / "report_all.md"
    out_json_all = tmp_path / "report_all.json"
    rc_all = report_cli_main(
        [
            "--labels-dir",
            str(labels_dir),
            "--sections",
            "a,b,c,d,e,f",
            "--out-md",
            str(out_md_all),
            "--out-json",
            str(out_json_all),
        ]
    )
    assert rc_all == 0
    assert b"\r\n" not in out_md_all.read_bytes()

    rep = json.loads(out_json_all.read_text(encoding="utf-8"))
    # (a) quality flags: small comparison has 3 length; large numeric has 1 length & empty & both
    qa = {(r["tier"], r["package"]): r for r in rep["quality_flags"]}
    assert qa[("small", "comparison")]["n"] == 3
    assert qa[("small", "comparison")]["length"] == 3
    assert qa[("large", "numeric")]["length_and_empty"] == 1

    # (b) variants: 1 labeled numeric (small -> small), 1 pending_collection
    assert rep["variants"]["primary_counts"]["small"] == 1
    assert rep["variants"]["sensitivity_counts"]["small"] == 1
    assert rep["variants"]["changed_items_count"] == 0

    # (c) small fingerprint x package
    sfp = {(r["upstream_fingerprint"], r["package"]): r for r in rep["small_fingerprint_scores"]}
    assert sfp[("vllm-a", "numeric")]["n"] == 2
    assert sfp[("vllm-a", "numeric")]["mean_score"] == 100.0
    assert sfp[("vllm-b", "numeric")]["mean_score"] == 0.0
    assert sfp[("vllm-a", "comparison")]["status"] == "deferred"

    # (d) coverage: large has 1 complete, 1 pending_collection
    cov = {r["tier"]: r for r in rep["tier_coverage"]}
    assert cov["small"]["complete_items"] == 2
    assert cov["small"]["pending_collection_items"] == 0
    assert cov["large"]["complete_items"] == 1
    assert cov["large"]["pending_collection_items"] == 1

    # (e) valid_repeats_distribution: tier x (3/2/1/0) without label outcomes
    vre = {r["tier"]: r for r in rep["valid_repeats_distribution"]}
    assert vre["small"]["n_valid_3"] == 1
    assert vre["small"]["n_valid_0"] == 1
    assert vre["medium"]["n_valid_2"] == 1
    assert vre["medium"]["n_valid_3"] == 1
    assert vre["large"]["n_valid_2"] == 1
    assert vre["large"]["pending_collection_items"] == 1

    # (f) truncated_non_empty_auto: excludes comparison (rubric); medium numeric has 1
    tnea = {(r["tier"], r["package"]): r for r in rep["truncated_non_empty_auto"]}
    assert all(r["package"] != "comparison" for r in rep["truncated_non_empty_auto"])
    assert tnea[("medium", "numeric")]["truncated_non_empty"] == 1
    assert tnea[("small", "numeric")]["truncated_non_empty"] == 0
    assert tnea[("large", "numeric")]["truncated_non_empty"] == 0

    # Filtered sections a,d,e,f must omit (b) and (c)
    out_md_adef = tmp_path / "report_adef.md"
    rc_adef = report_cli_main(
        [
            "--labels-dir",
            str(labels_dir),
            "--sections",
            "a,d,e,f",
            "--out-md",
            str(out_md_adef),
        ]
    )
    assert rc_adef == 0
    md_adef = out_md_adef.read_text(encoding="utf-8")
    assert "(a)" in md_adef
    assert "(d)" in md_adef
    assert "(e)" in md_adef
    assert "(f)" in md_adef
    assert "(b)" not in md_adef
    assert "(c)" not in md_adef
