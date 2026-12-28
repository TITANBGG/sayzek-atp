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

from sayzek.cache.semantic import CacheConfig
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


def cached_config(tmp_path: Path) -> GatewayRuntimeConfig:
    cfg = config(tmp_path)
    cfg.cache = CacheConfig(
        enabled=True,
        similarity_threshold=0.95,
        store_timeout_ms=5000,
        db_path=tmp_path / "cache.sqlite3",
    )
    return cfg


def finished(text: str = "ok") -> dict[str, Any]:
    message = {"role": "assistant", "content": text}
    return {**ANSWER, "choices": [{"message": message, "finish_reason": "stop"}]}


def ask(text: str, **extra: Any) -> dict[str, Any]:
    return {**BODY, "messages": [{"role": "user", "content": text}], **extra}


@pytest.mark.parametrize(
    ("values", "tier", "written"),
    [([1.0, 0.0], "small", False), ([-1.0, 0.0], "medium", True), ([0.0, 1.0], "large", True)],
)
async def test_the_cache_answers_before_the_router(
    tmp_path: Path, values: list[float], tier: str, written: bool
) -> None:
    """RQ3 cell "both on": cache first; rule 4 looks at the tier that really answered."""
    cfg = cached_config(tmp_path)
    with respx.mock() as mock:
        embed = mock.post(EMBED).mock(return_value=vector(values))
        chat = mock.post(CHAT).respond(200, json=finished())
        async with client(cfg) as c:
            first = await c.post("/v1/chat/completions", json=BODY)
            second = await c.post("/v1/chat/completions", json=BODY)
        assert first.status_code == second.status_code == 200
        assert chat.call_count == (1 if written else 2)
        assert embed.call_count == (3 if written else 4)  # a hit never reaches the router
    miss, repeat = read_records(cfg.telemetry_path)
    assert (miss.tier, miss.route_decision) == (tier, f"router:two_stage:{tier}")
    assert miss.cache_decision == "miss" and miss.scores
    if written:
        assert miss.cache_reason == "written"
        assert second.headers["x-sayzek-cache"] == "hit"
        assert (repeat.cache_decision, repeat.route_decision) == ("hit", "cache_hit")
        assert repeat.stage_ms.route is None and repeat.cost.usd == 0.0
    else:
        assert miss.cache_reason == "not_written:small_tier_without_cascade"
        assert (repeat.cache_decision, repeat.tier) == ("miss", "small")


async def test_embedding_time_of_a_miss_counts_the_cache_and_the_router(tmp_path: Path) -> None:
    cfg = cached_config(tmp_path)

    async def slow(_request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.05)
        return vector([0.0, 1.0])

    with respx.mock() as mock:
        mock.post(EMBED).mock(side_effect=slow)
        mock.post(CHAT).respond(200, json=finished())
        async with client(cfg) as c:
            await c.post("/v1/chat/completions", json=BODY)
    (row,) = read_records(cfg.telemetry_path)
    assert row.stage_ms.embed is not None and row.stage_ms.embed >= 90


async def test_simultaneous_routed_requests_share_one_answer(tmp_path: Path) -> None:
    cfg = cached_config(tmp_path)

    async def slow(_request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.1)
        return httpx.Response(200, json=finished())

    with respx.mock() as mock:
        mock.post(EMBED).mock(return_value=vector([0.0, 1.0]))
        chat = mock.post(CHAT).mock(side_effect=slow)
        async with client(cfg) as c:
            await asyncio.gather(*(c.post("/v1/chat/completions", json=BODY) for _ in range(3)))
        assert chat.call_count == 1
    rows = read_records(cfg.telemetry_path)
    assert sorted(str(row.cache_decision) for row in rows) == ["miss", "shared", "shared"]


async def test_named_model_and_automatic_requests_do_not_share_answers(tmp_path: Path) -> None:
    cfg = cached_config(tmp_path)
    with respx.mock() as mock:
        mock.post(EMBED).mock(return_value=vector([0.0, 1.0]))
        chat = mock.post(CHAT).respond(200, json=finished())
        async with client(cfg) as c:
            await c.post("/v1/chat/completions", json=BODY)
            await c.post("/v1/chat/completions", json={**BODY, "model": cfg.models[2].id})
        assert chat.call_count == 2


@pytest.mark.parametrize("change", ["nothing", "router", "revision", "settings"])
async def test_a_new_router_or_tier_setting_does_not_reuse_old_answers(
    tmp_path: Path, change: str
) -> None:
    cfg = cached_config(tmp_path)
    with respx.mock() as mock:
        mock.post(EMBED).mock(return_value=vector([0.0, 1.0]))
        chat = mock.post(CHAT).respond(200, json=finished())
        async with client(cfg) as c:
            await c.post("/v1/chat/completions", json=BODY)
        if change == "router":
            path = cfg.routing.router_path
            path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        elif change == "revision":  # of a tier that did not write the answer
            cfg.models[0].revision += "-new"
        elif change == "settings":
            cfg.models[1].extra_body = {"chat_template_kwargs": {"enable_thinking": True}}
        async with client(cfg) as c:
            await c.post("/v1/chat/completions", json=BODY)
        assert chat.call_count == (1 if change == "nothing" else 2)


async def test_requests_with_tools_skip_the_cache_and_are_routed(tmp_path: Path) -> None:
    cfg = cached_config(tmp_path)
    body = ask("Selam!", tools=[{"type": "function", "function": {"name": "lookup"}}])
    with respx.mock() as mock:
        mock.post(EMBED).mock(return_value=vector([0.0, 1.0]))
        chat = mock.post(CHAT).respond(200, json=finished())
        async with client(cfg) as c:
            for _ in range(2):
                assert (await c.post("/v1/chat/completions", json=body)).status_code == 200
        assert chat.call_count == 2
    for row in read_records(cfg.telemetry_path):
        assert (row.cache_decision, row.cache_reason) == ("bypass", "tools")
        assert row.route_decision == "router:two_stage:large"


async def test_failed_embeddings_stop_neither_the_cache_nor_the_router(tmp_path: Path) -> None:
    cfg = cached_config(tmp_path)
    with respx.mock() as mock:
        mock.post(EMBED).respond(503)
        mock.post(CHAT).respond(200, json=finished())
        async with client(cfg) as c:
            assert (await c.post("/v1/chat/completions", json=BODY)).status_code == 200
    (row,) = read_records(cfg.telemetry_path)
    assert (row.cache_decision, row.cache_reason) == ("error", "embed_error")
    assert (row.tier, row.route_decision) == ("large", "router:fallback:embedding")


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


SERVED_TODAY = Path("configs/models-2026-12-28.yaml")


def routed_to(model: str) -> dict[str, Any]:
    """An answer in which EVREN names the model that really ran."""
    answer = finished()
    return {**answer, "usage": {**ANSWER["usage"], "evren": {"routed_model": model}}}


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    ("routed", "error"),
    [("deepseek/deepseek-v4.1-flash", None), ("other/model", "upstream_model_mismatch")],
)
async def test_telemetry_names_the_model_that_really_answered(
    tmp_path: Path, stream: bool, routed: str, error: str | None
) -> None:
    """Regression: on 2026-12-25 EVREN began to answer withdrawn names with other models."""
    cfg = config(tmp_path, SERVED_TODAY)
    body = {**BODY, "model": "deepseek-v4.1-flash", "stream": stream}
    with respx.mock() as mock:
        if stream:
            usage = json.dumps({"choices": [], "usage": routed_to(routed)["usage"]})
            sse = f"data: {usage}\n\ndata: [DONE]\n\n"
            mock.post(CHAT).respond(200, text=sse, headers={"Content-Type": "text/event-stream"})
        else:
            mock.post(CHAT).respond(200, json=routed_to(routed))
        async with client(cfg) as c:
            assert (await c.post("/v1/chat/completions", json=body)).status_code == 200
    (row,) = read_records(cfg.telemetry_path)
    assert row.model_revision == f"deepseek-v4.1-flash@{routed}"
    assert row.error == error
    assert (row.tokens_in, row.tokens_out) == (3, 1)


async def test_an_answer_of_another_model_is_not_cached(tmp_path: Path) -> None:
    cfg = config(tmp_path, SERVED_TODAY)
    cfg.cache = cached_config(tmp_path).cache
    body = {**BODY, "model": "deepseek-v4.1-flash"}
    with respx.mock() as mock:
        mock.post(EMBED).mock(return_value=vector([1.0, 0.0]))
        chat = mock.post(CHAT).respond(200, json=routed_to("other/model"))
        async with client(cfg) as c:
            for _ in range(2):
                assert (await c.post("/v1/chat/completions", json=body)).status_code == 200
        assert chat.call_count == 2
    assert [row.cache_reason for row in read_records(cfg.telemetry_path)] == [
        "not_written:model_mismatch"
    ] * 2


async def test_a_cascade_answer_of_another_model_is_labelled_and_not_cached(
    tmp_path: Path,
) -> None:
    cfg = config(tmp_path, SERVED_TODAY)
    cfg.routing = RoutingConfig()
    cfg.cascade = CascadeConfig(enabled=True)
    cfg.cache = cached_config(tmp_path).cache
    body = {**BODY, "model": "deepseek-v4.1-flash"}
    with respx.mock() as mock:
        mock.post(EMBED).mock(return_value=vector([1.0, 0.0]))
        mock.post(CHAT).respond(200, json=routed_to("other/model"))
        async with client(cfg) as c:
            assert (await c.post("/v1/chat/completions", json=body)).status_code == 200
    (row,) = read_records(cfg.telemetry_path)
    assert row.error == "upstream_model_mismatch"
    assert row.model_revision == "deepseek-v4.1-flash@other/model"
    assert row.cache_reason == "not_written:model_mismatch"
