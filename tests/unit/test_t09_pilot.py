"""Offline LangGraph pilot including the OpenAI-compatible response boundary."""

import json
from argparse import Namespace
from pathlib import Path
from typing import Any

import pytest
from scripts.t09_pilot import MODELS, Budget, gateway_chat, load_tasks, run, run_episode

from sayzek.sim.agent_tools import reference_call


@pytest.mark.parametrize("bad", [False, True])
async def test_graph_without_network(bad: bool) -> None:
    pytest.importorskip("langgraph.graph", reason="Install the optional t09 extra for LangGraph")
    task = load_tasks()[int(bad)]
    spec = task["agent_spec"]
    steps = iter(spec["expected_tool_trace"])
    tiers = []
    rows = []

    async def record(row: dict[str, Any]) -> None:
        rows.append(row)

    async def fake(tier: str, payload: dict[str, Any]) -> dict[str, Any]:
        tiers.append(tier)
        assert "expected_tool_trace" not in json.dumps(payload)
        msg: dict[str, Any] = {"role": "assistant", "content": "UNIQUE_PRIVATE_TEXT"}
        if payload.get("tools"):
            call = reference_call(next(steps), len(tiers))
            if bad:
                call["function"]["arguments"] = "broken"
            msg["tool_calls"] = [call]
        return {
            "choices": [{"message": msg}],
            "usage": {"prompt_tokens": 21, "completion_tokens": 3},
        }

    result = await run_episode(task, "medium", "small", fake, record)
    assert tiers == ["medium"] + ["small"] * (len(rows) - 1)
    assert result["score"] == (0 if bad else 100)
    assert rows[0]["step"] == "planning" and rows[1]["step"] == "tool_call"
    assert rows[1]["schema_valid"] is not bad
    assert result["errors"] == int(bad)
    assert len(rows) <= 2 * len(spec["expected_tool_trace"])
    assert rows[0]["role"] == "planner" and rows[1]["role"] == "executor"
    assert rows[1]["tokens_in"] == 21 and rows[1]["tokens_out"] == 3
    assert rows[1]["message_roles"][-1] == "user"
    assert len(rows[1]["message_hashes"][-1]) == 64
    assert "UNIQUE_PRIVATE_TEXT" not in json.dumps(rows)
    if not bad:
        assert rows[-1]["step"] == "observation"
        assert [row["index"] for row in rows] == list(range(1, len(rows) + 1))


def test_budget_guard() -> None:
    budget = Budget(200_000)
    budget.reserve({"messages": [], "max_tokens": 256})
    budget.account(
        {
            "prompt_tokens": 100,
            "completion_tokens": 50,
            "prompt_tokens_details": {"cached_tokens": 100},
        }
    )
    assert budget.used == 53
    with pytest.raises(ValueError):
        budget.account({})
    with pytest.raises(RuntimeError, match="budget"):
        budget.reserve({"messages": [], "max_tokens": 200_000})


async def test_wrong_call_then_recovery_cannot_earn_full_trace_credit() -> None:
    """A correct suffix after an unexpected first tool must still score zero."""
    pytest.importorskip("langgraph.graph", reason="Install the optional t09 extra for LangGraph")
    task = load_tasks()[1]
    steps = task["agent_spec"]["expected_tool_trace"]
    sequence = iter([steps[-1], *steps])
    rows: list[dict[str, Any]] = []

    async def record(row: dict[str, Any]) -> None:
        rows.append(row)

    async def fake(tier: str, payload: dict[str, Any]) -> dict[str, Any]:
        msg: dict[str, Any] = {"role": "assistant", "content": "ok"}
        if "tools" in payload:
            if len(rows) == 2:
                assert json.loads(payload["messages"][-1]["content"]) == {
                    "error": "unexpected_call"
                }
            msg["tool_calls"] = [reference_call(next(sequence), len(rows))]
        return {
            "choices": [{"message": msg}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2},
        }

    result = await run_episode(task, "medium", "medium", fake, record)
    assert result["completed"] and result["score"] == 0 and result["errors"] == 1
    assert rows[1]["schema_valid"] and rows[1]["errors"] == ["unexpected_call"]
    assert rows[-1]["step"] == "observation"


async def test_client_uses_loopback_and_stops_on_drift() -> None:
    import httpx
    from openai import AsyncOpenAI

    from sayzek.gateway.app import load_runtime_config
    from sayzek.sim.collect import RevisionDriftError

    def reply(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://127.0.0.1:8000/v1/chat/completions"
        assert json.loads(request.content)["model"] == "qwen3.8-flash-next"
        return httpx.Response(
            200,
            json={
                "id": "test",
                "object": "chat.completion",
                "created": 0,
                "model": "qwen3.8-flash-next",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "ok"},
                        "index": 0,
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 20,
                    "total_tokens": 30,
                    "evren": {"routed_model": "changed"},
                },
            },
        )

    config = load_runtime_config(models_yaml=MODELS)
    budget = Budget(5000)
    async with AsyncOpenAI(
        api_key="test",
        base_url="http://127.0.0.1:8000/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(reply)),
    ) as client:
        chat = gateway_chat(client, config, budget)
        with pytest.raises(RevisionDriftError):
            await chat(
                "medium", {"messages": [{"role": "user", "content": "hi"}], "max_tokens": 32}
            )
    assert budget.used == 30


async def test_smoke_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("langgraph.graph", reason="Install the optional t09 extra for LangGraph")
    import httpx
    import respx
    import scripts.t09_pilot as pilot

    monkeypatch.setattr(pilot, "PILOT", pilot.PILOT.resolve())
    config = pilot.load_runtime_config(models_yaml=MODELS)
    monkeypatch.setattr(pilot, "load_runtime_config", lambda models_yaml: config)
    monkeypatch.setenv("SAYZEK_DEMO_API_KEY", "test-local")
    monkeypatch.chdir(tmp_path)
    root = Path("runs/test")
    args = Namespace(
        approved_pilot=False, cap=200_001, out_dir=root, planner="medium", executor="medium"
    )
    with pytest.raises(ValueError, match="Smoke"):
        await run(args)
    args.cap = 200_000
    body = {
        "id": "test",
        "object": "chat.completion",
        "created": 0,
        "model": "qwen3.8-flash-next",
        "choices": [
            {
                "message": {"role": "assistant", "content": "PRIVATE_TEST_TOKEN"},
                "index": 0,
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": 20,
            "total_tokens": 30,
            "evren": {"routed_model": "qwen/qwen3.8-flash-next"},
        },
    }
    with respx.mock() as network:
        endpoint = network.post(pilot.URL + "/chat/completions").mock(
            return_value=httpx.Response(200, json=body)
        )
        await run(args)
        assert endpoint.call_count == 4
        with pytest.raises(FileExistsError):
            await run(args)
    summary = json.loads((root / "summary.json").read_text("utf-8"))
    assert summary["complete"] and summary["weighted_tokens"] == 120
    assert [r["errors"] for r in summary["episodes"]] == [1, 1]
    assert "PRIVATE_TEST_TOKEN" not in (root / "trace.jsonl").read_text("utf-8")
