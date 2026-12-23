"""Unit and FastAPI integration tests for Faz 1.5 cascade, ADR-007 SSE, tools, and S4."""

from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from sayzek.cascade import (
    CascadeConfig,
    CascadeEngine,
    CascadeTierModel,
    InvalidToolCallsError,
    LogprobConfidence,
    buffered_completion_to_sse_chunks,
    calibrate_temperature,
    expected_calibration_error,
    extract_logprob_confidence,
    validate_tool_calls_against_schema,
)
from sayzek.gateway import ApiKeyPolicy, GatewayRuntimeConfig, ModelInfo, UpstreamClient, create_app
from sayzek.gateway.auth import AuthAndQuotaGuard
from sayzek.sim.baselines import logprob_confidence_from_record
from sayzek.store import OutputRecord


def _tier_models() -> dict[str, CascadeTierModel]:
    return {
        "small": CascadeTierModel(
            id="gemma-4-31b",
            tier="small",
            revision="gemma-4-31b@google/gemma-4-31b",
            price_per_1m_in_usd=0.378,
            price_per_1m_out_usd=1.285,
        ),
        "medium": CascadeTierModel(
            id="qwen3.8-flash-next",
            tier="medium",
            revision="qwen3.8-flash-next@qwen/qwen3.8-flash-next",
            price_per_1m_in_usd=0.567,
            price_per_1m_out_usd=1.776,
        ),
        "large": CascadeTierModel(
            id="glm-5.3",
            tier="large",
            revision="glm-5.3@zai/glm-5.3-fp8",
            price_per_1m_in_usd=5.293,
            price_per_1m_out_usd=16.635,
        ),
    }


def _completion_payload(
    *,
    model: str = "gemma-4-31b",
    content: str | None = "Merhaba",
    logprob: float | None = -0.05,
    top_logprobs: list[dict[str, Any]] | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    tokens_in: int = 100,
    tokens_out: int = 20,
) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    choice: dict[str, Any] = {
        "index": 0,
        "message": msg,
        "finish_reason": "tool_calls" if tool_calls else "stop",
    }
    if logprob is not None:
        tok: dict[str, Any] = {"token": "ok", "logprob": logprob}
        if top_logprobs is not None:
            tok["top_logprobs"] = top_logprobs
        choice["logprobs"] = {"content": [tok]}
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1,
        "model": model,
        "choices": [choice],
        "usage": {
            "prompt_tokens": tokens_in,
            "completion_tokens": tokens_out,
            "total_tokens": tokens_in + tokens_out,
        },
    }


def _stored(text: str, tokens: list[dict[str, Any]], tool_calls: str | None = None) -> float:
    """Confidence of a stored answer."""
    record = OutputRecord(
        content_hash="h",
        item_id="i",
        tier="medium",
        model_name="gemma-4-31b",
        model_revision="r",
        sampling_params_json="{}",
        repeat_idx=0,
        response_text=text,
        tokens_in=100,
        tokens_out=len(tokens),
        latency_ms=1.0,
        logprobs_json=json.dumps({"content": tokens}),
        tool_calls_json=tool_calls,
    )
    item: Any = None  # not used by the function
    return logprob_confidence_from_record(item, "medium", record)


@pytest.mark.parametrize("marker", ["<channel|>", "</think>"])
def test_confidence_counts_only_the_answer_after_the_thinking(marker: str) -> None:
    thinking = [{"token": "Acaba", "logprob": -3.0}, {"token": marker, "logprob": -0.9}]
    answer = [{"token": "42", "logprob": -0.1}, {"token": ".", "logprob": -0.3}]

    def confidence(tokens: list[dict[str, Any]]) -> LogprobConfidence:
        payload = _completion_payload(content="42.")
        payload["choices"][0]["logprobs"] = {"content": tokens}
        return extract_logprob_confidence(payload)

    assert confidence(answer).n_tokens == 2
    assert confidence([*thinking, *answer]) == confidence(answer)
    assert _stored("42.", [*thinking, *answer]) == confidence(answer).confidence


def test_answer_cut_off_while_thinking_has_no_confidence() -> None:
    thinking = [{"token": "Acaba", "logprob": -0.01}]
    cut = _completion_payload(content=None, logprob=-0.01)
    assert extract_logprob_confidence(cut) == LogprobConfidence(n_tokens=0, confidence=0.0)
    assert _stored("", thinking) == 0.0

    # A tool call has no text either, but it is an answer.
    call = {"id": "c", "type": "function", "function": {"name": "f", "arguments": "{}"}}
    payload = _completion_payload(content=None, logprob=-0.01, tool_calls=[call])
    assert extract_logprob_confidence(payload).confidence > 0.9
    assert _stored("", thinking, json.dumps([call])) > 0.9


def test_logprob_confidence_ece_and_temperature_calibration() -> None:
    """Tests logprob confidence bounds, entropy penalty, binned ECE, and temp tuning."""
    high = extract_logprob_confidence(
        _completion_payload(
            logprob=-0.02,
            top_logprobs=[{"token": "a", "logprob": -0.02}, {"token": "b", "logprob": -4.5}],
        )
    )
    low = extract_logprob_confidence(
        _completion_payload(
            logprob=-1.5,
            top_logprobs=[
                {"token": "a", "logprob": -1.4},
                {"token": "b", "logprob": -1.4},
                {"token": "c", "logprob": -1.4},
                {"token": "d", "logprob": -1.4},
            ],
        )
    )
    assert high.confidence > 0.85
    assert low.confidence < 0.35
    assert high.mean_entropy is not None and low.mean_entropy is not None
    assert high.mean_entropy < low.mean_entropy

    missing = extract_logprob_confidence(_completion_payload(logprob=None))
    assert missing.n_tokens == 0 and missing.confidence == 0.0

    with pytest.raises(ValueError, match="temperature"):
        extract_logprob_confidence(_completion_payload(), temperature=0.0)

    # Binned ECE: 2 items in [0.8, 0.9) both correct -> |1.0 - 0.85| = 0.15;
    # 2 items in [0.1, 0.2) both wrong -> |0.0 - 0.15| = 0.15 => overall ECE = 0.15.
    ece = expected_calibration_error(
        [0.85, 0.85, 0.15, 0.15], [True, True, False, False], n_bins=10
    )
    assert ece == pytest.approx(0.15)
    for bad_ece in (
        ([], []),
        ([0.5], [True, False]),
        ([1.2], [True]),
    ):
        with pytest.raises(ValueError):
            expected_calibration_error(bad_ece[0], bad_ece[1])
    with pytest.raises(ValueError, match="n_bins"):
        expected_calibration_error([0.5], [True], n_bins=0)

    # Miscalibrated sharp logprobs (wrong at -0.2, right at -0.05) prefer higher temperature.
    temp = calibrate_temperature([-0.05, -0.05, -0.4, -0.4], [True, True, False, False])
    assert temp in {0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0}
    with pytest.raises(ValueError):
        calibrate_temperature([], [])
    with pytest.raises(ValueError, match="> 0"):
        calibrate_temperature([-0.1], [True], candidates=[0.0])


def test_tool_calls_schema_validation_covers_types_constraints_and_choice() -> None:
    """Validates OpenAI tool schemas including bool!=int, nested objects/arrays, and tool_choice."""
    tools = [
        {
            "type": "function",
            "function": {
                "name": "siparis_ekle",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "urun": {"type": "string", "minLength": 2, "maxLength": 20},
                        "adet": {"type": "integer", "minimum": 1, "maximum": 100},
                        "birim": {"type": "string", "enum": ["kutu", "palet"]},
                        "etiketler": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                        "meta": {
                            "type": "object",
                            "properties": {"acil": {"type": "boolean"}},
                            "required": ["acil"],
                            "additionalProperties": False,
                        },
                    },
                    "required": ["urun", "adet", "meta"],
                    "additionalProperties": False,
                },
            },
        }
    ]

    valid_resp = _completion_payload(
        content=None,
        tool_calls=[
            {
                "id": "call_1",
                "type": "function",
                "function": {
                    "name": "siparis_ekle",
                    "arguments": json.dumps(
                        {
                            "urun": "Elma",
                            "adet": 5,
                            "birim": "kutu",
                            "etiketler": ["taze"],
                            "meta": {"acil": False},
                        }
                    ),
                },
            }
        ],
    )
    assert validate_tool_calls_against_schema(valid_resp, tools).valid is True

    # bool must NOT satisfy integer!
    bool_as_int = _completion_payload(
        content=None,
        tool_calls=[
            {
                "id": "c1",
                "type": "function",
                "function": {
                    "name": "siparis_ekle",
                    "arguments": json.dumps({"urun": "Elma", "adet": True, "meta": {"acil": True}}),
                },
            }
        ],
    )
    res_bool = validate_tool_calls_against_schema(bool_as_int, tools)
    assert res_bool.valid is False and any("integer" in e.reason for e in res_bool.errors)

    # Invalid JSON, unknown tool, additionalProperties, missing required, enum violation.
    bad_json = _completion_payload(
        tool_calls=[
            {
                "id": "c",
                "type": "function",
                "function": {"name": "siparis_ekle", "arguments": "{bad"},
            }
        ]
    )
    assert validate_tool_calls_against_schema(bad_json, tools).valid is False

    unknown_tool = _completion_payload(
        tool_calls=[
            {"id": "c", "type": "function", "function": {"name": "bilinmeyen", "arguments": "{}"}}
        ]
    )
    assert validate_tool_calls_against_schema(unknown_tool, tools).valid is False

    extra_prop = _completion_payload(
        tool_calls=[
            {
                "id": "c",
                "type": "function",
                "function": {
                    "name": "siparis_ekle",
                    "arguments": json.dumps(
                        {
                            "urun": "Elma",
                            "adet": 1,
                            "birim": "kilo",
                            "etiketler": [],
                            "meta": {"acil": False, "fazla": 1},
                        }
                    ),
                },
            }
        ]
    )
    res_extra = validate_tool_calls_against_schema(extra_prop, tools)
    assert res_extra.valid is False and len(res_extra.errors) >= 3

    no_calls = _completion_payload(content="tamam", tool_calls=None)
    assert validate_tool_calls_against_schema(no_calls, tools).valid is True
    assert (
        validate_tool_calls_against_schema(no_calls, tools, tool_choice="required").valid is False
    )
    assert (
        validate_tool_calls_against_schema(
            valid_resp, tools, tool_choice={"type": "function", "function": {"name": "baska"}}
        ).valid
        is False
    )
    assert validate_tool_calls_against_schema(valid_resp, tools, tool_choice="none").valid is False

    union_tools = [
        {
            "type": "function",
            "function": {
                "name": "olcum",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "deger": {"type": ["number", "null"], "minimum": 0.5, "maximum": 9.5},
                        "etiket": {"type": "string", "minLength": 2, "maxLength": 4},
                    },
                    "required": ["deger"],
                },
            },
        }
    ]
    ok_union = _completion_payload(
        tool_calls=[
            {
                "id": "u1",
                "type": "function",
                "function": {"name": "olcum", "arguments": '{"deger": null, "etiket": "ab"}'},
            }
        ]
    )
    assert validate_tool_calls_against_schema(ok_union, union_tools).valid is True
    bad_union = _completion_payload(
        tool_calls=[
            {
                "id": "u2",
                "type": "function",
                "function": {
                    "name": "olcum",
                    "arguments": '{"deger": 12.0, "etiket": "uzun_metin"}',
                },
            },
            "not_an_object",  # type: ignore[list-item]
            {"id": "u3", "type": "function", "function": {"name": "olcum", "arguments": "[1, 2]"}},
        ]
    )
    res_union = validate_tool_calls_against_schema(bad_union, union_tools)
    assert res_union.valid is False and len(res_union.errors) >= 4
    assert validate_tool_calls_against_schema({}, union_tools).valid is False
    assert validate_tool_calls_against_schema({"choices": [{}]}, union_tools).valid is False


async def test_cascade_engine_escalation_tool_recovery_and_budget_cap() -> None:
    """Covers 2-hop escalation, cumulative costs, invalid tool recovery, and budget ceiling."""
    models = _tier_models()
    cfg = CascadeConfig(enabled=True, confidence_threshold=0.75, max_escalations=2)
    engine = CascadeEngine(tier_models=models, config=cfg)

    with pytest.raises(ValueError, match="No configured tiers"):
        CascadeEngine(tier_models=models, config=CascadeConfig(tier_order=["nonexistent"]))

    # small (low conf) -> medium (low conf) -> large (high conf)
    calls: list[str] = []

    async def multi_hop_call(payload: dict[str, Any]) -> dict[str, Any]:
        calls.append(payload["model"])
        assert payload["stream"] is False
        assert payload["logprobs"] is True
        if payload["model"] == "gemma-4-31b":
            return _completion_payload(
                model="gemma-4-31b", content="belki", logprob=-1.2, tokens_in=100, tokens_out=10
            )
        if payload["model"] == "qwen3.8-flash-next":
            return _completion_payload(
                model="qwen3.8-flash-next",
                content="sanırım",
                logprob=-0.8,
                tokens_in=100,
                tokens_out=15,
            )
        return _completion_payload(
            model="glm-5.3", content="kesin yanıt", logprob=-0.02, tokens_in=100, tokens_out=25
        )

    res = await engine.execute(
        {"messages": [{"role": "user", "content": "Zor soru"}]}, call_fn=multi_hop_call
    )
    assert calls == ["gemma-4-31b", "qwen3.8-flash-next", "glm-5.3"]
    assert res.final_tier == "large"
    assert res.escalations == 2
    assert res.total_tokens_in == 300
    assert res.total_tokens_out == 50
    expected_cost = sum(a.cost_usd for a in res.attempts)
    assert res.total_cost_usd == pytest.approx(expected_cost)
    assert res.total_cost_usd > res.attempts[-1].cost_usd

    # Budget ceiling prevents escalation from small -> medium (keeps valid small attempt).
    capped_engine = CascadeEngine(
        tier_models=models,
        config=CascadeConfig(
            enabled=True, confidence_threshold=0.90, max_request_budget_usd=0.0005
        ),
    )

    async def small_low_conf(payload: dict[str, Any]) -> dict[str, Any]:
        return _completion_payload(
            model=payload["model"],
            content="ucuz yanıt",
            logprob=-1.0,
            tokens_in=500,
            tokens_out=200,
        )

    capped_res = await capped_engine.execute({"messages": []}, call_fn=small_low_conf)
    assert capped_res.final_tier == "small"
    assert capped_res.budget_capped is True
    assert len(capped_res.attempts) == 1

    # Invalid tool_calls triggers escalation even with high logprobs; recovers at medium.
    tools = [
        {
            "type": "function",
            "function": {
                "name": "ping",
                "parameters": {
                    "type": "object",
                    "properties": {"id": {"type": "integer"}},
                    "required": ["id"],
                },
            },
        }
    ]

    async def tool_recover(payload: dict[str, Any]) -> dict[str, Any]:
        if payload["model"] == "gemma-4-31b":
            return _completion_payload(
                model="gemma-4-31b",
                logprob=-0.01,
                tool_calls=[
                    {"id": "1", "type": "function", "function": {"name": "ping", "arguments": "{}"}}
                ],
            )
        return _completion_payload(
            model="qwen3.8-flash-next",
            logprob=-0.01,
            tool_calls=[
                {
                    "id": "2",
                    "type": "function",
                    "function": {"name": "ping", "arguments": '{"id": 7}'},
                }
            ],
        )

    tool_res = await engine.execute({"messages": [], "tools": tools}, call_fn=tool_recover)
    assert tool_res.final_tier == "medium"
    assert tool_res.attempts[0].tool_valid is False

    # If every tier returns invalid tool_calls, raise InvalidToolCallsError (never leaked).
    async def always_bad_tool(payload: dict[str, Any]) -> dict[str, Any]:
        return _completion_payload(
            model=payload["model"],
            tool_calls=[
                {"id": "x", "type": "function", "function": {"name": "ping", "arguments": "{}"}}
            ],
        )

    with pytest.raises(InvalidToolCallsError) as exc_info:
        await engine.execute({"messages": [], "tools": tools}, call_fn=always_bad_tool)
    assert exc_info.value.status_code == 502
    assert exc_info.value.code == "invalid_tool_calls"
    assert len(exc_info.value.attempts) == 3

    sse_bytes = buffered_completion_to_sse_chunks(tool_res.response_json)
    assert sse_bytes[-1] == b"data: [DONE]\n\n"
    first_evt = json.loads(sse_bytes[0].decode().removeprefix("data: ").strip())
    assert first_evt["choices"][0]["delta"]["tool_calls"][0]["function"]["name"] == "ping"


async def test_gateway_cascade_adr007_buffered_sse_and_invalid_tool_rejection(
    tmp_path: Path,
) -> None:
    """Gateway buffers cascade SSE cleanly (no small leaks) and rejects invalid tools."""
    upstream_models_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        upstream_models_seen.append(body["model"])
        assert (
            body["stream"] is False
        )  # ADR-007 buffered upstream even when client asked stream=True
        if body["model"] == "gemma-4-31b":
            return httpx.Response(
                200,
                json=_completion_payload(
                    model="gemma-4-31b",
                    content="KÜÇÜK MODEL SIZMAMALI",
                    logprob=-1.6,
                    tokens_in=80,
                    tokens_out=15,
                ),
            )
        return httpx.Response(
            200,
            json=_completion_payload(
                model="qwen3.8-flash-next",
                content="DOĞRU ORTA YANIT",
                logprob=-0.02,
                tokens_in=80,
                tokens_out=25,
            ),
        )

    telemetry_path = tmp_path / "tel.jsonl"
    models = [
        ModelInfo(
            id=m.id,
            tier=m.tier,
            revision=m.revision,
            price_per_1m_in_usd=m.price_per_1m_in_usd,
            price_per_1m_out_usd=m.price_per_1m_out_usd,
        )
        for m in _tier_models().values()
    ]
    cfg = GatewayRuntimeConfig(
        telemetry_path=telemetry_path,
        api_keys=[ApiKeyPolicy(key="sk-test", tenant="t1", daily_budget_usd=5.0)],
        models=models,
        upstream_api_key=SecretStr("up"),
        cascade=CascadeConfig(enabled=True, confidence_threshold=0.75, max_escalations=2),
    )
    app = create_app(
        config=cfg,
        upstream_client=UpstreamClient(
            base_url="https://mock.upstream/v1",
            transport=httpx.MockTransport(handler),
        ),
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://gateway"
    ) as client:
        resp = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-test", "X-Agent-Step": "summarize"},
            json={
                "model": "gemma-4-31b",
                "messages": [{"role": "user", "content": "Merhaba"}],
                "stream": True,
            },
        )
    assert resp.status_code == 200
    assert upstream_models_seen == ["gemma-4-31b", "qwen3.8-flash-next"]
    assert "DOĞRU ORTA YANIT" in resp.text
    assert "KÜÇÜK MODEL SIZMAMALI" not in resp.text
    assert resp.text.strip().endswith("data: [DONE]")

    lines = [json.loads(line) for line in telemetry_path.read_text("utf-8").splitlines()]
    assert len(lines) == 1
    assert lines[0]["tier"] == "medium"
    assert lines[0]["tokens_in"] == 160
    assert lines[0]["tokens_out"] == 40
    assert lines[0]["route_decision"] == "cascade:medium:hops=1:summarize"

    # Now test invalid tool_calls across ALL tiers -> 502 error for stream=False and stream=True.
    def bad_tools_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json=_completion_payload(
                model=body["model"],
                content=None,
                tool_calls=[
                    {
                        "id": "c",
                        "type": "function",
                        "function": {"name": "kayit", "arguments": "{}"},
                    }
                ],
            ),
        )

    bad_tel = tmp_path / "bad_tel.jsonl"
    bad_app = create_app(
        config=cfg.model_copy(update={"telemetry_path": bad_tel}),
        upstream_client=UpstreamClient(
            base_url="https://mock.upstream/v1",
            transport=httpx.MockTransport(bad_tools_handler),
        ),
    )
    tools = [
        {
            "type": "function",
            "function": {
                "name": "kayit",
                "parameters": {
                    "type": "object",
                    "properties": {"kod": {"type": "string"}},
                    "required": ["kod"],
                },
            },
        }
    ]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=bad_app), base_url="http://gateway"
    ) as client:
        for stream_flag in (False, True):
            r_bad = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer sk-test"},
                json={
                    "model": "gemma-4-31b",
                    "messages": [{"role": "user", "content": "kayıt aç"}],
                    "tools": tools,
                    "stream": stream_flag,
                },
            )
            assert r_bad.status_code == 502
            assert r_bad.json()["error"]["code"] == "invalid_tool_calls"

    bad_lines = [json.loads(line) for line in bad_tel.read_text("utf-8").splitlines()]
    assert len(bad_lines) == 2
    assert all(rec["error"] == "invalid_tool_calls" and rec["cost"]["usd"] > 0 for rec in bad_lines)


async def test_gateway_s4_concurrent_budget_reservation_blocks_overrun(tmp_path: Path) -> None:
    """In-flight S4 reservation prevents two concurrent calls from overspending budget."""
    policy = ApiKeyPolicy(key="sk-tight", tenant="t1", rpm_limit=60, daily_budget_usd=0.01)
    guard = AuthAndQuotaGuard([policy])
    r1 = guard.reserve_budget(policy, 0.008)
    assert guard.remaining_budget_usd(policy) == pytest.approx(0.002)
    with pytest.raises(Exception, match="insufficient"):
        guard.reserve_budget(policy, 0.008)
    guard.settle_reservation(policy, r1, 0.001)
    assert guard.remaining_budget_usd(policy) == pytest.approx(0.009)
    # Full remaining allows another 0.008 reservation.
    r2 = guard.reserve_budget(policy, 0.008)
    guard.settle_reservation(policy, r2, 0.008)
    assert guard.remaining_budget_usd(policy) == pytest.approx(0.001)

    # Concurrent HTTP test: req1 sleeps on upstream while req2 hits 429 daily_budget_exceeded.
    entered_upstream = asyncio.Event()
    release_upstream = asyncio.Event()
    upstream_hits = 0

    class BlockingUpstreamClient(UpstreamClient):
        async def chat_completion(self, payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal upstream_hits
            upstream_hits += 1
            entered_upstream.set()
            await release_upstream.wait()
            return _completion_payload(
                model=payload["model"], content="tamam", logprob=-0.01, tokens_in=50, tokens_out=10
            )

    models = [
        ModelInfo(
            id=m.id,
            tier=m.tier,
            revision=m.revision,
            price_per_1m_in_usd=m.price_per_1m_in_usd,
            price_per_1m_out_usd=m.price_per_1m_out_usd,
        )
        for m in _tier_models().values()
    ]
    cfg = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "s4_tel.jsonl",
        api_keys=[ApiKeyPolicy(key="sk-tight", tenant="t1", daily_budget_usd=0.01)],
        models=models,
        upstream_api_key=SecretStr("up"),
        cascade=CascadeConfig(enabled=True, max_request_budget_usd=0.008),
    )
    app = create_app(config=cfg, upstream_client=BlockingUpstreamClient(base_url="https://mock/v1"))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://gateway"
    ) as client:
        req1_task = asyncio.create_task(
            client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer sk-tight"},
                json={"model": "gemma-4-31b", "messages": [{"role": "user", "content": "a"}]},
            )
        )
        await entered_upstream.wait()

        req2 = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-tight"},
            json={"model": "gemma-4-31b", "messages": [{"role": "user", "content": "b"}]},
        )
        assert req2.status_code == 429
        assert req2.json()["error"]["code"] == "daily_budget_exceeded"
        assert upstream_hits == 1  # req2 rejected before upstream!

        release_upstream.set()
        req1 = await req1_task
        assert req1.status_code == 200

        # Reservation settled cleanly -> tiny actual cost leaves budget for req3.
        req3 = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-tight"},
            json={"model": "gemma-4-31b", "messages": [{"role": "user", "content": "c"}]},
        )
        assert req3.status_code == 200
        assert math.isfinite(req3.json()["usage"]["total_tokens"])


async def test_cascade_disconnect_during_hop2_records_hop1_spend_and_tokens(
    tmp_path: Path,
) -> None:
    """Client disconnect on hop 2 preserves hop 1 tokens and settles real spend (ADIM 0a)."""
    hop2_started = asyncio.Event()
    hop2_cancelled = asyncio.Event()
    release_hop2 = asyncio.Event()

    class TwoHopDisconnectUpstream(UpstreamClient):
        async def chat_completion(self, payload: dict[str, Any]) -> dict[str, Any]:
            if payload["model"] == "gemma-4-31b":
                return _completion_payload(
                    model="gemma-4-31b",
                    content="dusuk guven",
                    logprob=-1.5,
                    tokens_in=200,
                    tokens_out=50,
                )
            hop2_started.set()
            try:
                await release_hop2.wait()
            except asyncio.CancelledError:
                hop2_cancelled.set()
                raise
            return _completion_payload(model=payload["model"], content="gec")

    models = [
        ModelInfo(
            id=mid,
            tier=tier,
            revision=f"{mid}@rev",
            price_per_1m_in_usd=100.0,
            price_per_1m_out_usd=200.0,
        )
        for tier, mid in (
            ("small", "gemma-4-31b"),
            ("medium", "qwen3.8-flash-next"),
            ("large", "glm-5.3"),
        )
    ]
    tel_path = tmp_path / "disconnect_cascade_tel.jsonl"
    cfg = GatewayRuntimeConfig(
        telemetry_path=tel_path,
        # Worst chain: 3 x (333 est. input x $100/1M + 50 x $200/1M) = $0.13 (Faz 1.6 estimate).
        api_keys=[ApiKeyPolicy(key="sk-disc", tenant="t1", rpm_limit=60, daily_budget_usd=0.15)],
        models=models,
        upstream_api_key=SecretStr("up"),
        cascade=CascadeConfig(enabled=True, confidence_threshold=0.80, max_escalations=2),
    )
    upstream = TwoHopDisconnectUpstream(base_url="https://mock/v1")
    app = create_app(config=cfg, upstream_client=upstream)

    body_bytes = json.dumps(
        {
            "model": "gemma-4-31b",
            "max_tokens": 50,
            "messages": [{"role": "user", "content": "x" * 600}],
        }
    ).encode("utf-8")
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/chat/completions",
        "raw_path": b"/v1/chat/completions",
        "query_string": b"",
        "headers": [
            (b"authorization", b"Bearer sk-disc"),
            (b"content-type", b"application/json"),
        ],
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    }
    sent_request = False
    sent_messages: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        nonlocal sent_request
        if not sent_request:
            sent_request = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        await hop2_started.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent_messages.append(message)

    try:
        try:
            await asyncio.wait_for(app(scope, receive, send), timeout=1.0)
        finally:
            release_hop2.set()

        assert hop2_cancelled.is_set()
        start_msg = next(m for m in sent_messages if m["type"] == "http.response.start")
        assert start_msg["status"] == 499

        lines = [json.loads(line) for line in tel_path.read_text("utf-8").splitlines()]
        assert len(lines) == 1
        assert lines[0]["error"] == "client_disconnected"
        assert lines[0]["tokens_in"] == 200
        assert lines[0]["tokens_out"] == 50
        # Hop 1 cost: (200/1e6)*100 + (50/1e6)*200 = 0.02 + 0.01 = 0.03 USD
        assert lines[0]["cost"]["usd"] == pytest.approx(0.03)

        # Follow-up request must hit 429 because $0.05 - $0.03 = $0.02 < worst 3-tier chain cost.
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway"
        ) as client:
            follow = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer sk-disc"},
                json={
                    "model": "gemma-4-31b",
                    "max_tokens": 50,
                    "messages": [{"role": "user", "content": "x" * 600}],
                },
            )
        assert follow.status_code == 429
        assert follow.json()["error"]["code"] == "daily_budget_exceeded"
    finally:
        await upstream.aclose()


async def test_s4_n_concurrent_cascades_without_request_cap_never_exceed_daily_budget(
    tmp_path: Path,
) -> None:
    """N concurrent cascades without request cap reserve full chain cost <= B (ADIM 0b)."""
    first_entered = asyncio.Event()
    release_hop1 = asyncio.Event()

    class EscalatingConcurrentUpstream(UpstreamClient):
        async def chat_completion(self, payload: dict[str, Any]) -> dict[str, Any]:
            if payload["model"] == "gemma-4-31b":
                first_entered.set()
                await release_hop1.wait()
                return _completion_payload(
                    model="gemma-4-31b", content="a", logprob=-1.5, tokens_in=500, tokens_out=1000
                )
            if payload["model"] == "qwen3.8-flash-next":
                return _completion_payload(
                    model="qwen3.8-flash-next",
                    content="b",
                    logprob=-1.5,
                    tokens_in=500,
                    tokens_out=1000,
                )
            return _completion_payload(
                model="glm-5.3", content="c", logprob=-0.01, tokens_in=500, tokens_out=1000
            )

    pricing_map = {
        "small": ("gemma-4-31b", 1.0, 2.0),
        "medium": ("qwen3.8-flash-next", 5.0, 10.0),
        "large": ("glm-5.3", 20.0, 40.0),
    }
    models = [
        ModelInfo(
            id=mid,
            tier=tier,
            revision=f"{mid}@rev",
            price_per_1m_in_usd=pin,
            price_per_1m_out_usd=pout,
        )
        for tier, (mid, pin, pout) in pricing_map.items()
    ]
    daily_budget = 0.08
    tel_path = tmp_path / "s4_multi_tel.jsonl"
    cfg = GatewayRuntimeConfig(
        telemetry_path=tel_path,
        api_keys=[
            ApiKeyPolicy(key="sk-multi", tenant="t1", rpm_limit=60, daily_budget_usd=daily_budget)
        ],
        models=models,
        upstream_api_key=SecretStr("up"),
        cascade=CascadeConfig(
            enabled=True,
            confidence_threshold=0.80,
            max_escalations=2,
            max_request_budget_usd=None,
        ),
    )
    upstream = EscalatingConcurrentUpstream(base_url="https://mock/v1")
    app = create_app(config=cfg, upstream_client=upstream)

    long_msg = "x" * 1500
    n_concurrent = 5
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway"
        ) as client:
            tasks = [
                asyncio.create_task(
                    client.post(
                        "/v1/chat/completions",
                        headers={"Authorization": "Bearer sk-multi"},
                        json={
                            "model": "gemma-4-31b",
                            "max_tokens": 1000,
                            "messages": [{"role": "user", "content": long_msg}],
                        },
                    )
                )
                for _ in range(n_concurrent)
            ]
            await first_entered.wait()
            for _ in range(10):
                await asyncio.sleep(0)
            release_hop1.set()
            responses = await asyncio.gather(*tasks)

        ok_resps = [r for r in responses if r.status_code == 200]
        rejected = [r for r in responses if r.status_code == 429]
        assert len(ok_resps) >= 1
        assert len(rejected) >= 1
        assert len(ok_resps) + len(rejected) == n_concurrent

        lines = [json.loads(line) for line in tel_path.read_text("utf-8").splitlines()]
        total_spent = sum(float(rec["cost"]["usd"]) for rec in lines)
        assert total_spent > 0.0
        assert total_spent <= daily_budget
    finally:
        await upstream.aclose()
