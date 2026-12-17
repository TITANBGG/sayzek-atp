"""Offline LangGraph pilot including the OpenAI-compatible response boundary."""

import json
from typing import Any

import pytest

from scripts.t09_pilot import Budget, run_episode, load_tasks, gateway_chat
from sayzek.sim.agent_tools import reference_call


@pytest.mark.parametrize("bad",[False,True])
async def test_graph_without_network(bad: bool) -> None:
    pytest.importorskip("langgraph.graph",reason="Install the optional t09 extra for LangGraph")
    task=load_tasks()[int(bad)]
    spec=task["agent_spec"]
    steps=iter(spec["expected_tool_trace"])
    tiers=[]
    rows=[]
    async def record(row: dict[str,Any]) -> None:
        rows.append(row)
    async def fake(tier: str, payload: dict[str,Any]) -> dict[str,Any]:
        tiers.append(tier)
        assert "expected_tool_trace" not in json.dumps(payload)
        msg:dict[str,Any]={"role":"assistant","content":"UNIQUE_PRIVATE_TEXT"}
        if payload.get("tools"):
            call=reference_call(next(steps),len(tiers))
            if bad:
                call["function"]["arguments"]="broken"
            msg["tool_calls"]=[call]
        return {"choices":[{"message":msg}],"usage":{"prompt_tokens":21,"completion_tokens":3}}
    result=await run_episode(task,"medium","small",fake,record)
    assert tiers==["medium"]+["small"]*(len(rows)-1)
    assert result["score"]==(0 if bad else 100)
    assert rows[0]["step"]=="planning" and rows[1]["step"]=="tool_call"
    assert rows[1]["schema_valid"] is not bad
    assert result["errors"]==int(bad)
    assert len(rows)<=2*len(spec["expected_tool_trace"])
    assert rows[0]["role"]=="planner" and rows[1]["role"]=="executor"
    assert rows[1]["tokens_in"]==21 and rows[1]["tokens_out"]==3
    assert rows[1]["message_roles"][-1]=="user"
    assert len(rows[1]["message_hashes"][-1])==64
    assert "UNIQUE_PRIVATE_TEXT" not in json.dumps(rows)
    if not bad:
        assert rows[-1]["step"]=="observation"
        assert [row["index"] for row in rows]==list(range(1,len(rows)+1))


def test_budget_guard() -> None:
    budget=Budget(200_000)
    budget.reserve({"messages":[],"max_tokens":256})
    budget.account({"prompt_tokens":100,"completion_tokens":50,
                    "prompt_tokens_details":{"cached_tokens":100}})
    assert budget.used==53
    with pytest.raises(ValueError):
        budget.account({})
    with pytest.raises(RuntimeError,match="budget"):
        budget.reserve({"messages":[],"max_tokens":200_000})


async def test_client_uses_loopback_and_stops_on_drift() -> None:
    from openai import AsyncOpenAI
    import httpx
    from sayzek.sim.collect import RevisionDriftError
    from sayzek.gateway.app import load_runtime_config

    def reply(request: httpx.Request) -> httpx.Response:
        assert str(request.url)=="http://127.0.0.1:8000/v1/chat/completions"
        assert json.loads(request.content)["model"]=="qwen3.8-flash-next"
        return httpx.Response(200,json={
            "id":"test","object":"chat.completion","created":0,"model":"qwen3.8-flash-next",
            "choices":[{"message":{"role":"assistant","content":"ok"},"index":0,"finish_reason":"stop"}],
            "usage":{"prompt_tokens":10,"completion_tokens":20,"total_tokens":30,
                     "evren":{"routed_model":"changed"}}})

    config=load_runtime_config()
    budget=Budget(5000)
    async with AsyncOpenAI(api_key="test",base_url="http://127.0.0.1:8000/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(reply))) as client:
        chat=gateway_chat(client,config,budget)
        with pytest.raises(RevisionDriftError):
            await chat("medium",{"messages":[{"role":"user","content":"hi"}],"max_tokens":32})
    assert budget.used==30
