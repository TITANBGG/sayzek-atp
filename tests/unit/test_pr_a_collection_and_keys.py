"""Regression and integration tests for PR-A: versioned keys, Schema v2, provenance, & B4."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from sayzek.cascade import CascadeConfig, CascadeEngine
from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    UpstreamClient,
    create_app,
    load_runtime_config,
)
from sayzek.manifest import ModelEntry, RunManifest, create_manifest
from sayzek.scoring.oracle import DEFAULT_SCORER_THRESHOLDS, oracle_label
from sayzek.sim import (
    RouteItem,
    TierPricing,
    build_effective_request_body,
    collect_outputs,
    evaluate_cascade_b4,
    load_tier_pricing,
    logprob_confidence_from_record,
    resolve_output_key,
    run_offline_baselines,
    simulate_b0_b1,
)
from sayzek.sim.collect import run_collection_from_config
from sayzek.store import (
    DEFAULT_V1_STORE_DIR,
    ImmutableParquetStore,
    ImmutableWriteError,
    OutputRecord,
    compute_output_key,
    compute_output_key_v0,
    compute_output_key_v1,
    ensure_store_compatible_with_key_version,
)

REPO_ROOT = Path(__file__).resolve().parents[2]

LEGACY_V1_PARQUET_SCHEMA = pa.schema(
    [
        ("content_hash", pa.string()),
        ("item_id", pa.string()),
        ("tier", pa.string()),
        ("model_name", pa.string()),
        ("model_revision", pa.string()),
        ("sampling_params_json", pa.string()),
        ("repeat_idx", pa.int64()),
        ("response_text", pa.string()),
        ("tokens_in", pa.int64()),
        ("tokens_out", pa.int64()),
        ("latency_ms", pa.float64()),
        ("gpu_seconds_isolated", pa.float64()),
        ("gpu_seconds_amortized", pa.float64()),
        ("upstream_fingerprint", pa.string()),
        ("created_at", pa.string()),
        ("record_sha256", pa.string()),
    ]
)


def _legacy_v1_sha256(row: dict[str, Any]) -> str:
    payload = {
        k: row[k]
        for k in (
            "content_hash",
            "item_id",
            "tier",
            "model_name",
            "model_revision",
            "sampling_params_json",
            "repeat_idx",
            "response_text",
            "tokens_in",
            "tokens_out",
            "latency_ms",
            "gpu_seconds_isolated",
            "gpu_seconds_amortized",
            "upstream_fingerprint",
        )
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _write_legacy_v1_parquet(store_dir: Path, *, prompt: str = "2 + 2?") -> tuple[Path, str]:
    params = {"temperature": 0.7, "max_tokens": 64}
    rev = "gemma-4-31b@google/gemma-4-31b"
    key = compute_output_key_v0(
        prompt=prompt, model_revision=rev, sampling_params=params, repeat_idx=0
    )
    row: dict[str, Any] = {
        "content_hash": key,
        "item_id": "legacy-1",
        "tier": "small",
        "model_name": "gemma-4-31b",
        "model_revision": rev,
        "sampling_params_json": json.dumps({**params, "seed": 42000}, sort_keys=True),
        "repeat_idx": 0,
        "response_text": "4",
        "tokens_in": 12,
        "tokens_out": 2,
        "latency_ms": 50.0,
        "gpu_seconds_isolated": None,
        "gpu_seconds_amortized": None,
        "upstream_fingerprint": "fp-legacy",
        "created_at": datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC).isoformat(),
        "record_sha256": "",
    }
    row["record_sha256"] = _legacy_v1_sha256(row)
    target = store_dir / key[:2] / f"{key}.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist([row], schema=LEGACY_V1_PARQUET_SCHEMA), target)
    return target, key


async def _no_sleep(_seconds: float) -> None:
    return None


def test_legacy_v1_parquet_reads_cleanly_without_overwriting(tmp_path: Path) -> None:
    """Old 16-column Parquet rows read cleanly with schema_version=1 and None for v2 cols."""
    store_dir = tmp_path / "legacy-store"
    target, key = _write_legacy_v1_parquet(store_dir)
    raw_before = target.read_bytes()

    store = ImmutableParquetStore(store_dir)
    rec = store.get(key)
    assert rec is not None
    assert rec.schema_version == 1
    assert rec.logprobs_json is None
    assert rec.tool_calls_json is None
    assert rec.cached_tokens_in is None
    assert rec.finish_reason is None
    assert len(store.iter_all()) == 1
    assert target.read_bytes() == raw_before


def test_frozen_v0_key_matches_known_vector_and_local_runs_store() -> None:
    """compute_output_key_v0 stays bit-identical to legacy runs/store keys and alias."""
    assert compute_output_key is compute_output_key_v0
    # Deterministic frozen test vector (matches legacy JSON hash formula).
    expected = hashlib.sha256(
        json.dumps(
            {
                "prompt": "2 + 2 kaç eder?",
                "model_revision": "m@v",
                "sampling_params": {"max_tokens": 64, "temperature": 0.7},
                "repeat_idx": 1,
            },
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    assert (
        compute_output_key_v0(
            prompt="2 + 2 kaç eder?",
            model_revision="m@v",
            sampling_params={"temperature": 0.7, "max_tokens": 64},
            repeat_idx=1,
        )
        == expected
    )

    local_store_dir = REPO_ROOT / "runs" / "store"
    if local_store_dir.exists():
        sample = next(iter(ImmutableParquetStore(local_store_dir).iter_all()), None)
        if sample is not None:
            assert sample.schema_version == 1
            assert sample.logprobs_json is None
            assert sample.tool_calls_json is None
            assert sample.finish_reason is None


def test_v1_key_reflects_effective_body_and_models_yaml_large_thinking() -> None:
    """compute_output_key_v1 changes on thinking/tools/logprobs and models.yaml sets large."""
    tiers = load_tier_pricing(REPO_ROOT / "configs" / "models.yaml")
    assert tiers["small"].extra_body == {"chat_template_kwargs": {"enable_thinking": False}}
    assert tiers["medium"].extra_body == {"chat_template_kwargs": {"enable_thinking": False}}
    assert tiers["large"].extra_body == {"chat_template_kwargs": {"enable_thinking": True}}

    item = RouteItem(
        item_id="tool-1",
        package="agent",
        prompt="Dosyayı oku",
        gold_answer="ok",
        scorer_type="numeric",
        template_id="tpl",
        source_group_id="grp",
        agent_spec={"tools": [{"name": "read_file", "parameters": {"type": "object"}}]},
    )
    body_think_off = build_effective_request_body(
        item=item,
        tier=tiers["large"],
        sampling_params={"temperature": 0.7},
        tier_sampling_params={"chat_template_kwargs": {"enable_thinking": False}},
        seed=42000,
    )
    body_think_on = build_effective_request_body(
        item=item,
        tier=tiers["large"],
        sampling_params={"temperature": 0.7},
        seed=42000,
    )
    assert body_think_off["chat_template_kwargs"] == {"enable_thinking": False}
    assert body_think_on["chat_template_kwargs"] == {"enable_thinking": True}
    assert body_think_on["logprobs"] is True
    assert body_think_on["tools"][0]["type"] == "function"
    assert compute_output_key_v1(
        request_body=body_think_off, model_revision=tiers["large"].revision, repeat_idx=0
    ) != compute_output_key_v1(
        request_body=body_think_on, model_revision=tiers["large"].revision, repeat_idx=0
    )

    body_no_lp = build_effective_request_body(
        item=item,
        tier=tiers["small"],
        sampling_params={"temperature": 0.7},
        seed=42000,
        request_logprobs=False,
    )
    body_with_lp = build_effective_request_body(
        item=item,
        tier=tiers["small"],
        sampling_params={"temperature": 0.7},
        seed=42000,
        request_logprobs=True,
    )
    assert compute_output_key_v1(
        request_body=body_no_lp, model_revision=tiers["small"].revision, repeat_idx=0
    ) != compute_output_key_v1(
        request_body=body_with_lp, model_revision=tiers["small"].revision, repeat_idx=0
    )


def test_strict_no_cross_version_key_fallback_and_manifest_default(tmp_path: Path) -> None:
    """v0 and v1 reads NEVER fall back to each other; missing RunManifest key_version == 'v0'."""
    cfg = tmp_path / "exp.yaml"
    data = tmp_path / "data.jsonl"
    cfg.write_text("seed: 42\n", encoding="utf-8")
    data.write_text('{"id": "1"}\n', encoding="utf-8")
    manifest = create_manifest(
        config_path=cfg,
        data_version="v0",
        data_path=data,
        models=[
            ModelEntry(
                tier="small",
                name="m-s",
                revision="m-s@v",
                quantization="FP8",
                server="evren",
            )
        ],
        prompt_version="p1",
        scorer_version="s1",
        seed=42,
        git_commit="abc",
        git_dirty=False,
    )
    assert manifest.key_version == "v0"
    legacy_payload = manifest.model_dump()
    legacy_payload.pop("key_version")
    assert RunManifest.model_validate(legacy_payload).key_version == "v0"

    store_v0 = ImmutableParquetStore(tmp_path / "v0-store")
    item = RouteItem(
        item_id="i1",
        package="numeric",
        prompt="2 + 2?",
        gold_answer="4",
        scorer_type="numeric",
        template_id="t",
        source_group_id="g",
    )
    tiers = {"small": TierPricing(tier="small", name="m-s", revision="m-s@v")}
    sampling = {"temperature": 0.0, "max_tokens": 16}

    v0_key = resolve_output_key(
        key_version="v0",
        item=item,
        tier=tiers["small"],
        model_revision="m-s@v",
        sampling_params=sampling,
        repeat_idx=0,
    )
    store_v0.put(
        OutputRecord(
            content_hash=v0_key,
            item_id="i1",
            tier="small",
            model_name="m-s",
            model_revision="m-s@v",
            sampling_params_json=json.dumps(sampling),
            repeat_idx=0,
            response_text="4",
            tokens_in=5,
            tokens_out=1,
            latency_ms=10.0,
            schema_version=1,
        )
    )
    # Reading a v0-keyed store with key_version='v1' MUST fail, never fall back.
    with pytest.raises(KeyError):
        run_offline_baselines(
            items=[item],
            store=store_v0,
            tiers={"small": tiers["small"], "large": tiers["small"]},
            sampling_params=sampling,
            repeat_indices=(0,),
            tier_order=("small",),
            key_version="v1",
        )

    store_v1 = ImmutableParquetStore(tmp_path / "v1-store")
    v1_key = resolve_output_key(
        key_version="v1",
        item=item,
        tier=tiers["small"],
        model_revision="m-s@v",
        sampling_params=sampling,
        repeat_idx=0,
    )
    store_v1.put(
        OutputRecord(
            content_hash=v1_key,
            item_id="i1",
            tier="small",
            model_name="m-s",
            model_revision="m-s@v",
            sampling_params_json=json.dumps(sampling),
            repeat_idx=0,
            response_text="4",
            tokens_in=5,
            tokens_out=1,
            latency_ms=10.0,
            schema_version=2,
        )
    )
    # Reading a v1-keyed store with key_version='v0' MUST fail, never fall back.
    with pytest.raises(KeyError):
        simulate_b0_b1(
            [item],
            store_v1,
            {"small": tiers["small"], "large": tiers["small"]},
            sampling_params=sampling,
            key_version="v0",
        )


async def test_v1_collection_refuses_legacy_store_isolation(tmp_path: Path) -> None:
    """Writing v1 records into `runs/store` or legacy-schema stores raises ImmutableWriteError."""
    legacy_dir = tmp_path / "old-store"
    _write_legacy_v1_parquet(legacy_dir)
    with pytest.raises(ImmutableWriteError, match="schema_version=1"):
        ensure_store_compatible_with_key_version(ImmutableParquetStore(legacy_dir), "v1")

    with pytest.raises(ImmutableWriteError, match="runs/store"):
        ensure_store_compatible_with_key_version(ImmutableParquetStore(Path("runs/store")), "v1")

    def handler(_req: httpx.Request) -> httpx.Response:
        raise AssertionError("HTTP must not run when legacy store guard trips")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://gw/v1"
    ) as client:
        with pytest.raises(ImmutableWriteError):
            await collect_outputs(
                [
                    RouteItem(
                        item_id="x",
                        package="numeric",
                        prompt="1+1?",
                        gold_answer="2",
                        scorer_type="numeric",
                        template_id="t",
                        source_group_id="g",
                    )
                ],
                {"small": TierPricing(tier="small", name="m-s", revision="m-s@v")},
                ImmutableParquetStore(legacy_dir),
                client=client,
                sampling_params={"temperature": 0.0, "max_tokens": 4},
                repeats=1,
                key_version="v1",
                sleep=_no_sleep,
            )


def test_default_v1_store_and_end_to_end_b4_logprob_cascade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mock collect saves logprobs/tools/finish_reason into default store and drives offline B4."""
    assert str(DEFAULT_V1_STORE_DIR) == str(Path("runs/store-v1"))
    monkeypatch.chdir(tmp_path)

    items = [
        RouteItem(
            item_id="easy",
            package="numeric",
            prompt="1 + 1?",
            gold_answer="2",
            scorer_type="numeric",
            template_id="t1",
            source_group_id="g1",
            agent_spec={"tools": [{"name": "calc", "parameters": {"type": "object"}}]},
        ),
        RouteItem(
            item_id="hard",
            package="numeric",
            prompt="99 * 99?",
            gold_answer="9801",
            scorer_type="numeric",
            template_id="t2",
            source_group_id="g2",
        ),
    ]
    data = tmp_path / "data.jsonl"
    data.write_text("".join(it.model_dump_json() + "\n" for it in items), encoding="utf-8")

    models = tmp_path / "models.yaml"
    models.write_text(
        yaml.safe_dump(
            {
                "defaults": {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
                "tiers": {
                    "small": {
                        "name": "m-small",
                        "source_model": "vendor/m-small",
                        "price_per_1m_in_usd": 0.5,
                        "price_per_1m_out_usd": 1.0,
                    },
                    "large": {
                        "name": "m-large",
                        "source_model": "vendor/m-large",
                        "price_per_1m_in_usd": 5.0,
                        "price_per_1m_out_usd": 15.0,
                        "extra_body": {"chat_template_kwargs": {"enable_thinking": True}},
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    cfg = tmp_path / "exp.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {
                "experiment_id": "pr-a-e2e",
                "seed": 42,
                "data_version": "v1",
                "data_path": str(data),
                "models_config": str(models),
                "runs_dir": str(tmp_path / "runs"),
                "sampling_params": {"temperature": 0.0, "max_tokens": 32},
                "collect": {"repeats": 1, "concurrency": 1, "max_retries": 0},
            }
        ),
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "SAYZEK_UPSTREAM_BASE_URL=https://remote/v1\nSAYZEK_UPSTREAM_API_KEY=sk-test\n",
        encoding="utf-8",
    )

    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if body.get("max_tokens") == 1:
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                    "usage": {
                        "prompt_tokens": 1,
                        "completion_tokens": 1,
                        "evren": {"routed_model": f"vendor/{body['model']}"},
                    },
                },
            )
        prompt = body["messages"][0]["content"]
        is_small = body["model"] == "m-small"
        is_easy = prompt == "1 + 1?"
        # Easy item on small -> high logprob confidence; hard item on small -> low logprob conf.
        lp = -0.02 if (not is_small or is_easy) else -2.5
        ans = "2" if is_easy else ("0" if is_small else "9801")
        msg_obj: dict[str, Any] = {"role": "assistant", "content": ans}
        if "tools" in body:
            msg_obj["tool_calls"] = [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "calc", "arguments": "{}"},
                }
            ]
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [
                    {
                        "message": msg_obj,
                        "finish_reason": "tool_calls" if "tools" in body else "stop",
                        "logprobs": {"content": [{"token": ans, "logprob": lp}]},
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 4,
                    "prompt_tokens_details": {"cached_tokens": 3},
                    "evren": {
                        "routed_model": f"vendor/{body['model']}",
                        "credits_charged_cr": "0.001",
                    },
                },
            },
        )

    run_dir = run_collection_from_config(
        cfg, env_file=env, transport=httpx.MockTransport(handler), sleep=_no_sleep
    )
    assert (tmp_path / DEFAULT_V1_STORE_DIR).exists()

    manifest = RunManifest.model_validate_json((run_dir / "manifest.json").read_text("utf-8"))
    assert manifest.key_version == "v1"
    assert manifest.store_path == "runs/store-v1"
    assert manifest.models_yaml_sha256 is not None and len(manifest.models_yaml_sha256) == 64
    by_tier_manifest = {m.tier: m for m in manifest.models}
    assert by_tier_manifest["small"].price_per_1m_in_usd == 0.5
    assert by_tier_manifest["large"].price_per_1m_out_usd == 15.0
    assert by_tier_manifest["large"].currency == "CR"

    work_bodies = [b for b in seen if b.get("max_tokens") == 32]
    assert all(b.get("logprobs") is True and b.get("top_logprobs") == 5 for b in work_bodies)
    assert any("tools" in b for b in work_bodies)
    assert all(
        b["chat_template_kwargs"] == {"enable_thinking": True}
        for b in work_bodies
        if b["model"] == "m-large"
    )
    assert all(
        b["chat_template_kwargs"] == {"enable_thinking": False}
        for b in work_bodies
        if b["model"] == "m-small"
    )

    store = ImmutableParquetStore(tmp_path / DEFAULT_V1_STORE_DIR)
    records = store.iter_all()
    assert len(records) == 4
    assert all(r.schema_version == 2 for r in records)
    assert all(r.cached_tokens_in == 3 for r in records)
    assert all(r.logprobs_json is not None for r in records)
    assert any(r.tool_calls_json is not None and r.finish_reason == "tool_calls" for r in records)

    tiers = {
        m.tier: TierPricing(
            tier=m.tier,
            name=m.name,
            revision=m.revision,
            price_per_1m_in_usd=m.price_per_1m_in_usd,
            price_per_1m_out_usd=m.price_per_1m_out_usd,
            extra_body=load_tier_pricing(models)[m.tier].extra_body,
        )
        for m in manifest.models
    }
    b4 = evaluate_cascade_b4(
        items=items,
        store=store,
        tiers=tiers,
        confidence_fn=logprob_confidence_from_record,
        sampling_params={"temperature": 0.0, "max_tokens": 32},
        threshold=0.70,
        tier_order=("small", "large"),
        key_version=manifest.key_version,
        default_body=manifest.server_settings.get("default_body"),
        base_seed=manifest.seed,
    )
    assert b4.mean_score == pytest.approx(100.0)
    assert b4.tier_counts == {"large": 1, "small": 1}
    assert b4.escalation_rate == pytest.approx(0.5)


async def test_gateway_per_tier_extra_body_and_cascade_hop_precedence(tmp_path: Path) -> None:
    """Gateway loads per-tier extra_body cleanly and preserves explicit client overrides."""
    models_yaml = tmp_path / "models.yaml"
    models_yaml.write_text(
        yaml.safe_dump(
            {
                "defaults": {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
                "tiers": {
                    "small": {"name": "m-small", "revision": "r-s"},
                    "large": {
                        "name": "m-large",
                        "revision": "r-l",
                        "extra_body": {"chat_template_kwargs": {"enable_thinking": True}},
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    gw_yaml = tmp_path / "gateway.yaml"
    gw_yaml.write_text(
        yaml.safe_dump(
            {
                "host": "127.0.0.1",
                "port": 8022,
                "upstream_timeout_s": 19.5,
                "telemetry_path": str(tmp_path / "gw.jsonl"),
                "cascade": {"enabled": True, "allow_missing_logprobs": True},
            }
        ),
        encoding="utf-8",
    )
    runtime = load_runtime_config(gateway_yaml=gw_yaml, models_yaml=models_yaml)
    assert runtime.port == 8022
    assert runtime.upstream_timeout_s == 19.5
    assert runtime.cascade.enabled is True

    # Passthrough merges default_body < model_info.extra_body unless client sets key.
    seen_pass: list[dict[str, Any]] = []

    def pass_handler(req: httpx.Request) -> httpx.Response:
        seen_pass.append(json.loads(req.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1},
            },
        )

    pass_cfg = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "pass.jsonl",
        api_keys=[ApiKeyPolicy(key="k", tenant="t", rpm_limit=60, daily_budget_usd=5.0)],
        models=runtime.models,
        default_body=runtime.default_body,
    )
    upstream = UpstreamClient(
        base_url="http://mock/v1", transport=httpx.MockTransport(pass_handler)
    )
    app = create_app(config=pass_cfg, upstream_client=upstream)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://gw") as client:
            await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer k"},
                json={"model": "m-large", "messages": [{"role": "user", "content": "hi"}]},
            )
            await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer k"},
                json={
                    "model": "m-large",
                    "messages": [{"role": "user", "content": "hi"}],
                    "chat_template_kwargs": {"enable_thinking": False},
                },
            )
    finally:
        await upstream.aclose()

    assert seen_pass[0]["chat_template_kwargs"] == {"enable_thinking": True}
    assert seen_pass[1]["chat_template_kwargs"] == {"enable_thinking": False}

    # Direct CascadeEngine applies per-tier defaults per hop while respecting client override.
    tier_models = {m.tier: m for m in runtime.models}
    engine = CascadeEngine(
        tier_models=tier_models,
        config=CascadeConfig(enabled=True, confidence_threshold=0.8),
        default_body=runtime.default_body,
    )
    hop_bodies: list[dict[str, Any]] = []

    async def fake_hop(body: dict[str, Any]) -> dict[str, Any]:
        hop_bodies.append(body)
        lp = -3.0 if body["model"] == "m-small" else -0.01
        return {
            "choices": [
                {
                    "message": {"role": "assistant", "content": "ok"},
                    "logprobs": {"content": [{"token": "ok", "logprob": lp}]},
                }
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1},
        }

    await engine.execute(
        payload={"model": "m-small", "messages": [{"role": "user", "content": "hi"}]},
        start_tier="small",
        call_fn=fake_hop,
    )
    assert hop_bodies[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert hop_bodies[1]["chat_template_kwargs"] == {"enable_thinking": True}


def test_oracle_thresholds_do_not_fabricate_state_match() -> None:
    """AUD-RES-02 fixes 3-tier monotonicity without fabricating an unapproved state_match cutoff."""
    assert "state_match" not in DEFAULT_SCORER_THRESHOLDS
    res = oracle_label(
        {"small": False, "medium": True, "large": False},
        ("small", "medium", "large"),
    )
    assert res.label == "medium"
    assert res.non_monotonic is True
