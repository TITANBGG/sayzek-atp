"""Collect oracle outputs (tier × item × repeat) from an OpenAI-compatible endpoint.

Outputs are written once into the immutable Parquet store under the same content key the
offline simulator uses, so B0/B1 and the 2/3 oracle rule run later without any model calls.
The revision is pinned per tier from a probe call as ``<model>@<routed source model>`` (EVREN
``usage.evren.routed_model``), falling back to ``system_fingerprint`` for other providers. EVREN
load-balances replicas whose deployment fingerprints differ per request, so fingerprints are
recorded per output and counted, not pinned. A routed-model change aborts the run (Hard Gate 8).
"""

import asyncio
import json
import logging
import os
import secrets
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

from sayzek.config import load_env_file, load_yaml_config
from sayzek.gateway import ApiKeyPolicy, UpstreamClient, create_app
from sayzek.gateway.app import load_runtime_config
from sayzek.manifest import (
    CostSummary,
    ModelEntry,
    build_run_id,
    create_manifest,
    sha256_file,
    write_manifest,
)
from sayzek.sim.b0_b1 import (
    RouteItem,
    TierPricing,
    effective_sampling_params,
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
)
from sayzek.store import ImmutableParquetStore, OutputRecord, compute_output_key

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = frozenset({429, 502, 503, 504})


class RevisionDriftError(RuntimeError):
    """Raised when the upstream model revision changes during a collection run."""


class CollectError(RuntimeError):
    """Raised when an upstream call fails permanently (non-retryable or retries exhausted)."""


class CollectResult(BaseModel):
    """Aggregate outcome of a collection run."""

    revisions: dict[str, str]
    written: int = 0
    skipped: int = 0
    failed: int = 0
    retries: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    credits_charged: float = 0.0
    fingerprints: dict[str, dict[str, int]] = Field(default_factory=dict)
    failures: list[str] = Field(default_factory=list)


def repeat_seed(base_seed: int, repeat_idx: int) -> int:
    """Deterministic per-repeat sampling seed."""
    return base_seed * 1000 + repeat_idx


def _evren_usage(body: dict[str, Any]) -> dict[str, Any]:
    usage = body.get("usage")
    evren = usage.get("evren") if isinstance(usage, dict) else None
    return evren if isinstance(evren, dict) else {}


def _fingerprint(body: dict[str, Any]) -> str | None:
    value = body.get("system_fingerprint")
    return value if isinstance(value, str) and value else None


def _pinned_revision(model_name: str, body: dict[str, Any]) -> str:
    """Stable revision id: routed source model if reported, else system fingerprint."""
    routed = _evren_usage(body).get("routed_model")
    if isinstance(routed, str) and routed:
        return f"{model_name}@{routed}"
    fingerprint = _fingerprint(body)
    if fingerprint is None:
        msg = f"Upstream reported neither routed_model nor system_fingerprint for {model_name!r}."
        raise CollectError(msg)
    return f"{model_name}@{fingerprint}"


def _credits(body: dict[str, Any]) -> float:
    try:
        return float(_evren_usage(body).get("credits_charged_cr", 0.0))
    except (TypeError, ValueError):
        return 0.0


async def _post_with_retry(
    client: httpx.AsyncClient,
    payload: dict[str, Any],
    *,
    max_retries: int,
    sleep: Callable[[float], Awaitable[None]],
    result: CollectResult,
) -> tuple[dict[str, Any], float]:
    """POST a chat completion, retrying transient statuses with capped exponential backoff."""
    attempt = 0
    while True:
        started = time.perf_counter()
        try:
            response = await client.post("/chat/completions", json=payload)
            status = response.status_code
        except httpx.TransportError as exc:
            status = 0
            detail = str(exc)
        latency_ms = (time.perf_counter() - started) * 1000.0
        if status == 200:
            parsed: Any = response.json()
            if not isinstance(parsed, dict):
                msg = "Upstream returned non-object JSON."
                raise CollectError(msg)
            return parsed, latency_ms
        if status != 0:
            detail = response.text[:200]
        if (status in RETRYABLE_STATUS or status == 0) and attempt < max_retries:
            attempt += 1
            result.retries += 1
            await sleep(min(60.0, 2.0**attempt))
            continue
        msg = f"HTTP {status} after {attempt} retries: {detail}"
        raise CollectError(msg)


async def collect_outputs(
    items: list[RouteItem],
    tiers: dict[str, TierPricing],
    store: ImmutableParquetStore,
    *,
    client: httpx.AsyncClient,
    sampling_params: dict[str, Any],
    tier_sampling_params: dict[str, dict[str, Any]] | None = None,
    repeats: int = 3,
    base_seed: int = 42,
    concurrency: int = 8,
    max_retries: int = 6,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> CollectResult:
    """Query every tier `repeats` times per item and write each output once to `store`.

    Per-tier overrides (e.g. thinking for one tier) are part of the store key. Only the final
    answer (`message.content`) is stored; reasoning text is not.
    """
    result = CollectResult(revisions={})
    per_tier = tier_sampling_params or {}

    for tier_name, tier in tiers.items():
        probe = {
            "model": tier.name,
            "messages": [{"role": "user", "content": "Merhaba"}],
            "max_tokens": 1,
            "temperature": 0,
        }
        body, _ = await _post_with_retry(
            client, probe, max_retries=max_retries, sleep=sleep, result=result
        )
        result.revisions[tier_name] = _pinned_revision(tier.name, body)
        result.fingerprints[tier_name] = {}
        result.credits_charged += _credits(body)
        logger.info("Pinned %s revision %s", tier_name, result.revisions[tier_name])

    semaphore = asyncio.Semaphore(concurrency)

    async def run_one(tier_name: str, tier: TierPricing, item: RouteItem, repeat_idx: int) -> None:
        params = effective_sampling_params(sampling_params, item, per_tier.get(tier_name))
        revision = result.revisions[tier_name]
        key = compute_output_key(
            prompt=item.prompt,
            model_revision=revision,
            sampling_params=params,
            repeat_idx=repeat_idx,
        )
        if store.exists(key):
            result.skipped += 1
            return
        payload = {
            "model": tier.name,
            "messages": [{"role": "user", "content": item.prompt}],
            **params,
            "seed": repeat_seed(base_seed, repeat_idx),
        }
        async with semaphore:
            try:
                body, latency_ms = await _post_with_retry(
                    client, payload, max_retries=max_retries, sleep=sleep, result=result
                )
            except CollectError as exc:
                result.failed += 1
                result.failures.append(f"{tier_name}/{item.item_id}/r{repeat_idx}: {exc}")
                logger.warning(
                    "Collect failed %s/%s r%d: %s", tier_name, item.item_id, repeat_idx, exc
                )
                return
        observed = _pinned_revision(tier.name, body)
        if observed != revision:
            msg = f"Revision drift for {tier_name}: pinned {revision}, observed {observed}"
            raise RevisionDriftError(msg)

        fingerprint = _fingerprint(body)
        counts = result.fingerprints[tier_name]
        fp_key = fingerprint or "unknown"
        counts[fp_key] = counts.get(fp_key, 0) + 1
        choices = body.get("choices") or [{}]
        message = choices[0].get("message") or {}
        usage = body.get("usage") or {}
        tokens_in = int(usage.get("prompt_tokens", 0))
        tokens_out = int(usage.get("completion_tokens", 0))
        store.put(
            OutputRecord(
                content_hash=key,
                item_id=item.item_id,
                tier=tier_name,
                model_name=tier.name,
                model_revision=revision,
                sampling_params_json=json.dumps(
                    {**params, "seed": payload["seed"]}, sort_keys=True, ensure_ascii=False
                ),
                repeat_idx=repeat_idx,
                response_text=str(message.get("content") or ""),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                latency_ms=latency_ms,
                upstream_fingerprint=fingerprint,
            )
        )
        result.written += 1
        result.tokens_in += tokens_in
        result.tokens_out += tokens_out
        result.credits_charged += _credits(body)

    tasks = [
        asyncio.create_task(run_one(tier_name, tier, item, repeat_idx))
        for tier_name, tier in tiers.items()
        for item in items
        for repeat_idx in range(repeats)
    ]
    try:
        await asyncio.gather(*tasks)
    except RevisionDriftError:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    return result


def run_collection_from_config(
    config_path: Path,
    *,
    env_file: Path = Path(".env"),
    transport: httpx.AsyncBaseTransport | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Path:
    """Collect oracle outputs for an experiment config through the in-process gateway.

    Upstream URL and key come from the process environment, falling back to `env_file`.
    The key is never written to the manifest, logs or telemetry.
    """
    cfg = load_yaml_config(config_path)
    env = {**load_env_file(env_file), **os.environ}
    base_url = env.get("SAYZEK_UPSTREAM_BASE_URL", "")
    api_key = env.get("SAYZEK_UPSTREAM_API_KEY", "")
    if not base_url or not api_key:
        msg = "SAYZEK_UPSTREAM_BASE_URL and SAYZEK_UPSTREAM_API_KEY must be set (env or .env)."
        raise ValueError(msg)

    data_path = Path(str(cfg["data_path"]))
    models_path = Path(str(cfg["models_config"]))
    store = ImmutableParquetStore(Path(str(cfg["output_store_dir"])))
    runs_dir = Path(str(cfg.get("runs_dir", "runs")))
    seed = int(cfg.get("seed", 42))
    sampling_params, tier_sampling_params = load_sampling_config(cfg, config_path)
    raw_collect = cfg.get("collect") or {}
    collect_cfg = raw_collect if isinstance(raw_collect, dict) else {}
    repeats = int(collect_cfg.get("repeats", 3))
    concurrency = int(collect_cfg.get("concurrency", 8))
    max_retries = int(collect_cfg.get("max_retries", 6))
    timeout_s = float(collect_cfg.get("timeout_s", 300.0))

    items = load_route_items(data_path)
    tiers = load_tier_pricing(models_path)
    started_at = datetime.now(UTC)
    run_dir = runs_dir / f"collect-{build_run_id(started_at, sha256_file(config_path))}"
    run_dir.mkdir(parents=True, exist_ok=True)

    internal_key = f"sk-collector-{secrets.token_urlsafe(16)}"
    gateway_cfg = load_runtime_config(
        gateway_yaml=run_dir / "no-gateway.yaml", models_yaml=models_path
    ).model_copy(
        update={
            "telemetry_path": run_dir / "gateway-telemetry.jsonl",
            "api_keys": [
                ApiKeyPolicy(
                    key=internal_key,
                    tenant="oracle-collector",
                    rpm_limit=1_000_000,
                    daily_budget_usd=1e12,
                )
            ],
        }
    )
    upstream = UpstreamClient(
        base_url=base_url, api_key=api_key, timeout_s=timeout_s, transport=transport
    )
    app = create_app(config=gateway_cfg, upstream_client=upstream)

    async def _run() -> CollectResult:
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://gateway/v1",
                headers={"Authorization": f"Bearer {internal_key}"},
                timeout=timeout_s + 30.0,
            ) as client:
                return await collect_outputs(
                    items,
                    tiers,
                    store,
                    client=client,
                    sampling_params=sampling_params,
                    tier_sampling_params=tier_sampling_params,
                    repeats=repeats,
                    base_seed=seed,
                    concurrency=concurrency,
                    max_retries=max_retries,
                    sleep=sleep,
                )
        finally:
            await upstream.aclose()

    result = asyncio.run(_run())

    (run_dir / "collect_result.json").write_text(
        result.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    manifest = create_manifest(
        config_path=config_path,
        data_version=str(cfg.get("data_version", "unknown")),
        data_path=data_path,
        models=[
            ModelEntry(
                tier=name,
                name=tier.name,
                revision=result.revisions.get(name, tier.revision),
                quantization=tier.quantization,
                server=tier.server,
            )
            for name, tier in tiers.items()
        ],
        prompt_version=str(cfg.get("prompt_version", "v0.1")),
        scorer_version=str(cfg.get("scorer_version", "v0.1")),
        seed=seed,
        server_settings={
            "upstream_base_url": base_url,
            "sampling_params": sampling_params,
            "tier_sampling_params": tier_sampling_params,
            "default_body": gateway_cfg.default_body,
            "repeats": repeats,
            "concurrency": concurrency,
            "max_retries": max_retries,
            "cost_currency": "CR (EVREN credits) stored in cost.usd",
        },
        cost=CostSummary(
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            usd=result.credits_charged,
        ),
        outputs=[str(store.root_dir), "collect_result.json", "gateway-telemetry.jsonl"],
        created_at=started_at,
    )
    write_manifest(manifest, run_dir / "manifest.json")
    logger.info(
        "Collected %d outputs (%d skipped, %d failed) into %s",
        result.written,
        result.skipped,
        result.failed,
        run_dir,
    )
    return run_dir
