"""Frozen T02 validation benchmark through local ASGI gateways, one for every policy.

`RUNS` lists the registered live runs. Each one is measured once, into its own fixed folder.
"""

import argparse
import asyncio
import hashlib
import json
import logging
import os
import random
import secrets
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, nullcontext
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from scripts.export_finalist import FINALIST, PIN, read_finalist
from scripts.faz1_val_analysis import (
    StoreContext,
    build_parser,
    build_store_context,
    load_embedding_cache,
    load_trainval_items,
)

from sayzek.cache.semantic import CacheConfig
from sayzek.cascade import CascadeConfig
from sayzek.gateway import ApiKeyPolicy, UpstreamClient, create_app
from sayzek.gateway.app import GatewayRuntimeConfig, load_runtime_config
from sayzek.gateway.errors import GatewayError
from sayzek.gateway.routing import AUTO_MODEL, RoutingConfig
from sayzek.sim.b0_b1 import RouteItem, build_effective_request_body, repeat_seed
from sayzek.sim.collect import RevisionDriftError, _pinned_revision, compute_quota_weighted_tokens
from sayzek.sim.splits import connected_component_ids
from sayzek.telemetry import extract_cached_input_tokens, hash_text

type Obj = dict[str, Any]
POLICIES = ("B1", "B3c", "B4")
TIERS = ("small", "medium", "large")
EVREN = "https://evren-llmapi.ssyz.org.tr/v1"
ROUTER = Path("runs/t02-router-20261217/router.json")
MODEL_SHA = "bc13255f59a1db46a229d0a5e57901ea075d16a89edb1df9fe9ad492da34e41b"
# Protocol amendment 2026-12-19: the first live run (runs/t02-online-20261217) stopped on
# large-tier HTTP 503s; the amended run writes to a fresh directory.
ROOT = Path("runs/t02-online-r2-20261219")
TABLES = "runs/rq1-orta-katman-20261225"
LIMIT = 3_000_000
MIN_ERROR_DENOMINATOR = 20
# Capacity responses (HTTP 503/429) are retried inside the same request with bounded waits;
# other failures are never retried. One large-tier call runs at a time across all policies.
CAPACITY_CODES = frozenset({"upstream_overloaded", "upstream_rate_limited"})
CAPACITY_WAIT_S = 15.0
CAPACITY_MAX_WAIT_S = 120.0
CAPACITY_MAX_TOTAL_WAIT_S = 1800.0
TIER_CONCURRENCY = {"large": 1}


@dataclass(frozen=True)
class Run:
    """Pinned inputs, policies and output folder of one live run."""

    root: Path
    router: Path
    router_sha256: str
    questions: int
    policies: tuple[str, ...] = POLICIES
    finalist: Path = FINALIST
    finalist_sha256: str = PIN
    inputs: tuple[str, ...] = ()  # options of `faz1_val_analysis routing`; empty: its defaults


RUNS = {
    "r2": Run(ROOT, ROUTER, MODEL_SHA, 244),
    # Decision 12: the thinking middle tier had never answered through the real gateway.
    "orta-katman": Run(
        root=Path("runs/t02-orta-katman-20261225"),
        router=Path("runs/router-orta-katman-20261225/router.json"),
        router_sha256="fd06df1793badb43b2b3ff893451a10f6d93f1b9262cca7799007e874687cf32",
        questions=239,
        policies=("B3c",),
        finalist=Path(TABLES) / "decisions/finalist.json",
        finalist_sha256="2a4f20d747b78c928556c0ec8c1660b69cf7fbd12b12e3700427a76be375145a",
        inputs=(
            "--data",
            "data/routebench/train_val_1750_v1_draft4_numfix2.jsonl",
            "--split-manifest",
            "data/routebench/split_manifest_v1_draft4_numfix2.json",
            "--release-items-dir",
            f"{TABLES}/inputs/items",
            "--embeddings",
            f"{TABLES}/inputs/embeddings.jsonl",
            "--embedding-manifest",
            f"{TABLES}/inputs/embedding_manifest.json",
            "--config",
            "configs/experiments/routebench-v1-draft4-thinking-middle.yaml",
            "--models",
            "configs/models-thinking-middle.yaml",
        ),
    ),
}


def capacity_delay(attempt: int, retry_after: str | None) -> float:
    """Exponential backoff, raised to a numeric Retry-After hint, capped per wait."""
    delay = min(CAPACITY_MAX_WAIT_S, CAPACITY_WAIT_S * float(2 ** min(attempt, 16)))
    try:
        hint = float(retry_after) if retry_after is not None else 0.0
    except ValueError:
        hint = 0.0
    return min(CAPACITY_MAX_WAIT_S, max(delay, hint))


@dataclass
class RunInput:
    items: list[RouteItem]
    components: dict[str, int]
    embeddings: dict[str, list[float]]
    decisions: dict[str, Any]
    ctx: StoreContext
    router: Path
    models: Path = Path("configs/models.yaml")
    policies: tuple[str, ...] = POLICIES


def load_inputs(run: Run = RUNS["r2"]) -> RunInput:
    """Load only the pinned train/validation release, excluding rubric questions."""
    args = build_parser().parse_args(["routing", "--out-dir", "unused", *run.inputs])
    train, val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    items = [item for item in val if item.scorer_type != "rubric"]
    decisions = read_finalist(run.finalist, run.finalist_sha256)["decisions"]
    if len(items) != run.questions or set(decisions) != {it.item_id for it in items}:
        raise ValueError("Validation membership drift")
    if hashlib.sha256(run.router.read_bytes()).hexdigest() != run.router_sha256:
        raise ValueError("Router drift")
    vectors, _ = load_embedding_cache(args.embeddings, args.embedding_manifest, [*train, *val])
    ctx = build_store_context(args.config, args.models, args.store)
    components = connected_component_ids(val)
    return RunInput(
        items, components, vectors, decisions, ctx, run.router, args.models, run.policies
    )


def canonical(item: RouteItem, tier: str, ctx: StoreContext) -> Obj:
    """Match v1 collector payloads, including tools and the first repeat seed."""
    return build_effective_request_body(
        item=item,
        tier=ctx.tiers[tier],
        sampling_params=ctx.sampling_params,
        tier_sampling_params=ctx.tier_sampling_params.get(tier),
        default_body=ctx.default_body,
        seed=repeat_seed(ctx.base_seed, 0),
        request_logprobs=ctx.request_logprobs,
        top_logprobs=ctx.top_logprobs,
    )


def wire_tier(payload: Obj, ctx: StoreContext) -> str:
    """Name the tier of a wire request; the chat template tells two modes of one model apart."""
    named = [tier for tier, model in ctx.tiers.items() if model.name == payload["model"]]
    if len(named) > 1:
        key = "chat_template_kwargs"
        named = [
            tier
            for tier in named
            if {**ctx.default_body, **(ctx.tier_sampling_params.get(tier) or {})}.get(key)
            == payload.get(key)
        ]
    if len(named) != 1:
        raise RuntimeError("No single tier for the request")
    return named[0]


def request_body(policy: str, item: RouteItem, ctx: StoreContext) -> Obj:
    """Let the gateway set tier-specific fields only after automatic selection."""
    if policy == "B1":
        return canonical(item, "large", ctx)
    body = canonical(item, "small", ctx)
    for key in ("max_tokens", "chat_template_kwargs"):
        body.pop(key)
    if policy == "B3c":
        body["model"] = AUTO_MODEL
    return body


def gateway_config(policy: str, data: RunInput, root: Path) -> GatewayRuntimeConfig:
    """Pin redaction on and cache off regardless of the caller's environment."""
    cfg = load_runtime_config(root / "no-gateway.yaml", data.models)
    cfg.redact_payloads = True
    cfg.cache = CacheConfig(enabled=False)
    cfg.telemetry_path = root / f"{policy}.jsonl"
    cfg.routing = RoutingConfig(enabled=policy == "B3c", router_path=data.router)
    cfg.cascade = CascadeConfig(
        enabled=policy == "B4",
        confidence_threshold=0.60,
        temperatures_by_tier={"small": 0.50, "medium": 0.50},
        collection_defaults=True,
    )
    return cfg


def client_for(
    policy: str, data: RunInput, root: Path, upstream: UpstreamClient
) -> httpx.AsyncClient:
    """Use the same process-local ASGI transport as the immutable collector."""
    key = secrets.token_urlsafe(32)
    cfg = gateway_config(policy, data, root)
    cfg.api_keys = [ApiKeyPolicy(key=key, tenant="t02", rpm_limit=1000, daily_budget_usd=100)]
    app = create_app(cfg, upstream_client=upstream)
    return httpx.AsyncClient(
        base_url="http://127.0.0.1",
        transport=httpx.ASGITransport(app=app),
        headers={"Authorization": "Bearer " + key},
    )


@dataclass
class Budget:
    """One quota ledger for all policies, including probes and in-flight hops."""

    used: float = 0
    reserved: int = 0
    unconfirmed: int = 0
    finished: int = 0
    errors: int = 0
    stop: str | None = None
    capacity_retries: int = 0
    capacity_wait_s: float = 0.0

    def reserve(self, payload: Obj) -> int:
        # UTF-8 bytes plus chat template headroom; no cached token credit in flight.
        amount = (
            len(json.dumps(payload, ensure_ascii=False).encode())
            + 1024
            + int(payload.get("max_tokens", 0))
        )
        if self.used + self.reserved + self.unconfirmed + amount > LIMIT:
            self.stop = self.stop or "budget"
        if self.stop:
            raise RuntimeError(self.stop)
        self.reserved += amount
        return amount

    def finish(self, success: bool) -> None:
        self.finished += 1
        self.errors += int(not success)
        # Judge the >5% rate only once 20 requests have completed (owner decision 2026-12-19).
        if self.finished >= MIN_ERROR_DENOMINATOR and self.errors * 20 > self.finished:
            self.stop = self.stop or "errors"


@dataclass
class Trace:
    """Per-request evidence shared with the gateway's asynchronous child tasks."""

    item: RouteItem | None = None
    hops: list[Obj] = field(default_factory=list)
    cosine: float | None = None


current: ContextVar[Trace] = ContextVar("t02_trace")


class ObservedUpstream(UpstreamClient):
    """Observe actual wire requests and usage without changing submitted payloads."""

    def __init__(
        self,
        data: RunInput,
        budget: Budget,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        key = os.environ["SAYZEK_UPSTREAM_API_KEY"] if transport is None else None
        super().__init__(base_url=EVREN, api_key=key, timeout_s=600, transport=transport)
        self.data = data
        self.budget = budget
        self.embedding_revision: str | None = None
        self.sleep = sleep
        self.limits = {tier: asyncio.Semaphore(n) for tier, n in TIER_CONCURRENCY.items()}

    def _limit(self, tier: str) -> AbstractAsyncContextManager[Any]:
        return self.limits.get(tier) or nullcontext()

    async def _chat_with_capacity_retry(self, payload: Obj, hop: Obj) -> Obj:
        """Retry only capacity responses, never past the total wait or a stopping run."""
        attempt = 0
        waited = 0.0
        while True:
            try:
                return await super().chat_completion(payload)
            except GatewayError as exc:
                if exc.code not in CAPACITY_CODES or self.budget.stop:
                    raise
                delay = capacity_delay(attempt, exc.retry_after)
                if waited + delay > CAPACITY_MAX_TOTAL_WAIT_S:
                    raise
            attempt += 1
            waited += delay
            hop.update(capacity_retries=attempt, capacity_wait_s=waited)
            self.budget.capacity_retries += 1
            self.budget.capacity_wait_s += delay
            await self.sleep(delay)

    async def _observe(self, payload: Obj, *, embed: bool) -> Obj:
        tier = "embedding" if embed else wire_tier(payload, self.data.ctx)
        async with self._limit(tier):
            return await self._observe_call(payload, embed=embed, tier=tier)

    async def _observe_call(self, payload: Obj, *, embed: bool, tier: str) -> Obj:
        trace = current.get(Trace())
        item = trace.item
        if item is not None:
            expected = (
                {"model": "qwen3-embedding-8b", "input": item.prompt}
                if embed
                else canonical(item, tier, self.data.ctx)
            )
            if expected != payload:
                self.budget.stop = "body_mismatch"
                raise RuntimeError("Body mismatch")
        amount = self.budget.reserve(payload)
        hop: Obj = {"tier": tier, "reserved": amount}
        trace.hops.append(hop)
        try:
            body = await (
                super().embeddings(payload)
                if embed
                else self._chat_with_capacity_retry(payload, hop)
            )
            usage = body.get("usage") or {}
            tin = usage.get("prompt_tokens")
            tout = 0 if embed else usage.get("completion_tokens")
            if type(tin) is not int or type(tout) is not int or tin < 0 or tout < 0:
                self.budget.stop = "usage_missing"
                raise RuntimeError("Missing token usage")
            cached = extract_cached_input_tokens(usage)
            weighted = compute_quota_weighted_tokens(tin, tout, cached)
            hop.update(tokens_in=tin, tokens_out=tout, cached=cached, weighted=weighted)
            self.budget.used += weighted
            if self.budget.used >= LIMIT:
                self.budget.stop = "budget"
            if not embed:
                model = self.data.ctx.tiers[tier]
                hop["revision"] = _pinned_revision(model.name, body)
                hop["fingerprint"] = body.get("system_fingerprint")
                if hop["revision"] != model.revision:
                    self.budget.stop = "revision"
                    raise RevisionDriftError("T02 model changed")
            elif item is not None:
                source = (usage.get("evren") or {}).get("routed_model") or body.get("model")
                if source:
                    self.embedding_revision = self.embedding_revision or str(source)
                    hop["revision"] = str(source)
                    if self.embedding_revision != str(source):
                        self.budget.stop = "revision"
                        raise RevisionDriftError("T02 embedding changed")
                vector = np.asarray(body["data"][0]["embedding"], dtype=float)
                reference = np.asarray(self.data.embeddings[item.item_id], dtype=float)
                if (
                    vector.shape == reference.shape
                    and np.isfinite(vector).all()
                    and np.linalg.norm(vector) > 0
                ):
                    trace.cosine = float(
                        np.clip(
                            vector
                            @ reference
                            / (np.linalg.norm(vector) * np.linalg.norm(reference)),
                            -1.0,
                            1.0,
                        )
                    )
            return body
        except GatewayError as exc:
            hop["status"] = exc.status_code
            raise
        except asyncio.CancelledError:
            hop["cancelled"] = True
            raise
        finally:
            self.budget.reserved -= amount
            if "weighted" not in hop:
                self.budget.unconfirmed += amount

    async def chat_completion(self, payload: Obj) -> Obj:
        return await self._observe(payload, embed=False)

    async def embeddings(self, payload: Obj) -> Obj:
        return await self._observe(payload, embed=True)


def save(path: Path, data: Obj) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)


async def measure(
    data: RunInput, root: Path, *, transport: httpx.AsyncBaseTransport | None = None
) -> Obj:
    """Probe once, then run bounded workers with no retries or overwrites."""
    budget = Budget()
    if root.exists():
        raise FileExistsError(root)
    upstream = ObservedUpstream(data, budget, transport=transport)
    root.mkdir(parents=True, exist_ok=False)
    probes = Trace()
    shuffled = list(data.items)
    random.Random(42).shuffle(shuffled)
    summary: Obj = {"probes": probes.hops, "target_per_policy": len(shuffled)}
    try:
        async with AsyncExitStack() as stack:
            clients = {
                p: await stack.enter_async_context(client_for(p, data, root, upstream))
                for p in dict.fromkeys(("B1", *data.policies))  # the probes go through B1
            }
            token = current.set(probes)
            try:
                for model in gateway_config("B1", data, root).models:
                    payload = {
                        "model": model.id,
                        "messages": [{"role": "user", "content": "Merhaba"}],
                        "max_tokens": 1,
                        "temperature": 0,
                    }
                    probe = await clients["B1"].post("/v1/chat/completions", json=payload)
                    if probe.status_code != 200:
                        budget.stop = f"probe_{probe.status_code}"
                        break
            finally:
                current.reset(token)
            if budget.stop is None and len(probes.hops) != len(TIERS):
                budget.stop = "probe_missing"
            file = stack.enter_context(
                (root / "responses.jsonl").open("x", encoding="utf-8", buffering=1)
            )
            lock = asyncio.Lock()

            async def one(policy: str, item: RouteItem) -> None:
                trace = Trace(item)
                key = current.set(trace)
                row: Obj = {
                    "policy": policy,
                    "item_id": item.item_id,
                    "hops": trace.hops,
                    "sha": hash_text("user:" + item.prompt),
                }
                try:
                    response = await clients[policy].post(
                        "/v1/chat/completions", json=request_body(policy, item, data.ctx)
                    )
                    row["status"] = response.status_code
                    if response.status_code == 200:
                        result = response.json()
                        row["message"] = result["choices"][0]["message"]
                        row["tier"] = trace.hops[-1]["tier"]
                        row["cosine"] = trace.cosine
                except Exception as exc:
                    row["failure"] = type(exc).__name__
                    budget.stop = budget.stop or "unexpected_error"
                finally:
                    current.reset(key)
                budget.finish("message" in row)
                async with lock:
                    await asyncio.to_thread(file.write, json.dumps(row, ensure_ascii=False) + "\n")
                    if budget.finished % 20 == 0 or budget.stop:
                        logging.info(
                            "finished=%d errors=%d weighted=%.2f stop=%s",
                            budget.finished,
                            budget.errors,
                            budget.used,
                            budget.stop,
                        )

            async def worker(policy: str, offset: int) -> None:
                for item in shuffled[offset::2]:
                    if budget.stop:
                        return
                    await one(policy, item)

            await asyncio.gather(*(worker(p, i) for p in data.policies for i in (0, 1)))
    except RevisionDriftError:
        budget.stop = "revision"
    finally:
        await upstream.aclose()
        summary.update(asdict(budget))
        summary["weighted_tokens"] = summary.pop("used")
        await asyncio.to_thread(save, root / "summary.json", summary)
    return summary


async def preflight(data: RunInput, root: Path) -> None:
    """Run all gateway paths with cached embeddings and forced three-hop mock responses."""

    def mock(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if "input" in payload:
            item = current.get().item
            assert item is not None
            return httpx.Response(
                200,
                json={
                    "data": [{"embedding": data.embeddings[item.item_id]}],
                    "usage": {"prompt_tokens": 1},
                },
            )
        model = data.ctx.tiers[wire_tier(payload, data.ctx)]
        return httpx.Response(
            200,
            json={
                "model": model.name,
                "choices": [{"message": {"content": "ok"}}],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "evren": {"routed_model": model.revision.split("@")[1]},
                },
            },
        )

    for item in data.items:
        for tier in TIERS:
            body = canonical(item, tier, data.ctx)
            actual = json.loads(data.ctx.record(item, tier, 0).sampling_params_json)
            if actual != {k: v for k, v in body.items() if k not in ("messages", "model")}:
                raise ValueError("Stored parameters differ")
    summary = await measure(data, root, transport=httpx.MockTransport(mock))
    if (
        summary["stop"]
        or summary["errors"]
        or summary["finished"] != len(data.policies) * len(data.items)
    ):
        raise ValueError("Mock gateway preflight failed")
    for line in (root / "responses.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        policy = row["policy"]
        expected = {
            "B1": ["large"],
            "B3c": ["embedding", data.decisions[row["item_id"]][0]],
            "B4": list(TIERS),
        }[policy]
        if [hop["tier"] for hop in row["hops"]] != expected:
            raise ValueError("Gateway path mismatch")
    logging.info("Verified collector bodies and %s for %d items", data.policies, len(data.items))


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", choices=RUNS, default="r2")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()
    run = RUNS[args.run]
    data = await asyncio.to_thread(load_inputs, run)
    if args.live:
        if args.out_dir is not None:
            parser.error("The live directory is fixed")
        summary = await measure(data, run.root)
        logging.info(
            "finished=%d weighted=%.2f stop=%s",
            summary["finished"],
            summary["weighted_tokens"],
            summary["stop"],
        )
    else:
        if not args.out_dir or not args.out_dir.resolve().is_relative_to(Path("runs").resolve()):
            parser.error("Specify a fresh preflight directory under runs")
        await preflight(data, args.out_dir)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
