"""Unit tests for Faz 1.3 oracle labeling pipeline and overwrite guard (TDD)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from sayzek.manifest import sha256_file
from sayzek.sim.b0_b1 import (
    RouteItem,
    load_sampling_config,
    load_tier_pricing,
    resolve_output_key,
)
from sayzek.sim.splits import build_split_manifest, split_route_items
from sayzek.store import (
    ImmutableParquetStore,
    ImmutableWriteError,
    OutputRecord,
    StoreIntegrityError,
    ensure_store_compatible_with_key_version,
)


def _write_split_manifest(tmp_path: Path, data_path: Path, items: list[RouteItem]) -> Path:
    splits = split_route_items(items, seed=42)
    manifest = build_split_manifest(splits, seed=42, dataset_sha256=sha256_file(data_path))
    manifest_path = tmp_path / "split_manifest.json"
    manifest_path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return manifest_path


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
) -> None:
    payload = {
        "schema_version": 1,
        "experiment_id": "oracle-label-test",
        "seed": 42,
        "key_version": "v1",
        "data_path": str(data_path),
        "models_config": str(models_path),
        "output_store_dir": str(store_dir),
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
    tool_calls_json: str | None = None,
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
        schema_version=2,
        tool_calls_json=tool_calls_json,
        finish_reason="stop",
    )


def test_verify_store_overwrite_protection_and_integrity(tmp_path: Path) -> None:
    """Existing keys cannot be overwritten, bytes stay identical, and tampering fails."""
    from sayzek.sim.oracle_pipeline import verify_store_overwrite_protection

    store_dir = tmp_path / "store-v1"
    store = ImmutableParquetStore(store_dir)
    item = RouteItem(
        item_id="i-guard",
        package="numeric",
        prompt="1+1?",
        gold_answer="2",
        scorer_type="numeric",
        template_id="t-guard",
        source_group_id="g-guard",
    )
    key = "a" * 64
    shard = store.put(_make_record(key, item, "small", "rev-s", 0, "2"))
    before_bytes = shard.read_bytes()
    before_sha = hashlib.sha256(before_bytes).hexdigest()

    assert verify_store_overwrite_protection(store, key) is True
    after_bytes = shard.read_bytes()
    assert after_bytes == before_bytes
    assert hashlib.sha256(after_bytes).hexdigest() == before_sha

    with pytest.raises(ImmutableWriteError):
        store.put(_make_record(key, item, "small", "rev-s", 0, "tampered"))

    with pytest.raises(KeyError):
        verify_store_overwrite_protection(store, "b" * 64)

    # Corrupting shard content must raise StoreIntegrityError on verification.
    wrong_key_rec = _make_record("c" * 64, item, "small", "rev-s", 0, "2")
    bad_store = ImmutableParquetStore(tmp_path / "bad-store")
    bad_path = bad_store._record_path(key)
    bad_path.parent.mkdir(parents=True, exist_ok=True)
    import pyarrow as pa
    import pyarrow.parquet as pq

    from sayzek.store.parquet_store import _PARQUET_SCHEMA

    row = wrong_key_rec.model_dump()
    row["created_at"] = wrong_key_rec.created_at.isoformat()
    row["record_sha256"] = "0" * 64
    pq.write_table(pa.Table.from_pylist([row], schema=_PARQUET_SCHEMA), bad_path)
    with pytest.raises(StoreIntegrityError):
        verify_store_overwrite_protection(bad_store, key)

    # Legacy runs/store rejects key_version="v1".
    legacy_store = ImmutableParquetStore(Path("runs/store"))
    with pytest.raises(ImmutableWriteError):
        ensure_store_compatible_with_key_version(legacy_store, "v1")


def test_build_oracle_labels_covers_two_of_three_non_monotonic_and_deferred(tmp_path: Path) -> None:
    """build_oracle_labels covers 2/3 rule, 3-tier non-monotonic patterns, deferred scorers."""
    from sayzek.sim.oracle_pipeline import build_oracle_labels

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}
    sampling = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256}
    tier_sampling = {
        "large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}
    }

    items = [
        RouteItem(
            item_id="num-pass-2of3",
            package="numeric",
            prompt="2+2?",
            gold_answer="4",
            scorer_type="numeric",
            template_id="t1",
            source_group_id="g1",
        ),
        RouteItem(
            item_id="lbl-nonmono-tft",
            package="classification",
            prompt="duygu?",
            gold_answer="olumlu",
            scorer_type="label",
            template_id="t2",
            source_group_id="g2",
        ),
        RouteItem(
            item_id="emf1-nonmono-ftf",
            package="extraction",
            prompt="il?",
            gold_answer="Ankara büyükşehir belediyesi merkezi",
            scorer_type="em_f1",
            template_id="t3",
            source_group_id="g3",
        ),
        RouteItem(
            item_id="num-nonmono-ttf",
            package="numeric",
            prompt="3+3?",
            gold_answer="6",
            scorer_type="numeric",
            template_id="t4",
            source_group_id="g4",
        ),
        RouteItem(
            item_id="num-nonmono-tff",
            package="numeric",
            prompt="4+4?",
            gold_answer="8",
            scorer_type="numeric",
            template_id="t5",
            source_group_id="g5",
        ),
        RouteItem(
            item_id="num-unsolvable",
            package="numeric",
            prompt="zor?",
            gold_answer="99",
            scorer_type="numeric",
            template_id="t6",
            source_group_id="g6",
        ),
        RouteItem(
            item_id="cmp-deferred",
            package="comparison",
            prompt="A vs B?",
            gold_answer="özet",
            scorer_type="rubric",
            rubric=["r1"],
            template_id="t7",
            source_group_id="g7",
        ),
        RouteItem(
            item_id="agn-deferred",
            package="agent",
            prompt="kargo bul",
            gold_answer=json.dumps(
                {
                    "expected_final_state": {"durum": "bulundu"},
                    "expected_tool_trace": [{"name": "bul", "arguments": {}}],
                }
            ),
            scorer_type="state_match",
            agent_spec={
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "bul",
                            "parameters": {"type": "object", "properties": {}},
                        },
                    }
                ]
            },
            template_id="t8",
            source_group_id="g8",
        ),
    ]

    # Map (item_id, tier) -> list of 3 response texts.
    responses: dict[tuple[str, str], list[str]] = {
        # small 1/3 (fail), medium 2/3 (pass), large 3/3 (pass) -> medium, non_monotonic=False
        ("num-pass-2of3", "small"): ["4", "0", "0"],
        ("num-pass-2of3", "medium"): ["4", "4", "0"],
        ("num-pass-2of3", "large"): ["4", "4", "4"],
        # (T, F, T) -> label="small", non_monotonic=True
        ("lbl-nonmono-tft", "small"): ["olumlu", "olumlu", "olumsuz"],
        ("lbl-nonmono-tft", "medium"): ["olumsuz", "olumsuz", "olumlu"],
        ("lbl-nonmono-tft", "large"): ["olumlu", "olumlu", "olumlu"],
        # em_f1 threshold is 80.0; (F, T, F) -> label="medium", non_monotonic=True
        ("emf1-nonmono-ftf", "small"): ["ilgisiz", "ilgisiz", "ilgisiz"],
        ("emf1-nonmono-ftf", "medium"): [
            "Ankara büyükşehir belediyesi merkezi",
            "Ankara büyükşehir belediyesi merkezi",
            "ilgisiz",
        ],
        ("emf1-nonmono-ftf", "large"): ["Ankara", "ilgisiz", "ilgisiz"],
        # (T, T, F) -> label="small", non_monotonic=True
        ("num-nonmono-ttf", "small"): ["6", "6", "6"],
        ("num-nonmono-ttf", "medium"): ["6", "6", "0"],
        ("num-nonmono-ttf", "large"): ["6", "0", "0"],
        # (T, F, F) -> label="small", non_monotonic=True
        ("num-nonmono-tff", "small"): ["8", "8", "0"],
        ("num-nonmono-tff", "medium"): ["0", "0", "0"],
        ("num-nonmono-tff", "large"): ["8", "0", "0"],
        # (F, F, F) -> label="unsolvable", non_monotonic=False
        ("num-unsolvable", "small"): ["0", "0", "0"],
        ("num-unsolvable", "medium"): ["0", "0", "0"],
        ("num-unsolvable", "large"): ["0", "0", "0"],
        # Deferred scorers still have 3x3 store entries present.
        ("cmp-deferred", "small"): ["x", "x", "x"],
        ("cmp-deferred", "medium"): ["x", "x", "x"],
        ("cmp-deferred", "large"): ["x", "x", "x"],
        ("agn-deferred", "small"): ["ok", "ok", "ok"],
        ("agn-deferred", "medium"): ["ok", "ok", "ok"],
        ("agn-deferred", "large"): ["ok", "ok", "ok"],
    }

    for item in items:
        for tier_name, tier in tiers.items():
            for rep, text in enumerate(responses[(item.item_id, tier_name)]):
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
                    request_logprobs=True,
                    top_logprobs=5,
                )
                tc_json = (
                    json.dumps(
                        [
                            {
                                "id": "c1",
                                "type": "function",
                                "function": {"name": "bul", "arguments": "{}"},
                            }
                        ]
                    )
                    if item.item_id == "agn-deferred" and tier_name == "large"
                    else None
                )
                store.put(
                    _make_record(
                        key, item, tier_name, tier.revision, rep, text, tool_calls_json=tc_json
                    )
                )

    labels, summary = build_oracle_labels(
        items,
        store,
        tiers,
        sampling_params=sampling,
        tier_sampling_params=tier_sampling,
        key_version="v1",
        default_body=default_body,
    )
    by_id = {row.item_id: row for row in labels}
    assert by_id["num-pass-2of3"].status == "labeled"
    assert by_id["num-pass-2of3"].oracle_label == "medium"
    assert by_id["num-pass-2of3"].non_monotonic is False

    assert by_id["lbl-nonmono-tft"].oracle_label == "small"
    assert by_id["lbl-nonmono-tft"].non_monotonic is True
    assert by_id["emf1-nonmono-ftf"].oracle_label == "medium"
    assert by_id["emf1-nonmono-ftf"].non_monotonic is True
    assert by_id["num-nonmono-ttf"].oracle_label == "small"
    assert by_id["num-nonmono-ttf"].non_monotonic is True
    assert by_id["num-nonmono-tff"].oracle_label == "small"
    assert by_id["num-nonmono-tff"].non_monotonic is True
    assert by_id["num-unsolvable"].oracle_label == "unsolvable"
    assert by_id["num-unsolvable"].non_monotonic is False

    assert by_id["cmp-deferred"].status == "deferred"
    assert by_id["cmp-deferred"].defer_reason == "rubric_scorer_pending"
    assert by_id["agn-deferred"].status == "labeled"
    assert by_id["agn-deferred"].oracle_label == "large"

    assert summary.total_items == 8
    assert summary.labeled_items == 7
    assert summary.deferred_items == 1
    assert summary.non_monotonic_count == 4
    assert summary.unsolvable_count == 1
    assert summary.label_counts == {"large": 1, "medium": 2, "small": 3, "unsolvable": 1}

    # Providing score_overrides scores deferred rubric items cleanly.
    overrides = (
        {("cmp-deferred", "small", r): 50.0 for r in range(3)}
        | {("cmp-deferred", "medium", r): 85.0 for r in range(3)}
        | {("cmp-deferred", "large", r): 95.0 for r in range(3)}
    )
    labels_ov, summary_ov = build_oracle_labels(
        items,
        store,
        tiers,
        sampling_params=sampling,
        tier_sampling_params=tier_sampling,
        key_version="v1",
        default_body=default_body,
        score_overrides=overrides,
    )
    ov_by_id = {row.item_id: row for row in labels_ov}
    assert ov_by_id["cmp-deferred"].status == "labeled"
    assert ov_by_id["cmp-deferred"].oracle_label == "medium"
    assert ov_by_id["agn-deferred"].status == "labeled"
    assert ov_by_id["agn-deferred"].oracle_label == "large"
    assert summary_ov.deferred_items == 0
    assert summary_ov.labeled_items == 8


def test_build_oracle_labels_raises_on_missing_store_record_and_cli_writes_artifacts(
    tmp_path: Path,
) -> None:
    """Missing store records raise KeyError even for deferred items; CLI writes LF artifacts."""
    from scripts.label_oracle import main as label_cli_main

    from sayzek.sim.oracle_pipeline import build_oracle_labels

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")
    item = RouteItem(
        item_id="num-1",
        package="numeric",
        prompt="5+5?",
        gold_answer="10",
        scorer_type="numeric",
        template_id="t1",
        source_group_id="g1",
    )
    data_path = tmp_path / "items.jsonl"
    data_path.write_text(item.model_dump_json() + "\n", encoding="utf-8")
    exp_yaml = tmp_path / "exp.yaml"
    _write_exp_yaml(
        exp_yaml,
        data_path=data_path,
        models_path=models_yaml,
        store_dir=tmp_path / "store-v1",
    )
    sp, tsp = load_sampling_config(yaml.safe_load(exp_yaml.read_text(encoding="utf-8")), exp_yaml)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    # Before populating store, build_oracle_labels must raise KeyError.
    with pytest.raises(KeyError):
        build_oracle_labels(
            [item],
            store,
            tiers,
            sampling_params=sp,
            tier_sampling_params=tsp,
            key_version="v1",
            default_body=default_body,
        )

    # Populate store for all 3 tiers x 3 repeats.
    for tier_name, tier in tiers.items():
        for rep in range(3):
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
            ans = "10" if tier_name != "small" else "0"
            store.put(_make_record(key, item, tier_name, tier.revision, rep, ans))

    split_mf = _write_split_manifest(tmp_path, data_path, [item])
    out_dir = tmp_path / "oracle_out"
    rc = label_cli_main(
        [
            "--config",
            str(exp_yaml),
            "--split-source",
            str(data_path),
            "--split-manifest",
            str(split_mf),
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc == 0

    labels_path = out_dir / "oracle_labels.jsonl"
    summary_json_path = out_dir / "oracle_summary.json"
    summary_md_path = out_dir / "oracle_summary.md"
    assert labels_path.exists()
    assert b"\r\n" not in labels_path.read_bytes()
    summary_data = json.loads(summary_json_path.read_text(encoding="utf-8"))
    assert summary_data["overwrite_protection_verified"] is True
    assert summary_data["label_counts"] == {"medium": 1}
    assert summary_data["scorer_version"] == "v1.4"
    assert summary_data["agent_scoring"] == "first_step"
    assert "Oracle Etiketleme Özeti" in summary_md_path.read_text(encoding="utf-8")


def test_build_oracle_labels_agent_scoring_modes_and_version(tmp_path: Path) -> None:
    """Kart G: default `first_step` vs `full_trace` and runtime `SCORER_VERSION` recording."""
    from scripts.label_oracle import main as label_cli_main

    from sayzek.scoring import SCORER_VERSION
    from sayzek.sim.oracle_pipeline import build_oracle_labels

    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store-v1")

    item = RouteItem(
        item_id="agn-two-step",
        package="agent",
        prompt="aboneyi doğrula ve tarife sorgula",
        gold_answer=json.dumps(
            {
                "expected_final_state": {"ok": True},
                "expected_tool_trace": [
                    {"name": "step_one", "arguments": {"id": "1"}},
                    {"name": "step_two", "arguments": {"id": "1"}},
                ],
            }
        ),
        scorer_type="state_match",
        agent_spec={
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "step_one",
                        "parameters": {
                            "type": "object",
                            "properties": {"id": {"type": "string"}},
                            "required": ["id"],
                        },
                    },
                },
                {
                    "type": "function",
                    "function": {
                        "name": "step_two",
                        "parameters": {
                            "type": "object",
                            "properties": {"id": {"type": "string"}},
                            "required": ["id"],
                        },
                    },
                },
            ]
        },
        template_id="t-agn",
        source_group_id="g-agn",
    )
    data_path = tmp_path / "items.jsonl"
    data_path.write_text(item.model_dump_json() + "\n", encoding="utf-8")
    exp_yaml = tmp_path / "exp.yaml"
    _write_exp_yaml(
        exp_yaml,
        data_path=data_path,
        models_path=models_yaml,
        store_dir=tmp_path / "store-v1",
    )
    sp, tsp = load_sampling_config(yaml.safe_load(exp_yaml.read_text(encoding="utf-8")), exp_yaml)
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    first_only_calls = json.dumps(
        [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "step_one", "arguments": '{"id": "1"}'},
            }
        ]
    )
    for tier_name, tier in tiers.items():
        for rep in range(3):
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
            tc = first_only_calls if tier_name != "small" else None
            store.put(
                _make_record(key, item, tier_name, tier.revision, rep, "", tool_calls_json=tc)
            )

    # Default Phase 1 mode is `first_step`: medium & large pass on 1-call prefix -> medium.
    labels_fs, summary_fs = build_oracle_labels(
        [item],
        store,
        tiers,
        sampling_params=sp,
        tier_sampling_params=tsp,
        key_version="v1",
        default_body=default_body,
    )
    assert labels_fs[0].oracle_label == "medium"
    assert labels_fs[0].scorer_version == SCORER_VERSION == "v1.4"
    assert labels_fs[0].agent_scoring == "first_step"
    assert summary_fs.scorer_version == "v1.4"
    assert summary_fs.agent_scoring == "first_step"

    # `full_trace` mode requires both steps -> unsolvable for 1-call prefix.
    labels_ft, summary_ft = build_oracle_labels(
        [item],
        store,
        tiers,
        sampling_params=sp,
        tier_sampling_params=tsp,
        key_version="v1",
        default_body=default_body,
        agent_scoring="full_trace",
    )
    assert labels_ft[0].oracle_label == "unsolvable"
    assert labels_ft[0].scorer_version == "v1.4"
    assert labels_ft[0].agent_scoring == "full_trace"
    assert summary_ft.agent_scoring == "full_trace"

    split_mf = _write_split_manifest(tmp_path, data_path, [item])
    out_ft = tmp_path / "out_ft"
    rc = label_cli_main(
        [
            "--config",
            str(exp_yaml),
            "--split-source",
            str(data_path),
            "--split-manifest",
            str(split_mf),
            "--out-dir",
            str(out_ft),
            "--agent-scoring",
            "full_trace",
        ]
    )
    assert rc == 0
    ft_summary = json.loads((out_ft / "oracle_summary.json").read_text(encoding="utf-8"))
    assert ft_summary["scorer_version"] == "v1.4"
    assert ft_summary["agent_scoring"] == "full_trace"
    assert ft_summary["label_counts"] == {"unsolvable": 1}
