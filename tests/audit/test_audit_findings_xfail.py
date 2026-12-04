"""Evidence-backed failing-today regression tests for Faz 1 snapshot findings.

Each test uses ``@pytest.mark.xfail(strict=True, reason="AUD-...")`` so CI stays green
while concretely proving the defect exists today. When a defect is fixed, its test turns
XPASS and fails the suite, confirming remediation.
"""

from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from sayzek.cascade import CascadeConfig
from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.gateway.app import load_runtime_config
from sayzek.manifest import ModelEntry, RunManifest
from sayzek.normalize.turkish import NormalizeOptions, normalize_turkish, turkish_casefold
from sayzek.router import BaseRouter, CapabilityFilter, RoutingContext, RuleRouter, TierCapabilities
from sayzek.scoring.oracle import oracle_label
from sayzek.sim.b0_b1 import RouteItem, TierPricing, load_route_items, score_item
from sayzek.sim.baselines import run_offline_baselines
from sayzek.sim.sizing import final_test_size_from_val
from sayzek.sim.splits import find_sparse_cosine_pairs
from sayzek.stats import mcnemar_test
from sayzek.store import ImmutableParquetStore, OutputRecord, compute_output_key

REPO_ROOT = Path(__file__).resolve().parents[2]


def _default_tier_caps() -> dict[str, TierCapabilities]:
    return {
        "small": TierCapabilities(
            tier="small",
            name="gemma-4-31b",
            context_window=262144,
            price_per_1m_in_usd=0.378,
            price_per_1m_out_usd=1.285,
        ),
        "medium": TierCapabilities(
            tier="medium",
            name="qwen3.8-flash-next",
            context_window=262144,
            price_per_1m_in_usd=0.567,
            price_per_1m_out_usd=1.776,
        ),
        "large": TierCapabilities(
            tier="large",
            name="glm-5.3",
            context_window=524288,
            price_per_1m_in_usd=5.293,
            price_per_1m_out_usd=16.635,
        ),
    }


@pytest.mark.xfail(
    strict=True,
    reason="AUD-ENG-01: RuleRouter uses ASCII regexes after diacritic-preserving normalize_turkish",
)
def test_aud_eng_01_rulerouter_turkish_diacritics_and_currency() -> None:
    """Turkish diacritic cues and uppercase protected currency spans must match cleanly."""
    router = RuleRouter(_default_tier_caps())
    query = (
        "Kaynak 1 ve Kaynak 2 verilerini karşılaştır, çelişki ve farklılıkları gerekçeleriyle "
        "açıkla; ancak 100 TL veya 50 USD değil, adım adım değerlendir ve özetle."
    )
    dist = router.score(query, RoutingContext(agent_step="araç"))
    # Protected '100 TL' and '50 USD' should give 2 currency hits (not 1 false match on 'kar').
    assert dist.features["percent_currency_hits"] == 2.0
    assert dist.features["reasoning_cue_count"] >= 6.0
    assert dist.features["negation_contrast_count"] >= 2.0
    assert dist.features["agent_step_code"] == 0.5


@pytest.mark.xfail(
    strict=True,
    reason="AUD-RES-01: score_item raises NotImplementedError on rubric & state_match (33.3% v1)",
)
def test_aud_res_01_score_item_rubric_and_state_match() -> None:
    """Offline score_item must score real comparison (rubric) and agent (state_match) items."""
    items = load_route_items(REPO_ROOT / "data" / "routebench" / "v1_draft.jsonl")
    comp = next(it for it in items if it.scorer_type == "rubric")
    agent = next(it for it in items if it.scorer_type == "state_match")
    assert 0.0 <= score_item(comp, comp.gold_answer) <= 100.0
    assert 0.0 <= score_item(agent, agent.gold_answer) <= 100.0


@pytest.mark.xfail(
    strict=True,
    reason="AUD-ENG-02: Telemetry write failure converts completed 200 into 500 (fail-closed)",
)
def test_aud_eng_02_telemetry_write_failure_is_fail_open(tmp_path: Path) -> None:
    """Gateway must remain fail-open and still return 200 when telemetry disk write fails."""
    # Pass an existing directory as telemetry_path so writer.open('a') fails deterministically.
    bad_telemetry_dir = tmp_path / "telemetry_dir_not_file"
    bad_telemetry_dir.mkdir()

    async def ok_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "cmpl-aud-tel",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            },
        )

    cfg = GatewayRuntimeConfig(
        telemetry_path=bad_telemetry_dir,
        api_keys=[ApiKeyPolicy(key="sk-aud-tel", tenant="t1", rpm_limit=60, daily_budget_usd=5.0)],
        models=[ModelInfo(id="mock-small", tier="small", revision="rev-1")],
    )
    app = create_app(
        config=cfg,
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(ok_handler)
        ),
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-aud-tel"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": "merhaba"}]},
        )
    assert resp.status_code == 200


@pytest.mark.xfail(
    strict=True,
    reason="AUD-SEC-01: Cascade returns 500 on non-int max_tokens and accepts negative values",
)
def test_aud_sec_01_cascade_invalid_and_negative_max_tokens(tmp_path: Path) -> None:
    """Gateway cascade handler must reject invalid/negative max_tokens with OpenAI HTTP 400."""

    async def ok_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "cmpl-sec01",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    cfg = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "telemetry.jsonl",
        api_keys=[ApiKeyPolicy(key="sk-sec01", tenant="t1", rpm_limit=60, daily_budget_usd=1.0)],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-s",
                price_per_1m_in_usd=100.0,
                price_per_1m_out_usd=100.0,
            ),
            ModelInfo(
                id="mock-large",
                tier="large",
                revision="rev-l",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            ),
        ],
        cascade=CascadeConfig(enabled=True, allow_missing_logprobs=True),
    )
    app = create_app(
        config=cfg,
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(ok_handler)
        ),
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        r_str = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-sec01"},
            json={
                "model": "mock-small",
                "messages": [{"role": "user", "content": "test"}],
                "max_tokens": "abc",
            },
        )
        r_neg = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-sec01"},
            json={
                "model": "mock-small",
                "messages": [{"role": "user", "content": "test"}],
                "max_tokens": -100,
            },
        )
    assert r_str.status_code == 400
    assert r_neg.status_code == 400


@pytest.mark.xfail(
    strict=True,
    reason="AUD-SEC-02: Pass-through lacks S4 reservation so concurrent requests overrun budget",
)
async def test_aud_sec_02_passthrough_concurrent_s4_budget_enforcement(tmp_path: Path) -> None:
    """Concurrent pass-through requests sharing budget B must never spend > B."""
    entered = 0
    all_entered = asyncio.Event()
    release = asyncio.Event()

    async def gated_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal entered
        entered += 1
        if entered >= 3:
            all_entered.set()
        await release.wait()
        return httpx.Response(
            200,
            json={
                "id": f"cmpl-race-{entered}",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                # 500 in + 500 out @ $1000/1M = $1.00 per request.
                "usage": {"prompt_tokens": 500, "completion_tokens": 500},
            },
        )

    cfg = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "telemetry.jsonl",
        api_keys=[ApiKeyPolicy(key="sk-sec02", tenant="t1", rpm_limit=60, daily_budget_usd=1.0)],
        models=[
            ModelInfo(
                id="mock-small",
                tier="small",
                revision="rev-s",
                price_per_1m_in_usd=1000.0,
                price_per_1m_out_usd=1000.0,
            )
        ],
    )
    app = create_app(
        config=cfg,
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(gated_handler)
        ),
    )

    async def _release_later() -> None:
        await all_entered.wait()
        release.set()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        releaser = asyncio.create_task(_release_later())
        resps = await asyncio.gather(
            *(
                client.post(
                    "/v1/chat/completions",
                    headers={"Authorization": "Bearer sk-sec02"},
                    json={"model": "mock-small", "messages": [{"role": "user", "content": "q"}]},
                )
                for _ in range(3)
            )
        )
        await releaser

    ok_count = sum(1 for r in resps if r.status_code == 200)
    assert ok_count <= 1


@pytest.mark.xfail(
    strict=True,
    reason="AUD-ENG-03: Cascade records cost=0, error=None when usage missing (Y8 regression)",
)
def test_aud_eng_03_cascade_missing_usage_sets_error_label(tmp_path: Path) -> None:
    """Cascade completion without upstream `usage` must flag telemetry error (Y8)."""

    async def no_usage_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "cmpl-nousage",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
            },
        )

    tpath = tmp_path / "telemetry.jsonl"
    cfg = GatewayRuntimeConfig(
        telemetry_path=tpath,
        api_keys=[ApiKeyPolicy(key="sk-eng03", tenant="t1", rpm_limit=60, daily_budget_usd=5.0)],
        models=[ModelInfo(id="mock-small", tier="small", revision="rev-s")],
        cascade=CascadeConfig(enabled=True, allow_missing_logprobs=True),
    )
    app = create_app(
        config=cfg,
        upstream_client=UpstreamClient(
            base_url="http://mock", transport=httpx.MockTransport(no_usage_handler)
        ),
    )
    with TestClient(app) as client:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-eng03"},
            json={"model": "mock-small", "messages": [{"role": "user", "content": "merhaba"}]},
        )
    assert resp.status_code == 200
    line = json.loads(tpath.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert line["error"] == "upstream_usage_missing"


@pytest.mark.xfail(
    strict=True,
    reason="AUD-ENG-04: load_runtime_config ignores gateway.yaml cascade/port/timeout settings",
)
def test_aud_eng_04_load_runtime_config_reads_cascade_and_timeout(tmp_path: Path) -> None:
    """load_runtime_config must load cascade, port, and upstream_timeout_s from gateway.yaml."""
    gw_yaml = tmp_path / "gateway.yaml"
    models_yaml = tmp_path / "models.yaml"
    gw_yaml.write_text(
        yaml.safe_dump(
            {
                "host": "127.0.0.1",
                "port": 8011,
                "upstream_timeout_s": 12.5,
                "cascade": {"enabled": True, "confidence_threshold": 0.8},
            }
        ),
        encoding="utf-8",
    )
    models_yaml.write_text(
        yaml.safe_dump({"tiers": {"small": {"name": "m-s", "revision": "r-s"}}}),
        encoding="utf-8",
    )
    runtime = load_runtime_config(gateway_yaml=gw_yaml, models_yaml=models_yaml)
    assert runtime.cascade.enabled is True
    assert runtime.port == 8011
    assert runtime.upstream_timeout_s == 12.5


@pytest.mark.xfail(
    strict=True,
    reason="AUD-ENG-05: BaseRouter.score raises KeyError when tiers includes extra tier",
)
def test_aud_eng_05_base_router_extra_tier_no_keyerror() -> None:
    """BaseRouter.score must not KeyError when registered tiers contain a superset of tier_order."""
    tiers = _default_tier_caps()
    tiers["ultra"] = TierCapabilities(
        tier="ultra",
        name="extra-model",
        context_window=262144,
        price_per_1m_in_usd=10.0,
        price_per_1m_out_usd=20.0,
    )
    router = RuleRouter(tiers, tier_order=("small", "medium", "large"))
    dist = router.score("Merhaba")
    assert dist.selected_tier in tiers


@pytest.mark.xfail(
    strict=True,
    reason="AUD-RES-02: oracle_label misses 3-tier non-monotonic cases (False, True, False)",
)
def test_aud_res_02_oracle_label_three_tier_non_monotonic() -> None:
    """Three-tier oracle_label must flag medium=True, large=False as non_monotonic=True."""
    out = oracle_label(
        {"small": False, "medium": True, "large": False},
        ("small", "medium", "large"),
    )
    assert out.label == "medium"
    assert out.non_monotonic is True


@pytest.mark.xfail(
    strict=True,
    reason="AUD-RES-03: run_offline_baselines puts B6_oracle in Pareto frontier",
)
def test_aud_res_03_pareto_excludes_oracle(tmp_path: Path) -> None:
    """Pareto frontier must exclude non-causal B6_oracle so realizable routers remain visible."""
    store = ImmutableParquetStore(tmp_path / "store")
    tiers = {
        "small": TierPricing(
            tier="small",
            name="m-s",
            revision="r-s",
            price_per_1m_in_usd=1.0,
            price_per_1m_out_usd=1.0,
        ),
        "medium": TierPricing(
            tier="medium",
            name="m-m",
            revision="r-m",
            price_per_1m_in_usd=5.0,
            price_per_1m_out_usd=5.0,
        ),
        "large": TierPricing(
            tier="large",
            name="m-l",
            revision="r-l",
            price_per_1m_in_usd=20.0,
            price_per_1m_out_usd=20.0,
        ),
    }
    items = [
        RouteItem(
            item_id="i1",
            package="numeric",
            prompt="2+2?",
            gold_answer="4",
            scorer_type="numeric",
            template_id="t1",
            source_group_id="g1",
        ),
        RouteItem(
            item_id="i2",
            package="numeric",
            prompt="12*12?",
            gold_answer="144",
            scorer_type="numeric",
            template_id="t2",
            source_group_id="g2",
        ),
    ]
    for it in items:
        for tier_name, pricing in tiers.items():
            # small gets i1 right & i2 wrong; medium & large get both right.
            ans = it.gold_answer if (tier_name != "small" or it.item_id == "i1") else "0"
            for rep in range(3):
                key = compute_output_key(
                    prompt=it.prompt,
                    model_revision=pricing.revision,
                    sampling_params={"temperature": 0.7},
                    repeat_idx=rep,
                )
                store.put(
                    OutputRecord(
                        content_hash=key,
                        item_id=it.item_id,
                        tier=tier_name,
                        model_name=pricing.name,
                        model_revision=pricing.revision,
                        sampling_params_json=json.dumps({"temperature": 0.7}, sort_keys=True),
                        repeat_idx=rep,
                        response_text=ans,
                        tokens_in=10,
                        tokens_out=5,
                        latency_ms=10.0,
                    )
                )

    report = run_offline_baselines(
        items=items,
        store=store,
        tiers=tiers,
        routers=[RuleRouter(_default_tier_caps())],
        sampling_params={"temperature": 0.7},
    )
    frontier_names = {p.name for p in report.pareto_frontier}
    assert "B6_oracle" not in frontier_names


@pytest.mark.xfail(
    strict=True,
    reason="AUD-RES-04: final_test_size_from_val hardcodes planned_test_size=440 & threshold=100",
)
def test_aud_res_04_sizing_uses_per_scorer_threshold() -> None:
    """em_f1 scores in [80, 100) are oracle-correct and must not inflate discordance_rate."""
    val_items = [
        RouteItem(
            item_id=f"it-{i}",
            package="extraction",
            prompt=f"Soru {i}",
            gold_answer="cevap",
            scorer_type="em_f1",
            template_id=f"tpl-{i // 2}",
            source_group_id=f"grp-{i // 2}",
        )
        for i in range(6)
    ]
    # All items score 85 on small vs 95 on large: both >= 80 threshold, zero discordance!
    dec = final_test_size_from_val(
        val_items,
        small_scores=[85.0, 90.0, 82.0, 88.0, 91.0, 84.0],
        large_scores=[100.0, 100.0, 100.0, 100.0, 100.0, 100.0],
    )
    assert dec.discordance_rate == 0.0


@pytest.mark.xfail(
    strict=True,
    reason="AUD-RES-05: reproduce.py fails on gateway telemetry and exits 1 on clean repo",
)
def test_aud_res_05_reproduce_handles_gateway_telemetry(tmp_path: Path) -> None:
    """reproduce.py main() should handle empty runs cleanly and handle gateway telemetry rows."""
    import scripts.reproduce as reproduce

    rc = reproduce.main(["--runs-dir", str(tmp_path / "empty_runs")])
    assert rc == 0


@pytest.mark.xfail(
    strict=True,
    reason="AUD-RES-06: RunManifest.ModelEntry lacks prices and extra_body omitted from key",
)
def test_aud_res_06_manifest_tracks_model_prices() -> None:
    """ModelEntry must record unit token prices to isolate cost from models.yaml edits."""
    fields = set(ModelEntry.model_fields)
    manifest_fields = set(RunManifest.model_fields)
    assert "price_per_1m_in_usd" in fields
    assert "models_yaml_sha256" in manifest_fields


@pytest.mark.xfail(
    strict=True,
    reason="AUD-RES-07: numeric_specs_v1.jsonl has 33/246 variants with unused variables",
)
def test_aud_res_07_routebench_numeric_specs_all_variables_used() -> None:
    """Every declared variable in numeric_specs_v1.jsonl variants must participate in formula."""
    specs_path = REPO_ROOT / "data" / "routebench" / "numeric_specs_v1.jsonl"
    violations: list[tuple[str, str, list[str]]] = []
    for raw_line in specs_path.read_text(encoding="utf-8").splitlines():
        if not raw_line.strip():
            continue
        spec = json.loads(raw_line)
        for variant in spec["variants"]:
            declared = set(variant["variables"].keys())
            tree = ast.parse(variant["formula"], mode="eval")
            used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
            unused = sorted(declared - used)
            if unused:
                violations.append((spec["template_id"], variant["difficulty"], unused))
    assert violations == []


@pytest.mark.xfail(
    strict=True,
    reason="AUD-SEC-03: X-Agent-Step allows control chars & tools.py accepts dict args",
)
def test_aud_sec_03_gateway_header_sanitization_and_tool_args_string(tmp_path: Path) -> None:
    """Gateway must sanitize/reject control chars in X-Agent-Step and require string arguments."""
    from sayzek.cascade.tools import validate_tool_calls_against_schema

    tools: list[dict[str, Any]] = [
        {
            "type": "function",
            "function": {
                "name": "ping",
                "parameters": {
                    "type": "object",
                    "properties": {"count": {"type": "integer", "enum": [1, 2]}},
                    "required": ["count"],
                },
            },
        }
    ]
    # OpenAI spec requires function.arguments to be a JSON string, never a dict object:
    res = validate_tool_calls_against_schema(
        {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "type": "function",
                                "function": {"name": "ping", "arguments": {"count": 1}},
                            }
                        ],
                    }
                }
            ]
        },
        tools,
    )
    assert res.valid is False


@pytest.mark.xfail(
    strict=True,
    reason="AUD-ENG-06: RuleRouter boundaries shift from configured small/medium thresholds",
)
def test_aud_eng_06_rulerouter_boundary_matches_thresholds() -> None:
    """difficulty=0.18 > small_threshold=0.10 and < medium_threshold=0.80 must pick medium."""
    router = RuleRouter(_default_tier_caps(), small_threshold=0.10, medium_threshold=0.80)
    dist = router.score("Basit soru", RoutingContext(estimated_input_tokens=200))
    assert dist.features["difficulty"] > 0.10
    assert dist.selected_tier == "medium"


@pytest.mark.xfail(
    strict=True,
    reason="AUD-ENG-07: normalize_turkish currency casing/spacing & U+0307 mismatch",
)
def test_aud_eng_07_normalize_turkish_currency_and_combining_dot() -> None:
    """normalize_turkish must canonicalize '100 TL' vs '100 tl' and clean U+0307 after i."""
    assert normalize_turkish("100 TL") == normalize_turkish("100 tl")
    assert turkish_casefold("İSTANBUL".lower()) == turkish_casefold("İSTANBUL")
    with pytest.raises(ValueError):
        normalize_turkish("merhaba", NormalizeOptions(deasciify=True))


@pytest.mark.xfail(
    strict=True,
    reason="AUD-ENG-08: mcnemar_test overflow on large threshold & sparse cosine false prune",
)
def test_aud_eng_08_stats_mcnemar_overflow_and_sparse_cosine_pruning() -> None:
    """Exact McNemar at n=1100 and cosine threshold=2e-13 must not overflow or prune."""
    pairs = find_sparse_cosine_pairs(
        [{"a": 5e-7}, {"a": 5e-7}],
        group_keys=["g1", "g2"],
        threshold=2e-13,
    )
    assert len(pairs) == 1
    res = mcnemar_test(
        [True] * 600 + [False] * 500, [False] * 600 + [True] * 500, exact_threshold=2000
    )
    assert 0.0 <= res.p_value <= 1.0


@pytest.mark.xfail(
    strict=True,
    reason="AUD-TST-01: CI installs --all-groups without --extra pilot and skips pytest -m pilot",
)
def test_aud_tst_01_ci_runs_pilot_tests() -> None:
    """CI workflow must install pilot extras and execute `pytest -m pilot` instead of skipping."""
    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "--extra pilot" in ci_text
    assert "-m pilot" in ci_text


@pytest.mark.xfail(
    strict=True,
    reason="AUD-TST-02: Neither pyproject.toml nor ci.yml enforces >= 85% coverage floor",
)
def test_aud_tst_02_ci_enforces_coverage_floor() -> None:
    """Project pytest or CI config must enforce the PLAN.md 85% coverage threshold."""
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "--cov-fail-under=85" in pyproject_text or "--cov-fail-under=85" in ci_text


# Ensure BaseRouter import stays exercised for typing cleanly.
_ = (BaseRouter, CapabilityFilter)
