"""Pass-through and two-stage routing against an isolated respx backend."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from scripts.export_finalist import read_finalist
from scripts.faz1_val_analysis import build_parser, load_embedding_cache, load_trainval_items

from sayzek.cascade import CascadeConfig
from sayzek.gateway import ApiKeyPolicy, GatewayRuntimeConfig, create_app
from sayzek.gateway.app import load_runtime_config
from sayzek.gateway.routing import RoutingConfig
from sayzek.router import EmbeddingLogisticRouter, RoutingContext, TwoStageEmbeddingRouter
from sayzek.router.types import load_tier_capabilities
from sayzek.telemetry import read_records

URL = "https://mock.example/v1"
CHAT = URL + "/chat/completions"
EMBED = URL + "/embeddings"
BODY = {"model": "sayzek-auto", "messages": [{"role": "user", "content": "Selam!"}]}
ANSWER = {
    "choices": [{"message": {"role": "assistant", "content": "ok"}}],
    "usage": {"prompt_tokens": 3, "completion_tokens": 1},
}


def config(tmp_path: Path, models_yaml: Path = Path("configs/models.yaml")) -> GatewayRuntimeConfig:
    cfg = load_runtime_config(models_yaml=models_yaml)
    assert not cfg.routing.enabled
    cfg.upstream_base_url = URL
    cfg.upstream_api_key = None
    cfg.api_keys = [ApiKeyPolicy(key="local", tenant="tenant")]
    cfg.telemetry_path = tmp_path / "telemetry.jsonl"
    path = tmp_path / "router.json"
    tiers = load_tier_capabilities(models_yaml)
    model = TwoStageEmbeddingRouter(tiers, feature_mode="embedding").fit(
        ["sample", "other", "third"],
        ["small", "medium", "large"],
        contexts=[RoutingContext(embedding=v) for v in [[1.0, 0.0], [-1.0, 0.0], [0.0, 1.0]]],
    )
    path.write_text(json.dumps(model.to_dict()), encoding="utf-8")
    cfg.routing = RoutingConfig(enabled=True, router_path=path)
    return cfg


def client(cfg: GatewayRuntimeConfig) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(cfg)),
        headers={"Authorization": "Bearer local"},
        base_url="http://test",
    )


def vector(values: list[float]) -> httpx.Response:
    return httpx.Response(200, json={"data": [{"embedding": values}]})


@pytest.mark.parametrize("tools", [False, True])
async def test_selection_and_capabilities(tmp_path: Path, tools: bool) -> None:
    cfg = config(tmp_path)
    cfg.models[0].supports_tools = False
    body = dict(BODY)
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": "lookup"}}]
    with respx.mock() as mock:
        embed = mock.post(EMBED).mock(return_value=vector([1.0, 0.0]))
        chat = mock.post(CHAT).respond(200, json=ANSWER)
        async with client(cfg) as c:
            models = (await c.get("/v1/models")).json()["data"]
            assert "sayzek-auto" in {m["id"] for m in models}
            assert (await c.post("/v1/chat/completions", json=body)).status_code == 200
        assert json.loads(embed.calls[0].request.content) == {
            "model": "qwen3-embedding-8b",
            "input": "Selam!",
        }
        sent = json.loads(chat.calls[0].request.content)
        assert (sent["model"] == cfg.models[0].id) is not tools
        if tools:
            assert sent["tools"] == body["tools"]
        (row,) = read_records(cfg.telemetry_path)
        assert row.route_decision == f"router:two_stage:{row.tier}"
        assert row.stage_ms.embed is not None and row.stage_ms.route is not None
        assert row.scores and row.scores["small_sufficiency_score"] > 0.5
        assert row.prompt_text is None and row.tokens_in == 3


@pytest.mark.parametrize("reason", ["timeout", "embedding", "load", "score"])
async def test_fallback(tmp_path: Path, reason: str, caplog: pytest.LogCaptureFixture) -> None:
    cfg = config(tmp_path)
    cfg.routing.embed_timeout_ms = 20
    attempted = asyncio.Event()
    if reason == "load":
        cfg.routing.router_path.write_text("{}", encoding="utf-8")

    async def respond(request: httpx.Request) -> httpx.Response:
        attempted.set()
        if reason == "timeout":
            await asyncio.sleep(0.1)
        if reason == "embedding":
            return httpx.Response(503)
        return vector([0.0])

    # respx registers a call only after its handler returns. A cancelled one never does.
    with respx.mock(assert_all_called=reason != "timeout") as mock:
        if reason != "load":
            mock.post(EMBED).mock(side_effect=respond)
        chat = mock.post(CHAT).respond(200, json=ANSWER)
        async with client(cfg) as c:
            if reason == "load":
                assert "Cannot load routing model" in caplog.text
            assert (await c.post("/v1/chat/completions", json=BODY)).status_code == 200
        sent = json.loads(chat.calls[0].request.content)
        assert attempted.is_set() == (reason != "load")
        assert sent["model"] == "glm-5.3" and sent["max_tokens"] == 4096
        assert sent["chat_template_kwargs"]["enable_thinking"]
        (row,) = read_records(cfg.telemetry_path)
        assert row.route_decision == f"router:fallback:{reason}"
        assert row.tier == "large" and row.scores is None


async def test_passthrough(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    cfg.routing.enabled = False
    body = {**BODY, "model": cfg.models[0].id}
    with respx.mock() as mock:
        chat = mock.post(CHAT).respond(200, json=ANSWER)
        async with client(cfg) as c:
            assert (await c.post("/v1/chat/completions", json=BODY)).status_code == 400
            assert (await c.post("/v1/chat/completions", json=body)).json() == ANSWER
        assert json.loads(chat.calls[0].request.content) == {**cfg.default_body, **body}
    (row,) = read_records(cfg.telemetry_path)
    assert row.route_decision == "passthrough" and row.stage_ms.route is None


@pytest.mark.parametrize(
    ("mode", "asked", "thinking"),
    [
        ("passthrough", ["gemma-4-31b", "gemma-4-31b-thinking"], [False, True]),
        ("router", ["sayzek-auto"], [True]),
        ("cascade", ["gemma-4-31b"], [False, True]),
    ],
)
async def test_two_tiers_can_be_one_model_in_two_thinking_modes(
    tmp_path: Path, mode: str, asked: list[str], thinking: list[bool]
) -> None:
    cfg = config(tmp_path, Path("configs/models-thinking-middle.yaml"))
    cfg.routing.enabled = mode == "router"
    cfg.cascade = CascadeConfig(enabled=mode == "cascade", max_escalations=1)
    with respx.mock(assert_all_called=False) as mock:
        mock.post(EMBED).mock(return_value=vector([-1.0, 0.0]))  # goes to the middle tier
        chat = mock.post(CHAT).respond(200, json=ANSWER)  # without logprobs: cascade escalates
        async with client(cfg) as c:
            listed = {m["id"] for m in (await c.get("/v1/models")).json()["data"]}
            for model in asked:
                assert model in listed
                body = {**BODY, "model": model}
                assert (await c.post("/v1/chat/completions", json=body)).status_code == 200
        sent = [json.loads(call.request.content) for call in chat.calls]
    assert {body["model"] for body in sent} == {"gemma-4-31b"}  # the name that EVREN knows
    assert [body["chat_template_kwargs"]["enable_thinking"] for body in sent] == thinking


async def test_capability_fallback_avoids_unsupported_tier(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    cfg.models[2].supports_tools = False
    body = {
        **BODY,
        "tools": [{"type": "function", "function": {"name": "lookup"}}],
        "max_tokens": 7,
    }
    with respx.mock() as mock:
        mock.post(EMBED).mock(side_effect=httpx.ReadTimeout("timeout"))
        chat = mock.post(CHAT).respond(200, json=ANSWER)
        async with client(cfg) as c:
            assert (await c.post("/v1/chat/completions", json=body)).status_code == 200
        sent = json.loads(chat.calls[0].request.content)
        assert sent["max_tokens"] == 7 and sent["model"] == cfg.models[1].id
    assert read_records(cfg.telemetry_path)[0].route_decision == "router:fallback:timeout"
    for model in cfg.models:
        model.supports_tools = False
    with respx.mock():
        async with client(cfg) as c:
            assert (await c.post("/v1/chat/completions", json=body)).status_code == 400


async def test_routed_stream_preserves_decision(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    with respx.mock() as mock:
        mock.post(EMBED).mock(return_value=vector([1.0, 0.0]))
        mock.post(CHAT).respond(
            200,
            text='data: {"usage":{"prompt_tokens":3,"completion_tokens":1}}\n\ndata: [DONE]\n\n',
            headers={"Content-Type": "text/event-stream"},
        )
        async with client(cfg) as c:
            response = await c.post("/v1/chat/completions", json={**BODY, "stream": True})
            assert "[DONE]" in response.text
    (row,) = read_records(cfg.telemetry_path)
    assert row.route_decision == "router:two_stage:small" and row.scores


async def test_the_task_type_rule_is_served_as_well(tmp_path: Path) -> None:
    """Owner decision 1 may make the simple rule the main policy of RQ1."""
    cfg = config(tmp_path)
    rule = EmbeddingLogisticRouter(
        load_tier_capabilities(Path("configs/models.yaml")), name="task_type_rule_predicted"
    ).fit([[1.0, 0.0], [0.0, 1.0]], ["small", "large"])
    cfg.routing.router_path.write_text(json.dumps(rule.to_dict()), encoding="utf-8")
    with respx.mock() as mock:
        mock.post(EMBED).mock(side_effect=[vector([1.0, 0.0]), vector([0.0, 1.0])])
        mock.post(CHAT).respond(200, json=ANSWER)
        async with client(cfg) as c:
            for _ in range(2):
                assert (await c.post("/v1/chat/completions", json=BODY)).status_code == 200
    assert [(row.tier, row.route_decision) for row in read_records(cfg.telemetry_path)] == [
        (tier, f"router:task_type_rule_predicted:{tier}") for tier in ("small", "large")
    ]


def test_config_conflicts(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    cfg.cascade.enabled = True
    with pytest.raises(ValueError, match="cascade"):
        create_app(cfg)
    cfg.cascade.enabled = False
    cfg.routing.enabled = False
    cfg.models[1].id = cfg.models[0].id  # the second one would silently replace the first
    with pytest.raises(ValueError, match="share the id"):
        create_app(cfg)
    cfg.routing.enabled = True
    cfg.models.pop()
    with pytest.raises(ValueError, match="tier"):
        create_app(cfg)


async def test_frozen_val_all_tiers(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    cfg.routing.router_path = Path("runs/t02-router-20261217/router.json")
    if not cfg.routing.router_path.exists():
        pytest.skip("Requires local candidate 26 export and cached EVREN train/val artifacts")
    args = build_parser().parse_args(["routing", "--out-dir", str(tmp_path)])
    train, val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    embeddings, _ = load_embedding_cache(args.embeddings, args.embedding_manifest, [*train, *val])
    decisions = read_finalist()["decisions"]
    with respx.mock() as mock:
        embed = mock.post(EMBED)
        chat = mock.post(CHAT).respond(200, json=ANSWER)
        async with client(cfg) as c:
            for tier in ("small", "medium", "large"):
                it = next(
                    i for i in val if i.item_id in decisions and decisions[i.item_id][0] == tier
                )
                embed.mock(return_value=vector(embeddings[it.item_id]))
                payload: dict[str, Any] = {
                    "model": "sayzek-auto",
                    "logprobs": True,
                    "messages": [{"role": "user", "content": it.prompt}],
                }
                if it.agent_spec:
                    payload["tools"] = it.agent_spec["tools"]
                assert (await c.post("/v1/chat/completions", json=payload)).status_code == 200
                assert json.loads(embed.calls.last.request.content)["input"] == it.prompt
                row = read_records(cfg.telemetry_path)[-1]
                assert row.tier == tier
                assert row.scores == {"small_sufficiency_score": decisions[it.item_id][1]}
                assert json.loads(chat.calls.last.request.content)["model"] == next(
                    m.id for m in cfg.models if m.tier == tier
                )
