"""Tests for the Faz 1.1/1.4/1.5/1.6 train/val analysis CLI (`scripts/faz1_val_analysis.py`)."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml

from sayzek.sim import RouteItem
from sayzek.sim.b0_b1 import load_sampling_config, load_tier_pricing, resolve_output_key
from sayzek.store import ImmutableParquetStore, OutputRecord

# Non-agent outcome kinds: 0 -> small right, 1 -> only medium+ right, 2 -> only large right.
_LABEL_BY_KIND = {0: "small", 1: "medium", 2: "large"}
_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "string"}},
                "required": ["id"],
            },
        },
    }
    for name in ("step_one", "step_two")
]
# vLLM server signatures; the number after `tp` is the GPU count of the replica.
_SIGNATURES = {
    "small": "vllm-0.28.0-tp2-5ac704fc",
    "medium": "vllm-0.31.0-tp4-ep-2dcbbedd",
    "large": "vllm-0.28.1rc1.dev580+g385dce36b-tp8-ep-1fdba6cd",
}
_FIRST_STEP_ONLY = json.dumps(
    [{"id": "c1", "type": "function", "function": {"name": "step_one", "arguments": '{"id": "1"}'}}]
)


@dataclass(frozen=True)
class Fixture:
    data: Path
    items_dir: Path
    manifest: Path
    labels: Path
    embeddings: Path
    embedding_manifest: Path
    config: Path
    models: Path
    store: Path
    train: list[RouteItem]
    val: list[RouteItem]

    def routing_args(self, out_dir: Path) -> list[str]:
        return [
            "routing",
            *self._common(out_dir),
            "--labels",
            str(self.labels),
            "--embeddings",
            str(self.embeddings),
            "--embedding-manifest",
            str(self.embedding_manifest),
        ]

    def size_args(self, out_dir: Path) -> list[str]:
        return ["test-size", *self._common(out_dir)]

    def _common(self, out_dir: Path) -> list[str]:
        return [
            "--data",
            str(self.data),
            "--release-items-dir",
            str(self.items_dir),
            "--split-manifest",
            str(self.manifest),
            "--config",
            str(self.config),
            "--models",
            str(self.models),
            "--store",
            str(self.store),
            "--out-dir",
            str(out_dir),
        ]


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


def _logprobs(mean_lp: float) -> str:
    return json.dumps(
        {
            "content": [
                {
                    "token": "x",
                    "logprob": mean_lp,
                    "top_logprobs": [{"token": "x", "logprob": mean_lp}],
                }
            ]
        }
    )


def _numeric_item(idx: int) -> RouteItem:
    return RouteItem(
        item_id=f"num-{idx:02d}",
        package="numeric",
        prompt=f"{idx} artı bir kaç eder?",
        gold_answer=str(idx + 1),
        scorer_type="numeric",
        template_id=f"tpl-num-{idx:02d}",
        # Val items (idx >= 15) share source groups in pairs so ICC_val has clustered data.
        source_group_id=f"grp-num-{idx:02d}" if idx < 15 else f"grp-numval-{idx // 2:02d}",
    )


def _agent_item(idx: int) -> RouteItem:
    return RouteItem(
        item_id=f"agn-{idx:02d}",
        package="agent",
        prompt=f"abone {idx} doğrula ve tarife sorgula",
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
        agent_spec={"tools": _TOOLS},
        template_id=f"tpl-agn-{idx:02d}",
        source_group_id=f"grp-agn-{idx:02d}",
    )


def _comparison_item(idx: int) -> RouteItem:
    return RouteItem(
        item_id=f"cmp-{idx:02d}",
        package="comparison",
        prompt=f"A ile B'yi karşılaştır {idx}",
        gold_answer="A daha iyi",
        scorer_type="rubric",
        rubric=["doğruluk"],
        template_id=f"tpl-cmp-{idx:02d}",
        source_group_id=f"grp-cmp-{idx:02d}",
    )


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), "utf-8")


def _membership(ids: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode("utf-8")).hexdigest()


def _build(tmp_path: Path) -> Fixture:
    models = tmp_path / "models.yaml"
    _write_models_yaml(models)
    tiers = load_tier_pricing(models)
    store_dir = tmp_path / "store-v1"
    store = ImmutableParquetStore(store_dir)

    train = [_numeric_item(i) for i in range(15)] + [_agent_item(0), _comparison_item(0)]
    val = [_numeric_item(i) for i in range(15, 24)] + [_agent_item(1), _comparison_item(1)]
    data = tmp_path / "train_val.jsonl"
    data.write_text("".join(it.model_dump_json() + "\n" for it in [*train, *val]), "utf-8")

    items_dir = tmp_path / "release" / "items"
    items_dir.mkdir(parents=True)
    _write_jsonl(items_dir / "train.jsonl", [{"item_id": it.item_id} for it in train])
    _write_jsonl(items_dir / "validation.jsonl", [{"item_id": it.item_id} for it in val])
    manifest = tmp_path / "split_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "seed": 42,
                "counts": {"train": len(train), "val": len(val), "test": 7},
                "membership_sha256": {
                    "train": _membership([it.item_id for it in train]),
                    "val": _membership([it.item_id for it in val]),
                    "test": "0" * 64,
                },
            }
        ),
        "utf-8",
    )

    config = tmp_path / "exp.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "experiment_id": "faz1-val-test",
                "seed": 42,
                "key_version": "v1",
                "data_path": str(data),
                "models_config": str(models),
                "output_store_dir": str(store_dir),
                "sampling_params": {"temperature": 0.7, "top_p": 0.95, "max_tokens": 256},
                "tier_sampling_params": {
                    "large": {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}}
                },
                "collect": {"repeats": 3, "request_logprobs": True, "top_logprobs": 5},
            },
            sort_keys=False,
        ),
        "utf-8",
    )
    sampling, tier_sampling = load_sampling_config(
        yaml.safe_load(config.read_text(encoding="utf-8")), config
    )
    default_body = {"chat_template_kwargs": {"enable_thinking": False}}

    labels: list[dict[str, Any]] = []
    for item in [*train, *val]:
        if item.scorer_type == "rubric":
            labels.append({"item_id": item.item_id, "status": "deferred", "oracle_label": None})
            continue
        if item.scorer_type == "state_match":
            # Official v1.4 labels score agents with `first_step`: medium is the cheapest pass.
            labels.append({"item_id": item.item_id, "status": "labeled", "oracle_label": "medium"})
        else:
            kind = int(item.item_id.split("-")[1]) % 3
            labels.append(
                {"item_id": item.item_id, "status": "labeled", "oracle_label": _LABEL_BY_KIND[kind]}
            )
        for tier_name, tier in tiers.items():
            if item.scorer_type == "state_match":
                text, calls = "", (_FIRST_STEP_ONLY if tier_name != "small" else None)
                right = tier_name != "small"
            else:
                kind = int(item.item_id.split("-")[1]) % 3
                right = {"small": kind == 0, "medium": kind <= 1, "large": True}[tier_name]
                text, calls = (item.gold_answer if right else "YANLIŞ"), None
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
                        response_text=text,
                        tokens_in=60,
                        tokens_out=20,
                        latency_ms=100.0,
                        schema_version=2,
                        upstream_fingerprint=_SIGNATURES[tier_name],
                        tool_calls_json=calls,
                        logprobs_json=_logprobs(-0.02 if right else -0.25),
                        finish_reason="stop",
                    )
                )
    labels_path = tmp_path / "oracle_labels.jsonl"
    _write_jsonl(labels_path, labels)

    embeddings = tmp_path / "embeddings.jsonl"
    rows = []
    for item in [*train, *val]:
        kind = int(item.item_id.split("-")[1]) % 3 if item.package == "numeric" else 1
        vector = [0.1, 0.1, 0.1]
        vector[kind] = 1.0 + 0.01 * int(item.item_id.split("-")[1])
        rows.append(
            {
                "item_id": item.item_id,
                "prompt_sha256": hashlib.sha256(item.prompt.encode("utf-8")).hexdigest(),
                "model": "qwen3-embedding-8b",
                "embedding": vector,
            }
        )
    _write_jsonl(embeddings, rows)
    embedding_manifest = tmp_path / "embedding_manifest.json"
    embedding_manifest.write_text(
        json.dumps(
            {"complete": True, "items_embedded": len(rows), "total_tokens": 1234, "credits_cr": 0.0}
        ),
        "utf-8",
    )
    return Fixture(
        data=data,
        items_dir=items_dir,
        manifest=manifest,
        labels=labels_path,
        embeddings=embeddings,
        embedding_manifest=embedding_manifest,
        config=config,
        models=models,
        store=store_dir,
        train=train,
        val=val,
    )


@pytest.fixture
def fx(tmp_path: Path) -> Fixture:
    return _build(tmp_path)


def store_answers(fx: Fixture, item: RouteItem, texts: Mapping[str, str]) -> None:
    """Add the three stored repeats of every tier for a question without answers."""
    from scripts.faz1_val_analysis import build_store_context

    ctx = build_store_context(fx.config, fx.models, fx.store)
    for tier_name, text in texts.items():
        tier = ctx.tiers[tier_name]
        for repeat in range(3):
            key = resolve_output_key(
                item=item,
                tier=tier,
                model_revision=tier.revision,
                repeat_idx=repeat,
                **{
                    **ctx.lookup_kwargs(),
                    "tier_sampling_params": ctx.tier_sampling_params.get(tier_name),
                },
            )
            ctx.store.put(
                OutputRecord(
                    content_hash=key,
                    item_id=item.item_id,
                    tier=tier_name,
                    model_name=tier.name,
                    model_revision=tier.revision,
                    sampling_params_json="{}",
                    repeat_idx=repeat,
                    response_text=text,
                    tokens_in=60,
                    tokens_out=20,
                    latency_ms=100.0,
                    schema_version=2,
                    upstream_fingerprint=_SIGNATURES[tier_name],
                    logprobs_json=_logprobs(-0.1),
                    finish_reason="stop",
                )
            )


# Judge scores: the train question needs medium, on the validation question small is enough.
JUDGED = {
    "cmp-00": ("medium", {"small": [40.0] * 3, "medium": [80.0] * 3, "large": [100.0] * 3}),
    "cmp-01": ("small", {"small": [80.0] * 3, "medium": [60.0] * 3, "large": [90.0] * 3}),
}


def judge_comparison(fx: Fixture) -> None:
    """Give both comparison questions stored answers and judge scores in the label file."""
    for item in (*fx.train, *fx.val):
        if item.item_id in JUDGED:
            store_answers(fx, item, dict.fromkeys(("small", "medium", "large"), "A daha ucuz"))
    rows = []
    for line in fx.labels.read_text("utf-8").splitlines():
        row = json.loads(line)
        if row["item_id"] in JUDGED:
            label, scores = JUDGED[row["item_id"]]
            row |= {
                "status": "labeled",
                "oracle_label": label,
                "scorer_type": "rubric",
                "repeat_scores_by_tier": scores,
            }
        rows.append(row)
    _write_jsonl(fx.labels, rows)


def test_two_stage_replay_uses_train_cv_and_deferred_val_mask(fx: Fixture, tmp_path: Path) -> None:
    from scripts.faz1_router_improvement import main

    out = tmp_path / "two-stage"
    assert main(fx.routing_args(out)[1:]) == 0
    selection = json.loads((out / "train_cv.json").read_text())
    assert selection["pooled_auroc"][selection["selected_features"]] == 1.0
    result = json.loads((out / "validation.json").read_text())
    assert result["n_items"] == 10
    assert result["auroc_small_sufficient"] == 1.0
    assert set(result["tier_counts"]) == {"small", "medium", "large"}
    with pytest.raises(FileExistsError):
        main(fx.routing_args(out)[1:])


def test_train_auroc_search_ignores_validation_payloads(
    fx: Fixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts import faz1_router_auroc as search

    full_grid = search.GRID
    short_grid = [full_grid[0], full_grid[20]]
    monkeypatch.setattr(search, "GRID", short_grid)
    # Five independent triples, each with all three tiers represented.
    data = search.read_jsonl(fx.data)
    for idx, item in enumerate(data[:15]):
        item["template_id"] = f"triple-{idx // 3}"
    _write_jsonl(fx.data, data)
    cache = json.loads(fx.embedding_manifest.read_text(encoding="utf-8"))
    cache["model"] = "qwen3-embedding-8b"
    fx.embedding_manifest.write_text(json.dumps(cache), encoding="utf-8")
    rows = []
    for row in search.read_jsonl(fx.labels):
        hits = 3 if row["oracle_label"] == "small" else 0
        row.update(
            scorer_version="v1.4",
            agent_scoring="first_step",
            repeat_scores_by_tier={"small": [100] * hits + [0] * (3 - hits)},
        )
        rows.append(row)
    _write_jsonl(fx.labels, rows)
    out = tmp_path / "cv"
    assert search.main(fx.routing_args(out)[1:]) == 0
    diagnostics = json.loads((out / "diagnostics.json").read_text())
    assert diagnostics["records"] == 16 * 9
    assert diagnostics["fit"] == {"0": 11, "3": 5}
    validation = tmp_path / "validation"
    monkeypatch.setattr(search, "GRID", full_grid)
    assert search.main(["--validate", *fx.routing_args(validation)[1:]]) == 0
    finalist = json.loads((validation / "finalist.json").read_text())
    assert finalist["id"] == 26
    assert len(finalist["decisions"]) == 10
    assert finalist["auroc"] == 1.0
    monkeypatch.setattr(search, "GRID", short_grid)
    for path in (fx.data, fx.labels, fx.embeddings):
        _write_jsonl(
            path,
            [
                row
                for row in search.read_jsonl(path)
                if row["item_id"] in {it.item_id for it in fx.train}
            ],
        )
    rerun = tmp_path / "rerun"
    assert search.main(fx.routing_args(rerun)[1:]) == 0
    assert (out / "cv.json").read_bytes() == (rerun / "cv.json").read_bytes()


def test_router_search_and_finalist_use_judged_comparison_questions(
    fx: Fixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts import faz1_router_auroc as search

    judge_comparison(fx)
    data = search.read_jsonl(fx.data)
    for idx, item in enumerate(data[:15]):
        item["template_id"] = f"triple-{idx // 3}"
    _write_jsonl(fx.data, data)
    cache = json.loads(fx.embedding_manifest.read_text(encoding="utf-8"))
    cache["model"] = "qwen3-embedding-8b"
    fx.embedding_manifest.write_text(json.dumps(cache), encoding="utf-8")
    rows = []
    for row in search.read_jsonl(fx.labels):
        hits = 3 if row["oracle_label"] == "small" else 0
        row |= {"scorer_version": "v1.4", "agent_scoring": "first_step"}
        row.setdefault("repeat_scores_by_tier", {"small": [100] * hits + [0] * (3 - hits)})
        rows.append(row)
    _write_jsonl(fx.labels, rows)

    full_grid = search.GRID
    monkeypatch.setattr(search, "GRID", [full_grid[0]])
    out = tmp_path / "cv"
    assert search.main(fx.routing_args(out)[1:]) == 0
    diagnostics = json.loads((out / "diagnostics.json").read_text())
    assert diagnostics["records"] == 17 * 9
    assert "comparison" in diagnostics["baseline"]["packages"]
    monkeypatch.setattr(search, "GRID", full_grid)
    validation = tmp_path / "validation"
    assert search.main(["--validate", *fx.routing_args(validation)[1:]]) == 0
    finalist = json.loads((validation / "finalist.json").read_text())
    assert set(finalist["decisions"]) == {it.item_id for it in fx.val}
    assert finalist["b1_macro"] == pytest.approx((200 * 100 + 100 * 100 + 200 * 90) / 500)


def test_single_look_replay_matches_default_router_and_checks_membership(
    fx: Fixture, tmp_path: Path
) -> None:
    from scripts.faz1_val_analysis import (
        _two_stage_decisions,
        build_parser,
        build_store_context,
        first_step_overrides,
        load_embedding_cache,
        load_oracle_labels,
    )

    args = build_parser().parse_args(fx.routing_args(tmp_path / "out"))
    embeddings, _ = load_embedding_cache(fx.embeddings, fx.embedding_manifest, [*fx.train, *fx.val])
    labels = load_oracle_labels(fx.labels)
    fit = [it for it in fx.train if it.item_id in labels]
    fit_labels = [labels[it.item_id].label for it in fit]
    ctx = build_store_context(fx.config, fx.models, fx.store)
    first_step = first_step_overrides([*fx.train, *fx.val], ctx)

    def decide(val: list[RouteItem]) -> tuple[dict[str, str], dict[str, float]]:
        return _two_stage_decisions(args, ctx, fit, fit_labels, val, embeddings, first_step)

    choices, scores = decide(fx.val)
    decisions = {key: [tier, scores[key]] for key, tier in choices.items()}
    args.two_stage_replay = tmp_path / "replay.json"
    args.two_stage_replay.write_text(json.dumps({"id": 26, "decisions": decisions}))
    assert decide(fx.val) == (choices, scores)
    with pytest.raises(ValueError, match="membership"):
        decide(fx.val[1:])


def test_read_jsonl_ends_a_record_only_at_a_newline(tmp_path: Path) -> None:
    """Judge and model texts may hold U+2028 or U+0085, which JSON writes as they are."""
    from scripts.faz1_val_analysis import read_jsonl

    rows = [{"text": "a\u2028b\u0085c"}, {"text": "d"}]
    path = tmp_path / "rows.jsonl"
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n\n" for row in rows)
    path.write_text(text, encoding="utf-8-sig")

    assert read_jsonl(path) == rows


def test_load_trainval_items_splits_by_pinned_membership(fx: Fixture) -> None:
    from scripts.faz1_val_analysis import load_trainval_items

    train, val = load_trainval_items(fx.data, fx.items_dir, fx.manifest)

    assert [it.item_id for it in train] == [it.item_id for it in fx.train]
    assert [it.item_id for it in val] == [it.item_id for it in fx.val]


def test_load_trainval_items_rejects_membership_drift(fx: Fixture) -> None:
    from scripts.faz1_val_analysis import load_trainval_items

    moved = [{"item_id": it.item_id} for it in fx.val[:-1]]
    _write_jsonl(fx.items_dir / "validation.jsonl", moved)

    with pytest.raises(ValueError, match="membership"):
        load_trainval_items(fx.data, fx.items_dir, fx.manifest)


def test_load_trainval_items_rejects_extra_rows_in_data(fx: Fixture) -> None:
    from scripts.faz1_val_analysis import load_trainval_items

    with fx.data.open("a", encoding="utf-8") as handle:
        handle.write(_numeric_item(99).model_dump_json() + "\n")

    with pytest.raises(ValueError, match="train/val"):
        load_trainval_items(fx.data, fx.items_dir, fx.manifest)


def test_load_oracle_labels_keeps_only_labeled_rows(fx: Fixture) -> None:
    from scripts.faz1_val_analysis import load_oracle_labels

    labels = load_oracle_labels(fx.labels)

    assert "cmp-00" not in labels
    assert labels["agn-00"].label == "medium"
    assert labels["num-02"].label == "large"


def test_load_embedding_cache_rejects_prompt_hash_mismatch(fx: Fixture) -> None:
    from scripts.faz1_val_analysis import load_embedding_cache

    rows = [json.loads(line) for line in fx.embeddings.read_text("utf-8").splitlines()]
    rows[0]["prompt_sha256"] = "0" * 64
    _write_jsonl(fx.embeddings, rows)

    with pytest.raises(ValueError, match="prompt hash"):
        load_embedding_cache(fx.embeddings, fx.embedding_manifest, [*fx.train, *fx.val])


def test_load_embedding_cache_rejects_incomplete_manifest(fx: Fixture) -> None:
    from scripts.faz1_val_analysis import load_embedding_cache

    fx.embedding_manifest.write_text(json.dumps({"complete": False, "items_embedded": 3}), "utf-8")

    with pytest.raises(ValueError, match="incomplete"):
        load_embedding_cache(fx.embeddings, fx.embedding_manifest, [*fx.train, *fx.val])


def test_routing_reproduces_official_first_step_labels(fx: Fixture, tmp_path: Path) -> None:
    """Regression (2026-12-17 gece): agent items must be rescored with `first_step` (v1.4).

    With the default `full_trace` scorer the agent items would come out `unsolvable`
    and disagree with the official `medium` labels.
    """
    from scripts.faz1_val_analysis import main

    out = tmp_path / "out"
    assert main(fx.routing_args(out)) == 0

    router = json.loads((out / "router" / "router_val_metrics.json").read_text("utf-8"))
    alignment = router["scorer_alignment"]
    assert alignment["agent_scoring"] == "first_step"
    assert alignment["oracle_label_mismatch_ids"] == []
    assert alignment["oracle_label_comparison_count"] == 26
    assert alignment["state_match_override_count"] == 2 * 3 * 3
    assert router["source"]["test_split_read"] is False
    names = {row["name"] for row in router["scenarios"][0]["results"]}
    assert {"B3c_rule_router", "B3c_embedding_lr", "B3b_knn_embedding"} <= names
    for scenario in router["scenarios"]:
        added = [r for r in scenario["results"] if r["name"] == "B3c_two_stage"]
        assert len(added) == 1
        assert sum(added[0]["tier_counts"].values()) == scenario["n_evaluated"]
        assert added[0]["auroc_small_sufficient"] is not None
    assert router["scenarios"][0]["comparison_deferred"] == 1

    calibration = json.loads((out / "calibration" / "calibration_report.json").read_text("utf-8"))
    assert calibration["source"]["val_deferred_comparison"] == 1
    assert 0.0 <= calibration["cascade_threshold_selection"]["selected_threshold"] <= 1.0

    cost = json.loads((out / "cost" / "cost_report.json").read_text("utf-8"))
    assert cost["gpu_seconds_isolated"] == "TODO(ölçülecek)"
    assert cost["embedding_api_tokens"] == 1234
    assert cost["mix_summaries"]["B3c_two_stage"]["mean_score"] == pytest.approx(
        next(
            row["macro_mean_score"]
            for row in router["scenarios"][0]["results"]
            if row["name"] == "B3c_two_stage"
        )
    )
    assert [point["ratio"] for point in cost["price_ratio_curves"]["B3c_two_stage"]] == [
        1.0,
        5.0,
        14.0,
        25.0,
    ]
    assert "B3c_two_stage" not in calibration["val_evaluation"]["mix_summaries"]
    for sub in ("router", "calibration", "cost"):
        assert (out / sub / "README.md").read_text("utf-8").startswith("# Faz 1.")


def test_routing_saves_the_tiers_tried_for_every_validation_question(
    fx: Fixture, tmp_path: Path
) -> None:
    """The RQ1 table needs the decisions; the last tier of a path gave the answer."""
    from scripts.faz1_val_analysis import main

    out = tmp_path / "out"
    assert main(fx.routing_args(out)) == 0

    paths = json.loads((out / "router" / "val_decisions.json").read_text("utf-8"))
    scored = {it.item_id for it in fx.val if it.scorer_type != "rubric"}
    assert {"B3b_knn_embedding", "B3c_rule_router", "B3c_embedding_lr", "B3c_two_stage"} <= set(
        paths
    )
    assert all(set(rows) == scored for rows in paths.values())

    router = json.loads((out / "router" / "router_val_metrics.json").read_text("utf-8"))
    for row in router["scenarios"][0]["results"]:
        if row["name"] in paths:
            answers = Counter(path[-1] for path in paths[row["name"]].values())
            assert dict(answers) == row["tier_counts"]

    # The cascade is the calibrated one of Faz 1.5, not the fixed 0.70 of the router report.
    calibration = json.loads((out / "calibration" / "calibration_report.json").read_text("utf-8"))
    cascade = next(
        row
        for row in calibration["val_evaluation"]["comparison"]["results"]
        if row["name"].startswith("B4_cascade@")
    )
    assert Counter(p[-1] for p in paths["B4_cascade"].values()) == cascade["tier_counts"]
    order = ["small", "medium", "large"]
    assert all(path == order[: len(path)] for path in paths["B4_cascade"].values())
    assert not any(name.startswith("B4_cascade@") for name in paths)


def test_the_comparison_package_counts_even_if_a_few_questions_have_no_score() -> None:
    from scripts.faz1_val_analysis import has_judged_comparison

    first, second, numeric = _comparison_item(0), _comparison_item(1), _numeric_item(0)
    scores = {(first.item_id, tier, 0): 100.0 for tier in ("small", "medium", "large")}

    assert has_judged_comparison([first, second, numeric], scores)
    assert not has_judged_comparison([second, numeric], scores)
    assert not has_judged_comparison([first, second, numeric], {})


def test_judged_comparison_questions_count_in_every_routing_step(
    fx: Fixture, tmp_path: Path
) -> None:
    from scripts.faz1_val_analysis import main

    judge_comparison(fx)
    out = tmp_path / "out"
    assert main(fx.routing_args(out)) == 0

    router = json.loads((out / "router" / "router_val_metrics.json").read_text("utf-8"))
    alignment = router["scorer_alignment"]
    assert alignment["oracle_label_mismatch_ids"] == []
    assert alignment["oracle_label_comparison_count"] == 28
    assert alignment["state_match_override_count"] == 2 * 3 * 3
    assert router["source"]["train_comparison_deferred"] == 0
    assert router["embedding_router_training_items"] == 17
    for scenario in router["scenarios"]:
        assert scenario["comparison_deferred"] == 0
        assert scenario["n_evaluated"] == len(fx.val)
        assert "comparison_included" in scenario["scenario"]
    b1 = next(r for r in router["scenarios"][0]["results"] if r["name"] == "B1_large")
    # Traffic weights 200 numeric, 100 agent, 200 comparison; large earns 100, 100 and 90.
    assert b1["macro_mean_score"] == pytest.approx((200 * 100 + 100 * 100 + 200 * 90) / 500)

    paths = json.loads((out / "router" / "val_decisions.json").read_text("utf-8"))
    everyone = {it.item_id for it in fx.val}
    assert all(set(rows) == everyone for rows in paths.values())
    calibration = json.loads((out / "calibration" / "calibration_report.json").read_text("utf-8"))
    assert calibration["source"]["val_deferred_comparison"] == 0


def test_routing_refuses_existing_output_dir(fx: Fixture, tmp_path: Path) -> None:
    from scripts.faz1_val_analysis import main

    out = tmp_path / "out"
    out.mkdir()

    with pytest.raises(SystemExit, match="exist"):
        main(fx.routing_args(out))


def test_test_size_scores_first_repeat_on_val_only(fx: Fixture, tmp_path: Path) -> None:
    from scripts.faz1_val_analysis import main

    out = tmp_path / "size"
    assert main(fx.size_args(out)) == 0

    report = json.loads((out / "sizing_report.json").read_text("utf-8"))
    assert report["source"]["safe_validation_items"] == len(fx.val)
    assert report["source"]["scored_items"] == len(fx.val) - 1
    assert report["source"]["deferred_comparison_items"] == 1
    assert report["source"]["repeat_indices_used"] == [0]
    assert report["source"]["state_match_agent_scoring"] == "first_step"
    assert report["decision"]["required_test_size"] >= 400
    assert "Provisional" in report["limitations"][0]


def test_test_size_counts_judged_comparison_questions(fx: Fixture, tmp_path: Path) -> None:
    from scripts.faz1_val_analysis import main

    judge_comparison(fx)
    out = tmp_path / "size"
    assert main([*fx.size_args(out), "--labels", str(fx.labels)]) == 0

    report = json.loads((out / "sizing_report.json").read_text("utf-8"))
    assert report["source"]["scored_items"] == len(fx.val)
    assert report["source"]["deferred_comparison_items"] == 0
    assert not any("Provisional" in note for note in report["limitations"])
