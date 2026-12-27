"""T09 measurement via LangGraph and the loopback OpenAI-compatible gateway."""

import argparse
import asyncio
import hashlib
import json
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any, TypedDict

import httpx

from sayzek.cascade.tools import validate_tool_calls_against_schema
from sayzek.gateway.app import GatewayRuntimeConfig, load_runtime_config
from sayzek.sim.agent_steps import step_report
from sayzek.sim.agent_tools import Object, ToolEpisode
from sayzek.sim.collect import RevisionDriftError, _pinned_revision, compute_quota_weighted_tokens
from sayzek.telemetry.schema import extract_cached_input_tokens, hash_text

type Chat = Callable[[str, Object], Awaitable[Object]]
type Record = Callable[[Object], Awaitable[None]]
PILOT = Path("data/t09/pilot_tasks_v1.jsonl")
SHA256 = "ed60d1fa0ff2219342c22a61d6b40022b4d6aa7246fc21c54a15f5749fc158fb"
URL = "http://127.0.0.1:8000/v1"
# The pilot was registered with these tiers. Start its gateway with the same file:
# `SAYZEK_GATEWAY_MODELS=configs/models-t09-2026-12-28.yaml`.
MODELS = Path("configs/models-t09-2026-12-28.yaml")


def load_tasks() -> list[Object]:
    """Check frozen bytes before passing any prompt to a model."""
    data = PILOT.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Unexpected T09 SHA-256")
    return [json.loads(line) for line in data.splitlines()]


@dataclass
class Budget:
    """Track actual quota and check conservative headroom before every request."""

    cap: int
    used: float = 0

    def reserve(self, payload: Object) -> None:
        # Full UTF-8 bytes plus chat-template headroom, with no credit for cached inputs.
        size = len(json.dumps(payload, ensure_ascii=False).encode()) + 1024 + payload["max_tokens"]
        if self.used + size > self.cap:
            raise RuntimeError("Insufficient T09 budget")

    def account(self, usage: Object) -> None:
        if not all(
            type(usage.get(k)) is int and usage[k] >= 0
            for k in ("prompt_tokens", "completion_tokens")
        ):
            raise ValueError("Missing token accounting")
        self.used += compute_quota_weighted_tokens(
            usage["prompt_tokens"], usage["completion_tokens"], extract_cached_input_tokens(usage)
        )
        if self.used >= self.cap:
            raise RuntimeError("T09 budget exhausted")


def gateway_chat(client: Any, config: GatewayRuntimeConfig, budget: Budget) -> Chat:
    """Connect LangGraph nodes to AsyncOpenAI and verify the provider revision."""
    models = {model.tier: model for model in config.models}

    async def chat(tier: str, payload: Object) -> Object:
        model = models[tier]
        budget.reserve(payload)
        response = await client.chat.completions.create(model=model.id, stream=False, **payload)
        body: Object = response.model_dump(exclude_none=True)
        budget.account(body.get("usage", {}))
        if _pinned_revision(model.id, body) != model.revision:
            raise RevisionDriftError("T09 model revision drift")
        return body

    return chat


class GraphState(TypedDict):
    """Ephemeral graph state. No checkpoint or external tracing."""

    messages: list[Object]
    stop: bool


async def run_episode(
    task: Object, planner: str, executor: str, chat: Chat, record: Record
) -> Object:
    """Run separate planning and execution nodes with a final tool-free observation."""
    graph = import_module("langgraph.graph")
    spec = task["agent_spec"]
    env = ToolEpisode(spec)
    tools = spec["tools"]
    turn = 0
    limit = 2 * len(env.expected)
    failed = 0

    async def node(state: GraphState, *, planning: bool) -> GraphState:
        nonlocal turn, failed
        turn += 1
        tier = planner if planning else executor
        enabled = not planning and not env.done
        messages = state["messages"]
        payload: Object = {
            "messages": messages,
            "max_tokens": 256,
            "temperature": 0.7,
            "top_p": 0.95,
            "seed": 42000,
        }
        if enabled:
            payload["tools"] = tools
        step, hint = step_report(messages, payload.get("tools"), None)
        response = await chat(tier, payload)
        message = response["choices"][0]["message"]
        usage = response["usage"]
        calls = message.get("tool_calls") or []
        validation = validate_tool_calls_against_schema(
            response, tools if enabled else [], tool_choice="required" if enabled else "none"
        )
        valid = validation.valid and all(
            call.get("type") == "function" and isinstance(call.get("id"), str) and call["id"]
            for call in calls
        )
        if valid and len({c["id"] for c in calls}) != len(calls):
            valid = False
        history = [*messages, {"role": "assistant", "content": message.get("content")}]
        errors = []
        stop = not valid or env.done
        if not valid:
            failed += 1
            errors.append("invalid_tool_calls")
        elif planning:
            history.append(
                {
                    "role": "user",
                    "content": "Planı uygula. Her seferinde yalnızca sıradaki aracı çağır. "
                    "Araçlar kaldırıldığında sonucu kısaca özetle.",
                }
            )
        elif enabled:
            history[-1]["tool_calls"] = calls
            for call in calls:
                result = env.execute(call)
                if "error" in result:
                    errors.append(result["error"])
                history.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )
                if env.exhausted:
                    stop = True
                    if call is not calls[-1]:
                        errors.append("step_limit")
                        failed += 1
                    break
        row = {
            "item_id": task["item_id"],
            "index": turn,
            "role": "planner" if planning else "executor",
            "message_roles": [m["role"] for m in messages],
            "message_hashes": [
                hash_text(json.dumps(m, sort_keys=True, ensure_ascii=False)) for m in messages
            ],
            "tools_present": enabled,
            "tools": [t["function"]["name"] for t in tools] if enabled else [],
            "step": step,
            "hint": hint,
            "tier": tier,
            "schema_valid": valid,
            "tool_count": validation.n_tool_calls,
            "errors": errors,
            "tokens_in": usage["prompt_tokens"],
            "tokens_out": usage["completion_tokens"],
            "cached_tokens_in": extract_cached_input_tokens(usage),
        }
        await record(row)
        return {"messages": history, "stop": stop or turn >= limit}

    async def plan(state: GraphState) -> GraphState:
        return await node(state, planning=True)

    async def execute(state: GraphState) -> GraphState:
        return await node(state, planning=False)

    def next_node(state: GraphState) -> str:
        return str(graph.END) if state["stop"] else "execute"

    workflow = graph.StateGraph(GraphState)
    workflow.add_node("plan", plan)
    workflow.add_node("execute", execute)
    workflow.set_entry_point("plan")
    for name in ("plan", "execute"):
        workflow.add_conditional_edges(name, next_node)
    start = [
        {"role": "system", "content": "Önce kısa bir eylem planı yaz. Araç sonucu uydurma."},
        {"role": "user", "content": task["prompt"]},
    ]
    await workflow.compile().ainvoke(
        {"messages": start, "stop": False}, config={"recursion_limit": limit + 2}
    )
    return {
        "item_id": task["item_id"],
        "score": 0.0 if failed else env.score(),
        "errors": env.errors + failed,
        "calls": turn,
        "completed": env.done,
    }


def _write(path: Path, obj: Object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2)


async def run(args: argparse.Namespace) -> None:
    """Save only structure and usage, including the budget on early termination."""
    if any(
        os.getenv(k, "").lower() not in ("", "false", "0")
        for k in (
            "LANGSMITH_TRACING",
            "LANGCHAIN_TRACING_V2",
            "LANGCHAIN_TRACING",
            "LANGSMITH_TRACING_V2",
        )
    ):
        raise ValueError("Disable external tracing")
    import_module("langgraph.graph")
    sdk = import_module("openai")
    config = load_runtime_config(models_yaml=MODELS)
    if config.cascade.enabled or config.cache.enabled or not config.redact_payloads:
        raise ValueError("Require pass-through and payload redaction")
    key = os.environ["SAYZEK_DEMO_API_KEY"]
    tasks = await asyncio.to_thread(load_tasks)
    if not args.approved_pilot:
        if (args.planner, args.executor) != ("medium", "medium") or args.cap > 200_000:
            raise ValueError("Smoke requires medium/medium and at most 200000 tokens")
        tasks = tasks[:2]
    root: Path = args.out_dir.resolve()
    if not root.is_relative_to(Path("runs").resolve()):
        raise ValueError("Use a fresh directory under runs")
    root.mkdir(parents=True, exist_ok=False)
    budget = Budget(args.cap)
    results: list[Object] = []
    summary: Object = {
        "mode": "pilot" if args.approved_pilot else "smoke",
        "planner": args.planner,
        "executor": args.executor,
        "cap": args.cap,
        "sha256": SHA256,
        "episodes": results,
        "complete": False,
    }
    try:
        async with sdk.AsyncOpenAI(
            api_key=key,
            base_url=URL,
            max_retries=0,
            timeout=90,
            http_client=httpx.AsyncClient(trust_env=False, follow_redirects=False),
        ) as client:
            chat = gateway_chat(client, config, budget)
            with (root / "trace.jsonl").open("x", encoding="utf-8", buffering=1) as file:

                async def record(row: Object) -> None:
                    await asyncio.to_thread(file.write, json.dumps(row, ensure_ascii=False) + "\n")

                for task in tasks:
                    results.append(
                        await run_episode(task, args.planner, args.executor, chat, record)
                    )
            summary["complete"] = True
    finally:
        summary["weighted_tokens"] = budget.used
        await asyncio.to_thread(_write, root / "summary.json", summary)
        logging.info("episodes=%d weighted_tokens=%.2f", len(results), budget.used)


def main() -> int:
    """Default to the two-task smoke. Full pilot requires explicit owner approval."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--planner", choices=["small", "medium", "large"], default="medium")
    parser.add_argument("--executor", choices=["small", "medium", "large"], default="medium")
    parser.add_argument("--cap", type=int, default=200_000)
    parser.add_argument(
        "--approved-pilot",
        action="store_true",
        help="Run 20 tasks only after written owner approval of thresholds",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(run(args))
    except Exception as exc:
        logging.error(
            "T09 stopped: %s (HTTP %s)", type(exc).__name__, getattr(exc, "status_code", None)
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
