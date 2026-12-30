"""FastAPI OpenAI-compatible pass-through gateway application (Phase 0)."""

import asyncio
import codecs
import json
import logging
import os
import re
import sqlite3
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, SecretStr, field_validator
from starlette.types import Receive, Scope, Send

from sayzek.cache.embedder import Embedder, UpstreamEmbedder
from sayzek.cache.semantic import (
    CacheConfig,
    CacheRequest,
    Flight,
    LookupResult,
    SemanticCache,
)
from sayzek.cache.store import VectorStore
from sayzek.cache.verifier import UpstreamVerifier
from sayzek.cascade import (
    CascadeConfig,
    CascadeEngine,
    CascadeProgress,
    CascadeResult,
    InvalidToolCallsError,
    buffered_completion_to_sse_chunks,
)
from sayzek.cascade.engine import output_token_cap
from sayzek.config import (
    GatewaySettings,
    deep_merge_dicts,
    load_yaml_config,
    validate_loopback_host,
)
from sayzek.gateway.auth import ApiKeyPolicy, AuthAndQuotaGuard
from sayzek.gateway.errors import GatewayError, gateway_error_to_response
from sayzek.gateway.routing import AUTO_MODEL, AutomaticRouter, RoutingConfig
from sayzek.gateway.upstream import UpstreamClient
from sayzek.router import DEFAULT_TIER_ORDER, TierCapabilities
from sayzek.telemetry import (
    CostRecord,
    JsonlTelemetryWriter,
    SingleWorkerLock,
    StageTimer,
    StageTimings,
    TelemetryRecord,
    extract_cached_input_tokens,
    hash_text,
)
from sayzek.tokens import estimate_request_input_tokens

logger = logging.getLogger(__name__)


class ModelInfo(BaseModel):
    """Registered model metadata exposed via `/v1/models` and used for cost accounting."""

    id: str
    # Name that the upstream knows, if it differs: two tiers can be one model in two modes.
    upstream_model: str | None = None
    tier: str = "small"
    revision: str = "TODO(ölçülecek)"
    owned_by: str = "sayzek-atp"
    context_window: int = Field(default=8192, gt=0)
    supports_tools: bool = True
    supports_logprobs: bool = True
    supports_structured_output: bool = True
    price_per_1m_in_usd: float = Field(default=0.0, ge=0.0)
    price_per_1m_out_usd: float = Field(default=0.0, ge=0.0)
    extra_body: dict[str, Any] = Field(default_factory=dict)
    max_output_tokens: int | None = Field(default=None, ge=1)


DEFAULT_MAX_REQUEST_BYTES = 4 * 1024 * 1024
"""Body size cap derived from the largest tier context window (ADR-001, AUD-SEC-03).

`glm-5.3` accepts 524,288 tokens; at most 4 characters per token and at most 2 UTF-8 bytes
per Turkish character give ~4 MiB of message text. A larger body cannot be a valid request.
"""

_AGENT_STEP_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TOKEN_LIMIT_FIELDS = ("max_tokens", "max_completion_tokens")


class GatewayRuntimeConfig(BaseModel):
    """Runtime configuration for the pass-through gateway."""

    host: str = "127.0.0.1"
    port: int = 8000
    redact_payloads: bool = True
    upstream_base_url: str = "http://127.0.0.1:11434/v1"
    upstream_api_key: SecretStr | None = None
    upstream_timeout_s: float = 60.0
    upstream_max_connections: int = Field(default=100, ge=1)
    upstream_pool_timeout_s: float | None = Field(default=None, gt=0.0)
    telemetry_path: Path = Path("runs/gateway-telemetry.jsonl")
    api_keys: list[ApiKeyPolicy] = Field(default_factory=list)
    models: list[ModelInfo] = Field(default_factory=list)
    default_body: dict[str, Any] = Field(default_factory=dict)
    cascade: CascadeConfig = Field(default_factory=CascadeConfig)
    routing: RoutingConfig = Field(default_factory=RoutingConfig)
    cache: CacheConfig = Field(default_factory=CacheConfig)
    max_request_bytes: int = Field(default=DEFAULT_MAX_REQUEST_BYTES, ge=1)

    @field_validator("host")
    @classmethod
    def _validate_host(cls, value: str) -> str:
        return validate_loopback_host(value)


def load_runtime_config(
    gateway_yaml: Path = Path("configs/gateway.yaml"),
    models_yaml: Path | None = None,
) -> GatewayRuntimeConfig:
    """Build GatewayRuntimeConfig from GatewaySettings and repository YAML configs."""
    settings = GatewaySettings()
    models_yaml = models_yaml or settings.gateway_models
    host = settings.gateway_host
    port = settings.gateway_port
    upstream_timeout_s = settings.upstream_timeout_s
    api_keys: list[ApiKeyPolicy] = []
    models: list[ModelInfo] = []
    default_body: dict[str, Any] = {}
    cascade_config = CascadeConfig()
    routing_config = RoutingConfig()
    cache_config = CacheConfig()
    telemetry_path = Path("runs/gateway-telemetry.jsonl")
    redact_payloads = settings.redact_payloads
    max_request_bytes = DEFAULT_MAX_REQUEST_BYTES
    upstream_max_connections = 100
    upstream_pool_timeout_s: float | None = None

    if gateway_yaml.exists():
        gw_cfg = load_yaml_config(gateway_yaml)
        if "host" in gw_cfg:
            yaml_host = validate_loopback_host(str(gw_cfg["host"]))
            if "SAYZEK_GATEWAY_HOST" not in os.environ:
                host = yaml_host
        if "port" in gw_cfg and "SAYZEK_GATEWAY_PORT" not in os.environ:
            port = int(gw_cfg["port"])
        if "upstream_timeout_s" in gw_cfg and "SAYZEK_UPSTREAM_TIMEOUT_S" not in os.environ:
            upstream_timeout_s = float(gw_cfg["upstream_timeout_s"])
        if "upstream_max_connections" in gw_cfg:
            upstream_max_connections = int(gw_cfg["upstream_max_connections"])
        if gw_cfg.get("upstream_pool_timeout_s") is not None:
            upstream_pool_timeout_s = float(gw_cfg["upstream_pool_timeout_s"])
        if isinstance(gw_cfg.get("cascade"), Mapping):
            cascade_config = CascadeConfig.model_validate(gw_cfg["cascade"])
        if "routing" in gw_cfg:
            routing_config = RoutingConfig.model_validate(gw_cfg["routing"])
        if isinstance(gw_cfg.get("cache"), Mapping):
            cache_config = CacheConfig.model_validate(gw_cfg["cache"])
        if "max_request_bytes" in gw_cfg:
            max_request_bytes = int(gw_cfg["max_request_bytes"])
        redact_payloads = bool(gw_cfg.get("redact_payloads", redact_payloads))
        telemetry_path = Path(str(gw_cfg.get("telemetry_path", telemetry_path)))
        for entry in gw_cfg.get("api_keys", []):
            if not isinstance(entry, dict):
                continue
            key_env = str(entry.get("key_env", ""))
            resolved_key = os.environ.get(key_env, "") if key_env else ""
            if resolved_key:
                api_keys.append(
                    ApiKeyPolicy(
                        key=resolved_key,
                        tenant=str(entry.get("tenant", "default")),
                        role=str(entry.get("role", "default")),
                        rpm_limit=int(entry.get("rpm_limit", 60)),
                        daily_budget_usd=float(entry.get("daily_budget_usd", 5.0)),
                    )
                )

    if models_yaml.exists():
        models_cfg = load_yaml_config(models_yaml)
        defaults = models_cfg.get("defaults", {})
        extra_body = defaults.get("extra_body", {}) if isinstance(defaults, dict) else {}
        if isinstance(extra_body, dict):
            default_body = {str(k): v for k, v in extra_body.items()}
        tiers = models_cfg.get("tiers", {})
        if isinstance(tiers, dict):
            for tier_name, spec in tiers.items():
                if not isinstance(spec, dict):
                    continue
                tier_extra_raw = spec.get("extra_body")
                tier_extra = (
                    {str(k): v for k, v in tier_extra_raw.items()}
                    if isinstance(tier_extra_raw, Mapping)
                    else {}
                )
                raw_cap = spec.get("max_output_tokens")
                name = str(spec.get("name", tier_name))
                models.append(
                    ModelInfo(
                        id=str(spec.get("id", name)),
                        upstream_model=name,
                        context_window=spec.get("context_window", 8192),
                        supports_tools=spec.get("supports_tools", True),
                        supports_logprobs=spec.get("supports_logprobs", True),
                        supports_structured_output=spec.get("supports_structured_output", True),
                        tier=str(tier_name),
                        revision=str(spec.get("revision", "TODO(ölçülecek)")),
                        price_per_1m_in_usd=float(spec.get("price_per_1m_in_usd", 0.0)),
                        price_per_1m_out_usd=float(spec.get("price_per_1m_out_usd", 0.0)),
                        extra_body=tier_extra,
                        max_output_tokens=int(raw_cap) if raw_cap is not None else None,
                    )
                )

    return GatewayRuntimeConfig(
        host=host,
        port=port,
        redact_payloads=redact_payloads,
        upstream_base_url=settings.upstream_base_url,
        upstream_api_key=settings.upstream_api_key,
        upstream_timeout_s=upstream_timeout_s,
        upstream_max_connections=upstream_max_connections,
        upstream_pool_timeout_s=upstream_pool_timeout_s,
        telemetry_path=telemetry_path,
        api_keys=api_keys,
        models=models,
        default_body=default_body,
        cascade=cascade_config,
        routing=routing_config,
        cache=cache_config,
        max_request_bytes=max_request_bytes,
    )


def _invalid_request(message: str, *, code: str, param: str | None = None) -> GatewayError:
    return GatewayError(
        status_code=400,
        message=message,
        error_type="invalid_request_error",
        param=param,
        code=code,
    )


def _sanitize_agent_step(value: str | None, request_id: str) -> str | None:
    """Return the `X-Agent-Step` hint only if it is a short identifier (AUD-SEC-03).

    The header is a routing hint, so a malformed value is dropped rather than rejected; the
    raw value is never logged (log injection) and never reaches telemetry.
    """
    if value is None:
        return None
    if _AGENT_STEP_RE.fullmatch(value):
        return value
    logger.warning(
        "Ignoring malformed X-Agent-Step header request_id=%s length=%d", request_id, len(value)
    )
    return None


def _validate_token_limits(body: Mapping[str, Any]) -> None:
    """Reject non-integer or non-positive output-token limits with OpenAI 400 (AUD-SEC-01)."""
    for field_name in _TOKEN_LIMIT_FIELDS:
        if field_name not in body or body[field_name] is None:
            continue
        value = body[field_name]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise _invalid_request(
                f"`{field_name}` must be a positive integer.",
                code="invalid_value",
                param=field_name,
            )


async def _read_body_limited(request: Request, limit: int) -> bytes:
    """Read the request body, failing with 413 as soon as it exceeds `limit` bytes."""
    too_large = GatewayError(
        status_code=413,
        message=f"Request body exceeds the {limit}-byte limit.",
        error_type="invalid_request_error",
        code="request_too_large",
    )
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            declared_size = int(declared)
        except ValueError as exc:
            raise _invalid_request(
                "Invalid Content-Length header.", code="invalid_request"
            ) from exc
        if declared_size > limit:
            raise too_large
    received = 0
    parts: list[bytes] = []
    async for part in request.stream():
        received += len(part)
        if received > limit:
            raise too_large
        parts.append(part)
    return b"".join(parts)


def _write_telemetry_sync(writer: JsonlTelemetryWriter, record: TelemetryRecord) -> None:
    """Append telemetry without letting a disk failure change the response (AUD-ENG-02)."""
    try:
        writer.write_sync(record)
    except OSError:
        logger.exception("Telemetry write failed request_id=%s", record.request_id)


async def _write_telemetry(writer: JsonlTelemetryWriter, record: TelemetryRecord) -> None:
    """Async counterpart of `_write_telemetry_sync` (fail-open)."""
    try:
        await writer.write(record)
    except OSError:
        logger.exception("Telemetry write failed request_id=%s", record.request_id)


class _ClosingStreamingResponse(StreamingResponse):
    """StreamingResponse that always runs `on_close`, even if the body is never iterated.

    Starlette does not start the body generator when sending the response head fails (client
    already gone), so the generator's own `finally` cannot be the only cleanup path: without
    this, the S4 reservation and the upstream stream would leak.
    """

    def __init__(
        self,
        content: AsyncIterator[bytes],
        *,
        on_close: Callable[[], Awaitable[None]],
        media_type: str,
        headers: Mapping[str, str],
    ) -> None:
        super().__init__(content, media_type=media_type, headers=headers)
        self._on_close = on_close

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._on_close()


def apply_default_body(payload: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of `payload` with registry defaults added for omitted keys/subkeys."""
    return deep_merge_dicts(defaults, payload)


def _extract_prompt_summary(messages: list[Any]) -> str:
    """Serialize message contents deterministically for hashing or unredacted debug logs."""
    parts: list[str] = []
    for msg in messages:
        if isinstance(msg, dict):
            role = str(msg.get("role", ""))
            content = msg.get("content", "")
            parts.append(f"{role}:{content}")
    return "\n".join(parts)


def _compute_token_cost(
    model_info: ModelInfo | None,
    tokens_in: int,
    tokens_out: int,
) -> float:
    """Compute USD token cost from model registry pricing."""
    if model_info is None:
        return 0.0
    in_cost = (tokens_in / 1_000_000.0) * model_info.price_per_1m_in_usd
    out_cost = (tokens_out / 1_000_000.0) * model_info.price_per_1m_out_usd
    return in_cost + out_cost


def _line_is_done(line: str) -> bool:
    """Return True if an SSE line represents the `[DONE]` terminator."""
    stripped = line.strip()
    return stripped in ("data: [DONE]", "data:[DONE]")


async def _wait_for_disconnect(request: Request) -> None:
    """Suspend until ASGI delivers an `http.disconnect` event."""
    while True:
        message = await request.receive()
        if message.get("type") == "http.disconnect":
            return


def _with_stream_usage(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a streaming payload that always asks upstream for a `usage` event.

    OpenAI-compatible servers (e.g. vLLM) only stream `usage` when
    `stream_options.include_usage` is true; without it a stream cannot be billed (Y8).
    The flag is forced even when a client sets it to false, since billing must not be optional.
    """
    merged = dict(payload)
    options = merged.get("stream_options")
    merged_options = dict(options) if isinstance(options, dict) else {}
    merged_options["include_usage"] = True
    merged["stream_options"] = merged_options
    return merged


async def _prime_first_chunk(
    request: Request, stream_iter: AsyncIterator[bytes]
) -> tuple[bytes | None, bool]:
    """Await the first upstream SSE chunk while watching for a client disconnect (Y7).

    Runs in the caller's task so that upstream errors raised before the first byte surface
    here, before any `200` response header is committed. Returns `(chunk, disconnected)`;
    `chunk` is None when the stream ended empty or the client disconnected first.
    """
    current = asyncio.current_task()
    priming = True
    disconnected = False

    def _on_watcher_done(task: asyncio.Task[None]) -> None:
        nonlocal disconnected
        if task.cancelled():
            return
        if task.exception() is not None or not priming:
            return
        disconnected = True
        if current is not None:
            current.cancel()

    watcher = asyncio.create_task(_wait_for_disconnect(request))
    watcher.add_done_callback(_on_watcher_done)
    try:
        return await anext(stream_iter), False
    except StopAsyncIteration:
        return None, False
    except asyncio.CancelledError:
        if not disconnected:
            raise
        if current is not None:
            current.uncancel()
        await stream_iter.aclose()  # type: ignore[attr-defined]
        return None, True
    finally:
        priming = False
        watcher.remove_done_callback(_on_watcher_done)
        if not watcher.done():
            watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)


def _extract_sse_usage(lines: Iterable[str]) -> tuple[int, int, int] | None:
    """Return the last `usage` object (in, out, cached_in) found in complete SSE data lines.

    Lines must be whole SSE lines: a `usage` event split across upstream byte chunks is only
    visible once the caller has reassembled it on line boundaries (Stage 6 finding Y3).
    """
    found: tuple[int, int, int] | None = None
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("data:"):
            continue
        payload_str = stripped[5:].strip()
        if not payload_str or payload_str == "[DONE]":
            continue
        try:
            parsed = json.loads(payload_str)
        except json.JSONDecodeError:
            continue
        usage = parsed.get("usage") if isinstance(parsed, dict) else None
        if isinstance(usage, dict):
            found = (
                int(usage.get("prompt_tokens", 0)),
                int(usage.get("completion_tokens", 0)),
                extract_cached_input_tokens(usage),
            )
    return found


MODEL_MISMATCH = "upstream_model_mismatch"


def _swapped_revision(registered: str, response_json: Any) -> str | None:
    """Return the revision that really answered when it is not the registered one, else None.

    EVREN answers a withdrawn model name with another model and HTTP 200; only
    `usage.evren.routed_model` tells. Providers that do not report it cannot be checked.
    """
    usage = response_json.get("usage") if isinstance(response_json, dict) else None
    evren = usage.get("evren") if isinstance(usage, dict) else None
    routed = evren.get("routed_model") if isinstance(evren, dict) else None
    name, pinned, _source = registered.partition("@")
    if not pinned or not isinstance(routed, str) or not routed:
        return None
    served = f"{name}@{routed}"
    if served == registered:
        return None
    logger.warning("Upstream model mismatch: registered=%s served=%r", registered, served)
    return served


def _swapped_revision_in_sse(registered: str, lines: Iterable[str]) -> str | None:
    """`_swapped_revision` for whole SSE lines; only the usage event names the model."""
    for line in lines:
        if line.startswith("data:") and "routed_model" in line:
            try:
                parsed = json.loads(line[5:])
            except json.JSONDecodeError:
                continue
            served = _swapped_revision(registered, parsed)
            if served is not None:
                return served
    return None


_TOKEN_DELTA_KEYS = ("content", "reasoning_content", "tool_calls")


def _line_has_token(line: str) -> bool:
    """Return True if a complete SSE data line carries generated output (for TTFT, Y5).

    A chunk counts when any choice's `delta` has non-empty `content`, `reasoning_content` or
    `tool_calls`; a role-only opening chunk does not.
    """
    stripped = line.strip()
    if not stripped.startswith("data:"):
        return False
    try:
        parsed = json.loads(stripped[5:].strip())
    except json.JSONDecodeError:
        return False
    choices = parsed.get("choices") if isinstance(parsed, dict) else None
    if not isinstance(choices, list):
        return False
    for choice in choices:
        delta = choice.get("delta") if isinstance(choice, dict) else None
        if isinstance(delta, dict) and any(delta.get(key) for key in _TOKEN_DELTA_KEYS):
            return True
    return False


_ZERO_USAGE: dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
CACHE_HEADER = "X-Sayzek-Cache"


@dataclass
class _CacheHook:
    """Per-request semantic cache state shared by every dispatch path (Faz 2.2).

    `decision`/`reason` feed telemetry (`cache_decision`, `cache_reason`). After a miss the
    leader offers its final answer for writing (ADR-006 rule 4) and, when written, publishes
    it to single-flight followers.
    """

    cache: SemanticCache | None = None
    request: CacheRequest | None = None
    lookup: LookupResult | None = None
    flight: Flight | None = None
    decision: str | None = None
    reason: str | None = None

    def fill_timings(self, timings: StageTimings) -> None:
        """Copy embedding, search and verification latency into the stage timings."""
        if self.lookup is not None:
            if self.lookup.embed_ms is not None:  # a routed miss has embedded once more
                timings.embed = (timings.embed or 0.0) + self.lookup.embed_ms
            timings.search = self.lookup.search_ms
            timings.verify = self.lookup.verify_ms

    def cost(self, answer_usd: float) -> CostRecord:
        """Return the cost of the request: the answer plus the cache verifier (ADR-011)."""
        verifier_usd = self.lookup.verify_usd if self.lookup is not None else 0.0
        return CostRecord(usd=answer_usd + verifier_usd, verifier_usd=verifier_usd)

    @property
    def verify(self) -> str | None:
        """What the verifier decided, for telemetry."""
        return self.lookup.verify if self.lookup is not None else None

    @property
    def verify_score(self) -> float | None:
        """Log-odds from the verifier, for telemetry."""
        return self.lookup.verify_score if self.lookup is not None else None

    def skip_write(self, why: str) -> None:
        """Record why a missed request's answer is not offered to the cache."""
        if self.decision == "miss":
            self.reason = f"not_written:{why}"

    async def offer(
        self,
        response_json: dict[str, Any],
        *,
        tier: str,
        cascade_accepted: bool,
        request_id: str,
        model_id: str,
        model_revision: str,
    ) -> None:
        """Write a completed answer after a miss; never raises (fail-open)."""
        if self.cache is None or self.request is None or self.lookup is None:
            return
        if self.decision != "miss":
            return
        refusal = await self.cache.offer(
            self.request,
            self.lookup,
            response_json,
            tier=tier,
            cascade_accepted=cascade_accepted,
            request_id=request_id,
            model_id=model_id,
            model_revision=model_revision,
        )
        if refusal is not None:
            self.reason = f"not_written:{refusal}"
            return
        self.reason = "written"
        if self.flight is not None:
            self.flight.publish(response_json)


def _cached_response(
    response_json: dict[str, Any], *, stream: bool
) -> JSONResponse | StreamingResponse:
    """Replay a cached answer with a fresh id and zero usage (no upstream tokens were spent)."""
    replay = dict(response_json)
    replay["id"] = f"chatcmpl-cache-{uuid.uuid4().hex[:12]}"
    replay["usage"] = dict(_ZERO_USAGE)
    headers = {CACHE_HEADER: "hit"}
    if not stream:
        return JSONResponse(status_code=200, content=replay, headers=headers)
    chunks = buffered_completion_to_sse_chunks(replay)

    async def _replay() -> AsyncIterator[bytes]:
        for chunk in chunks:
            yield chunk

    return StreamingResponse(
        _replay(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", **headers},
    )


def _open_cache_store(runtime: GatewayRuntimeConfig) -> VectorStore | None:
    """Open the cache store and run start-up lifecycle purges (ADR-006 L1, L3, L5, L8).

    A failure disables the cache for this process instead of serving entries that should have
    been purged (fail-open: requests still go upstream).
    """
    try:
        store = VectorStore(
            runtime.cache.db_path,
            policy_version=runtime.cache.policy_version,
            max_entries=runtime.cache.max_entries,
        )
    except (OSError, sqlite3.Error):
        logger.exception("Cache store could not be opened; cache disabled")
        return None
    try:
        store.evict_expired()
        store.purge_model_revisions({model.revision for model in runtime.models})
        store.purge_role_changes(
            {(policy.tenant, hash_text(policy.key)): policy.role for policy in runtime.api_keys}
        )
    except sqlite3.Error:
        logger.exception("Cache start-up purge failed; cache disabled")
        store.close()
        return None
    return store


def _routed_revision(runtime: GatewayRuntimeConfig, router_digest: str) -> str:
    """Stand-in for the model revision in the cache scope of `sayzek-auto` requests.

    The tier is unknown at lookup time, so everything that decides which tier answers and how is
    hashed: a new router, tier model or tier setting only causes misses, never an old answer.
    """
    parts = [
        router_digest,
        runtime.routing.fallback_tier,
        runtime.default_body,
        [
            [m.tier, m.id, m.revision, m.upstream_model, m.extra_body, m.max_output_tokens]
            for m in runtime.models
        ],
    ]
    return hash_text(json.dumps(parts, ensure_ascii=False, sort_keys=True))


def create_app(
    config: GatewayRuntimeConfig | None = None,
    upstream_client: UpstreamClient | None = None,
    embedder: Embedder | None = None,
    clock: Callable[[], float] | None = None,
) -> FastAPI:
    """Create the OpenAI-compatible gateway; `embedder` overrides the cache embedding client."""
    now: Callable[[], float] = clock or time.perf_counter
    runtime = config or load_runtime_config()
    by_tier = {m.tier: m for m in runtime.models}
    if runtime.routing.enabled:
        if runtime.cascade.enabled:
            raise ValueError("Routing cannot run with cascade")
        if (
            set(by_tier) != set(DEFAULT_TIER_ORDER)
            or len(runtime.models) != 3
            or len({m.id for m in runtime.models} | {AUTO_MODEL}) != 4
        ):
            raise ValueError("Routing requires distinct models for each tier and a free alias")
    guard = AuthAndQuotaGuard(runtime.api_keys)
    writer = JsonlTelemetryWriter(runtime.telemetry_path)
    worker_lock = SingleWorkerLock(runtime.telemetry_path)
    owns_upstream = upstream_client is None
    upstream = upstream_client or UpstreamClient(
        base_url=runtime.upstream_base_url,
        api_key=(
            runtime.upstream_api_key.get_secret_value()
            if runtime.upstream_api_key is not None
            else None
        ),
        timeout_s=runtime.upstream_timeout_s,
        max_connections=runtime.upstream_max_connections,
        pool_timeout_s=runtime.upstream_pool_timeout_s,
    )
    model_map: dict[str, ModelInfo] = {m.id: m for m in runtime.models}
    if len(model_map) != len(runtime.models):
        raise ValueError("Two tiers share the id of a model; give one of them its own `id`")
    router = None
    if runtime.routing.enabled:
        router = AutomaticRouter(
            runtime.routing,
            {
                m.tier: TierCapabilities.model_validate({**m.model_dump(), "name": m.id})
                for m in runtime.models
            },
            embedder or UpstreamEmbedder(upstream, model="qwen3-embedding-8b"),
        )
    routed_revision = _routed_revision(runtime, router.digest) if router else ""
    cascade_engine: CascadeEngine | None = None
    if runtime.cascade.enabled:
        tier_models = {m.tier: m for m in runtime.models}
        cascade_engine = CascadeEngine(
            tier_models=tier_models,
            config=runtime.cascade,
            default_body=runtime.default_body,
        )
    cache_store: VectorStore | None = None
    semantic_cache: SemanticCache | None = None
    if runtime.cache.enabled:
        cache_store = _open_cache_store(runtime)
        if cache_store is not None:
            semantic_cache = SemanticCache(
                config=runtime.cache,
                store=cache_store,
                embedder=embedder
                or UpstreamEmbedder(upstream, model=runtime.cache.embedding_model),
                verifier=UpstreamVerifier(upstream, runtime.cache.verifier),
            )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        worker_lock.acquire()
        try:
            yield
        finally:
            worker_lock.release()
            if cache_store is not None:
                cache_store.close()
            if owns_upstream:
                await upstream.aclose()

    fastapi_app = FastAPI(title="SAYZEK-ATP Gateway", version="0.0.1", lifespan=lifespan)
    fastapi_app.state.guard = guard

    @fastapi_app.exception_handler(GatewayError)
    async def _handle_gateway_error(_request: Request, exc: GatewayError) -> JSONResponse:
        return gateway_error_to_response(exc)

    @fastapi_app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "redact_payloads": runtime.redact_payloads,
            "models_registered": len(runtime.models),
        }

    @fastapi_app.get("/v1/models")
    async def list_models(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        guard.authenticate(authorization)
        return {
            "object": "list",
            "data": [
                {
                    "id": model.id,
                    "object": "model",
                    "owned_by": model.owned_by,
                }
                for model in (runtime.models + ([ModelInfo(id=AUTO_MODEL)] if router else []))
            ],
        }

    @fastapi_app.post("/v1/chat/completions", response_model=None)
    async def chat_completions(
        request: Request,
        authorization: str | None = Header(default=None),
        x_agent_step: str | None = Header(default=None),
    ) -> JSONResponse | StreamingResponse:
        request_id = f"req-{uuid.uuid4().hex[:12]}"
        req_start = now()
        policy = guard.authenticate(authorization)
        guard.check_and_consume_quota(policy)
        agent_step = _sanitize_agent_step(x_agent_step, request_id)

        body_bytes = await _read_body_limited(request, runtime.max_request_bytes)
        try:
            raw_body: Any = json.loads(body_bytes)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise GatewayError(
                status_code=400,
                message="Request body must be valid JSON.",
                error_type="invalid_request_error",
                code="invalid_json",
            ) from exc

        if not isinstance(raw_body, dict):
            raise GatewayError(
                status_code=400,
                message="Request body must be a JSON object.",
                error_type="invalid_request_error",
                code="invalid_request",
            )

        messages = raw_body.get("messages")
        model_id = raw_body.get("model")
        if not isinstance(messages, list) or not messages or not isinstance(model_id, str):
            raise GatewayError(
                status_code=400,
                message="`model` (string) and non-empty `messages` (list) are required.",
                error_type="invalid_request_error",
                param="messages",
                code="invalid_request",
            )

        model_info = model_map.get(model_id)
        if model_info is None and not (router and model_id == AUTO_MODEL):
            raise GatewayError(
                status_code=400,
                message=f"Model '{model_id}' is not registered in gateway configuration.",
                error_type="invalid_request_error",
                param="model",
                code="model_not_found",
            )
        _validate_token_limits(raw_body)
        prompt_summary = _extract_prompt_summary(messages)
        prompt_sha = hash_text(prompt_summary)
        prompt_text = None if runtime.redact_payloads else prompt_summary
        is_stream = bool(raw_body.get("stream", False))
        route_hint = f"passthrough:{agent_step}" if agent_step else "passthrough"
        timer = StageTimer(clock=now)
        route_scores: dict[str, float] | None = None
        hook = _CacheHook()

        async def _serve_cache_hit(
            response_json: dict[str, Any], *, similarity: float | None
        ) -> JSONResponse | StreamingResponse:
            timings = timer.to_stage_timings()
            hook.fill_timings(timings)
            timings.total = max(timings.total, (now() - req_start) * 1000.0)
            await _write_telemetry(
                writer,
                TelemetryRecord(
                    request_id=request_id,
                    tenant=policy.tenant,
                    user_hash=hash_text(policy.key),
                    route_decision="cache_hit",
                    scores=None if similarity is None else {"cache_similarity": similarity},
                    stage_ms=timings,
                    cost=hook.cost(0.0),
                    cache_decision=hook.decision,
                    cache_reason=hook.reason,
                    cache_verify=hook.verify,
                    cache_verify_score=hook.verify_score,
                    redacted=runtime.redact_payloads,
                    prompt_sha256=prompt_sha,
                    prompt_text=prompt_text,
                ),
            )
            return _cached_response(response_json, stream=is_stream)

        async def _dispatch(payload: dict[str, Any]) -> JSONResponse | StreamingResponse:
            nonlocal model_info, route_hint, route_scores
            if model_info is None:  # `sayzek-auto`: route only what the cache did not answer
                assert router is not None
                tier, route_hint, route_scores = await router.select(payload, timer, agent_step)
                model_info = by_tier[tier]
                payload = {**payload, "model": model_info.id}
                if (
                    not any(payload.get(k) for k in _TOKEN_LIMIT_FIELDS)
                    and model_info.max_output_tokens
                ):
                    payload["max_tokens"] = model_info.max_output_tokens
            if cascade_engine is not None:
                return await _handle_cascade_completion(
                    request=request,
                    request_id=request_id,
                    req_start=req_start,
                    policy=policy,
                    payload=payload,
                    requested_model=model_info,
                    is_stream=is_stream,
                    x_agent_step=agent_step,
                    prompt_sha=prompt_sha,
                    prompt_text=prompt_text,
                    timer=timer,
                    upstream=upstream,
                    guard=guard,
                    writer=writer,
                    cascade_engine=cascade_engine,
                    redact_payloads=runtime.redact_payloads,
                    hook=hook,
                    clock=now,
                )

            effective_defaults = deep_merge_dicts(runtime.default_body, model_info.extra_body)
            payload = apply_default_body(payload, effective_defaults)
            payload["model"] = model_info.upstream_model or model_info.id

            # S4 (AUD-SEC-02): reserve the worst-case cost before dispatch so concurrent requests
            # cannot jointly exceed the daily budget; settled exactly once with the charged amount.
            reserve_usd = _compute_token_cost(
                model_info,
                _estimate_untruncated_input_tokens(payload),
                output_token_cap(payload, model_info),
            )
            reservation_id = guard.reserve_budget(policy, reserve_usd)

            if is_stream:
                return await _handle_streaming_completion(
                    request=request,
                    request_id=request_id,
                    req_start=req_start,
                    policy=policy,
                    payload=_with_stream_usage(payload),
                    model_info=model_info,
                    prompt_sha=prompt_sha,
                    prompt_text=prompt_text,
                    route_hint=route_hint,
                    route_scores=route_scores,
                    timer=timer,
                    upstream=upstream,
                    guard=guard,
                    writer=writer,
                    redact_payloads=runtime.redact_payloads,
                    reservation_id=reservation_id,
                    reserve_usd=reserve_usd,
                    hook=hook,
                    clock=now,
                )

            tokens_in = 0
            tokens_out = 0
            cached_tokens_in = 0
            error_label: str | None = None
            served_revision = model_info.revision
            client_cancelled = False
            charge_usd = 0.0
            upstream_task: asyncio.Task[dict[str, Any]] | None = None
            disconnect_task: asyncio.Task[None] | None = None
            try:
                with timer.stage("upstream"):
                    upstream_task = asyncio.create_task(upstream.chat_completion(payload))
                    disconnect_task = asyncio.create_task(_wait_for_disconnect(request))
                    done, pending = await asyncio.wait(
                        {upstream_task, disconnect_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for pending_task in pending:
                        pending_task.cancel()
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)
                    if disconnect_task in done and upstream_task not in done:
                        client_cancelled = True
                        error_label = "client_disconnected"
                        return JSONResponse(
                            status_code=499,
                            content={
                                "error": {
                                    "message": "Client disconnected before completion.",
                                    "type": "client_closed_request",
                                    "param": None,
                                    "code": "client_disconnected",
                                }
                            },
                        )
                    upstream_json = await upstream_task
                usage = upstream_json.get("usage")
                if isinstance(usage, dict):
                    tokens_in = int(usage.get("prompt_tokens", 0))
                    tokens_out = int(usage.get("completion_tokens", 0))
                    cached_tokens_in = extract_cached_input_tokens(usage)
                    charge_usd = _compute_token_cost(model_info, tokens_in, tokens_out)
                else:
                    # Cost of a delivered answer is unknown: charge the reservation (ADR-007).
                    error_label = "upstream_usage_missing"
                    charge_usd = reserve_usd
                swapped = _swapped_revision(model_info.revision, upstream_json)
                if swapped is not None:
                    error_label, served_revision = MODEL_MISMATCH, swapped
                    hook.skip_write("model_mismatch")
                else:
                    await hook.offer(
                        upstream_json,
                        tier=model_info.tier,
                        cascade_accepted=False,
                        request_id=request_id,
                        model_id=model_info.id,
                        model_revision=model_info.revision,
                    )
                return JSONResponse(status_code=200, content=upstream_json)
            except asyncio.CancelledError:
                client_cancelled = True
                error_label = "client_disconnected"
                for task in (upstream_task, disconnect_task):
                    if task is not None and not task.done():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                raise
            except GatewayError as exc:
                error_label = exc.code or exc.error_type
                raise
            finally:
                guard.settle_reservation(policy, reservation_id, charge_usd)
                timings = timer.to_stage_timings()
                hook.fill_timings(timings)
                timings.total = max(timings.total, (now() - req_start) * 1000.0)
                cost_usd = _compute_token_cost(model_info, tokens_in, tokens_out)
                record = TelemetryRecord(
                    request_id=request_id,
                    tenant=policy.tenant,
                    user_hash=hash_text(policy.key),
                    route_decision=route_hint,
                    scores=route_scores,
                    tier=model_info.tier if model_info else None,
                    model_revision=served_revision,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    cached_tokens_in=cached_tokens_in,
                    stage_ms=timings,
                    cost=hook.cost(cost_usd),
                    cache_decision=hook.decision,
                    cache_reason=hook.reason,
                    cache_verify=hook.verify,
                    cache_verify_score=hook.verify_score,
                    error=error_label,
                    redacted=runtime.redact_payloads,
                    prompt_sha256=prompt_sha,
                    prompt_text=prompt_text,
                )
                if client_cancelled:
                    _write_telemetry_sync(writer, record)
                else:
                    await _write_telemetry(writer, record)

        if semantic_cache is not None:
            hook.cache = semantic_cache
            hook.request = semantic_cache.prepare(
                raw_body,
                tenant=policy.tenant,
                user_hash=hash_text(policy.key),
                role=policy.role,
                model_id=model_id,
                model_revision=model_info.revision if model_info else routed_revision,
            )
            if hook.request.eligible:
                async with semantic_cache.flight(hook.request) as flight:
                    if flight.shared is not None:
                        hook.decision = "shared"
                        return await _serve_cache_hit(flight.shared, similarity=None)
                    hook.lookup = await semantic_cache.lookup(hook.request)
                    guard.record_spend(policy, hook.lookup.verify_usd)
                    hook.decision, hook.reason = hook.lookup.decision, hook.lookup.reason
                    if hook.lookup.entry is not None:
                        hook.reason = f"entry:{hook.lookup.entry.entry_id}"
                        return await _serve_cache_hit(
                            hook.lookup.entry.response_json,
                            similarity=hook.lookup.entry.similarity,
                        )
                    hook.flight = flight
                    return await _dispatch(raw_body)
            hook.decision, hook.reason = "bypass", hook.request.bypass_reason
        return await _dispatch(raw_body)

    return fastapi_app


async def _handle_streaming_completion(
    *,
    request: Request,
    request_id: str,
    req_start: float,
    policy: ApiKeyPolicy,
    payload: dict[str, Any],
    model_info: ModelInfo | None,
    prompt_sha: str,
    prompt_text: str | None,
    route_hint: str,
    route_scores: dict[str, float] | None = None,
    timer: StageTimer,
    upstream: UpstreamClient,
    guard: AuthAndQuotaGuard,
    writer: JsonlTelemetryWriter,
    redact_payloads: bool,
    reservation_id: str,
    reserve_usd: float,
    hook: _CacheHook | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> StreamingResponse | JSONResponse:
    """Return an SSE StreamingResponse that cancels upstream and avoids partial caching.

    The first upstream chunk is awaited before the response starts, so an upstream error that
    arrives before any byte (e.g. 503/429) keeps its HTTP status and `Retry-After` (Y7).
    The S4 reservation is settled exactly once on every path (ADR-007): actual cost when the
    stream reported `usage`, the full reservation when a completed stream did not, and zero when
    the upstream failed or the client disconnected before `usage` arrived.
    """
    hook = hook or _CacheHook()
    settled = False
    record_written = False
    # Y5: time spent awaiting upstream chunks only, and time to the first generated output.
    upstream_wait_ms = 0.0
    ttft_ms: float | None = None
    served_revision = model_info.revision if model_info else None
    # Streamed pass-through answers are not assembled, so they are never written (Faz 2.2).
    hook.skip_write("stream_pass_through")

    def settle(charge_usd: float) -> None:
        nonlocal settled
        if settled:
            return
        settled = True
        guard.settle_reservation(policy, reservation_id, charge_usd)

    def emit(record: TelemetryRecord) -> None:
        nonlocal record_written
        if record_written:
            return
        record_written = True
        _write_telemetry_sync(writer, record)

    def build_record(
        tokens_in: int, tokens_out: int, cached_tokens_in: int, error_label: str | None
    ) -> TelemetryRecord:
        timings = timer.to_stage_timings()
        hook.fill_timings(timings)
        timings.total = max(timings.total, (clock() - req_start) * 1000.0)
        timings.upstream_wait = upstream_wait_ms
        timings.ttft = ttft_ms
        return TelemetryRecord(
            request_id=request_id,
            tenant=policy.tenant,
            user_hash=hash_text(policy.key),
            route_decision=route_hint,
            scores=route_scores,
            tier=model_info.tier if model_info else None,
            model_revision=served_revision,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cached_tokens_in=cached_tokens_in,
            stage_ms=timings,
            cost=hook.cost(_compute_token_cost(model_info, tokens_in, tokens_out)),
            cache_decision=hook.decision,
            cache_reason=hook.reason,
            cache_verify=hook.verify,
            cache_verify_score=hook.verify_score,
            error=error_label,
            redacted=redact_payloads,
            prompt_sha256=prompt_sha,
            prompt_text=prompt_text,
        )

    stream_iter = upstream.stream_chat_completion(payload)
    wait_start = clock()
    try:
        with timer.stage("upstream"):
            first_chunk, disconnected = await _prime_first_chunk(request, stream_iter)
        first_arrival = clock()
        upstream_wait_ms = (first_arrival - wait_start) * 1000.0
    except GatewayError as exc:
        upstream_wait_ms = (clock() - wait_start) * 1000.0
        settle(0.0)
        emit(build_record(0, 0, 0, exc.code or exc.error_type))
        raise
    except asyncio.CancelledError:
        # The request task itself was cancelled (e.g. shutdown): upstream is already cancelled
        # inside the generator; still log exactly one record, synchronously, before re-raising.
        upstream_wait_ms = (clock() - wait_start) * 1000.0
        settle(0.0)
        emit(build_record(0, 0, 0, "client_disconnected"))
        raise
    if disconnected:
        settle(0.0)
        emit(build_record(0, 0, 0, "client_disconnected"))
        return JSONResponse(
            status_code=499,
            content={
                "error": {
                    "message": "Client disconnected before completion.",
                    "type": "client_closed_request",
                    "param": None,
                    "code": "client_disconnected",
                }
            },
        )

    async def event_stream() -> AsyncGenerator[bytes, None]:
        nonlocal upstream_wait_ms, ttft_ms, served_revision
        tokens_in = 0
        tokens_out = 0
        cached_tokens_in = 0
        error_label: str | None = None
        swapped: str | None = None
        completed = False
        saw_done = False
        saw_usage = False
        sse_tail = ""
        decoder = codecs.getincrementaldecoder("utf-8")(errors="ignore")
        pending = first_chunk
        try:
            with timer.stage("upstream"):
                while first_chunk is not None:
                    if pending is not None:
                        chunk, pending = pending, None
                        arrived = first_arrival
                    else:
                        wait_start = clock()
                        try:
                            chunk = await anext(stream_iter)
                        except StopAsyncIteration:
                            break
                        finally:
                            arrived = clock()
                            upstream_wait_ms += (arrived - wait_start) * 1000.0
                    if await request.is_disconnected():
                        error_label = "client_disconnected"
                        await stream_iter.aclose()
                        raise asyncio.CancelledError
                    text = sse_tail + decoder.decode(chunk)
                    lines = text.splitlines(keepends=True)
                    sse_tail = ""
                    if lines and not lines[-1].endswith(("\n", "\r")):
                        sse_tail = lines.pop()
                    usage = _extract_sse_usage(lines)
                    if usage is not None:
                        saw_usage = True
                        tokens_in, tokens_out, cached_tokens_in = usage
                        swapped = _swapped_revision_in_sse(served_revision or "", lines)
                    if any(_line_is_done(line) for line in lines):
                        saw_done = True
                    if ttft_ms is None and any(_line_has_token(line) for line in lines):
                        ttft_ms = (arrived - req_start) * 1000.0
                    yield chunk
                sse_tail += decoder.decode(b"", final=True)
                if sse_tail:
                    usage = _extract_sse_usage([sse_tail])
                    if usage is not None:
                        saw_usage = True
                        tokens_in, tokens_out, cached_tokens_in = usage
                        swapped = _swapped_revision_in_sse(served_revision or "", [sse_tail])
                    if _line_is_done(sse_tail):
                        saw_done = True
            if saw_done:
                completed = True
                if not saw_usage:
                    error_label = "upstream_usage_missing"
                elif swapped is not None:
                    error_label = MODEL_MISMATCH
            else:
                error_label = "upstream_stream_truncated"
                trunc_payload = {
                    "error": {
                        "message": "Upstream stream closed before [DONE].",
                        "type": "bad_gateway_error",
                        "param": None,
                        "code": "upstream_stream_truncated",
                    }
                }
                yield f"data: {json.dumps(trunc_payload)}\n\n".encode()
        except asyncio.CancelledError:
            error_label = error_label or "client_disconnected"
            logger.info("Client disconnected mid-stream request_id=%s", request_id)
            raise
        except GeneratorExit:
            error_label = error_label or "client_disconnected"
            logger.info("Client stream closed early request_id=%s", request_id)
            raise
        except GatewayError as exc:
            error_label = exc.code or exc.error_type
            err_payload = {
                "error": {
                    "message": exc.message,
                    "type": exc.error_type,
                    "param": exc.param,
                    "code": exc.code,
                }
            }
            yield f"data: {json.dumps(err_payload)}\n\n".encode()
        finally:
            if not completed and error_label is None:
                error_label = "client_disconnected"
            served_revision = swapped or served_revision
            record = build_record(tokens_in, tokens_out, cached_tokens_in, error_label)
            if saw_usage:
                settle(_compute_token_cost(model_info, tokens_in, tokens_out))
            elif completed:
                settle(reserve_usd)
            else:
                settle(0.0)
            # Use synchronous append in finally so cancelled/GeneratorExit paths never await.
            emit(record)

    body = event_stream()

    async def on_close() -> None:
        # Close the body generator first so a generator suspended at `yield` runs its own
        # `finally` (with the real usage) before the fallback below; no-op if never started.
        try:
            await body.aclose()
        except RuntimeError:
            logger.warning("SSE body generator still running at close request_id=%s", request_id)
        # Fallback when Starlette never started `event_stream` (client gone before the body).
        settle(0.0)
        emit(build_record(0, 0, 0, "client_disconnected"))
        await stream_iter.aclose()

    return _ClosingStreamingResponse(
        body,
        on_close=on_close,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


def _estimate_untruncated_input_tokens(payload: Mapping[str, Any]) -> int:
    """Upper estimate of input tokens for the S4 reservation (Faz 1.6, `sayzek.tokens`)."""
    return estimate_request_input_tokens(payload)


async def _handle_cascade_completion(
    *,
    request: Request,
    request_id: str,
    req_start: float,
    policy: ApiKeyPolicy,
    payload: dict[str, Any],
    requested_model: ModelInfo,
    is_stream: bool,
    x_agent_step: str | None,
    prompt_sha: str,
    prompt_text: str | None,
    timer: StageTimer,
    upstream: UpstreamClient,
    guard: AuthAndQuotaGuard,
    writer: JsonlTelemetryWriter,
    cascade_engine: CascadeEngine,
    redact_payloads: bool,
    hook: _CacheHook | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> JSONResponse | StreamingResponse:
    """Execute buffered cascade (ADR-007), reserve S4 chain budget, and stream if requested."""
    hook = hook or _CacheHook()
    est_in = _estimate_untruncated_input_tokens(payload)
    worst_chain_cost = cascade_engine.estimate_worst_chain_cost_usd(
        start_tier=requested_model.tier,
        estimated_input_tokens=est_in,
        payload=payload,
    )
    if cascade_engine.config.max_request_budget_usd is not None:
        estimated_reserve = cascade_engine.config.max_request_budget_usd
    else:
        estimated_reserve = worst_chain_cost
    reservation_id = guard.reserve_budget(policy, estimated_reserve)

    has_budget_cap = (
        policy.daily_budget_usd > 0.0 or cascade_engine.config.max_request_budget_usd is not None
    )
    engine_cap = estimated_reserve if has_budget_cap else None

    progress = CascadeProgress()
    tokens_in = 0
    tokens_out = 0
    cached_tokens_in = 0
    actual_cost = 0.0
    charge_usd: float | None = None  # None -> charge `actual_cost`
    final_tier = requested_model.tier
    final_revision = requested_model.revision
    route_decision = f"cascade:{x_agent_step}" if x_agent_step else "cascade"
    scores: dict[str, float] | None = None
    error_label: str | None = None
    client_cancelled = False
    cascade_task: asyncio.Task[CascadeResult] | None = None
    disconnect_task: asyncio.Task[None] | None = None

    def _sync_from_progress() -> None:
        nonlocal tokens_in, tokens_out, cached_tokens_in, actual_cost, final_tier, final_revision
        if progress.attempts:
            tokens_in = progress.tokens_in
            tokens_out = progress.tokens_out
            cached_tokens_in = progress.cached_tokens_in
            actual_cost = progress.cost_usd
            if progress.last_tier:
                final_tier = progress.last_tier
            if progress.last_revision:
                final_revision = progress.last_revision

    try:
        with timer.stage("upstream"):
            cascade_task = asyncio.create_task(
                cascade_engine.execute(
                    payload,
                    call_fn=upstream.chat_completion,
                    start_tier=requested_model.tier,
                    remaining_budget_usd=engine_cap,
                    progress=progress,
                )
            )
            disconnect_task = asyncio.create_task(_wait_for_disconnect(request))
            done, pending = await asyncio.wait(
                {cascade_task, disconnect_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for pending_task in pending:
                pending_task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            if disconnect_task in done and cascade_task not in done:
                client_cancelled = True
                error_label = "client_disconnected"
                _sync_from_progress()
                return JSONResponse(
                    status_code=499,
                    content={
                        "error": {
                            "message": "Client disconnected before completion.",
                            "type": "client_closed_request",
                            "param": None,
                            "code": "client_disconnected",
                        }
                    },
                )
            result = await cascade_task

        tokens_in = result.total_tokens_in
        tokens_out = result.total_tokens_out
        cached_tokens_in = result.total_cached_tokens_in
        actual_cost = result.total_cost_usd
        final_tier = result.final_tier
        final_revision = result.final_model_revision
        base_route = f"cascade:{result.final_tier}:hops={result.escalations}"
        route_decision = f"{base_route}:{x_agent_step}" if x_agent_step else base_route
        scores = {
            "confidence": result.final_confidence,
            "escalations": float(result.escalations),
        }
        if result.usage_missing:
            # A hop's cost is unknown (Y8): label telemetry and charge the reservation.
            error_label = "upstream_usage_missing"
            charge_usd = max(actual_cost, estimated_reserve)
        swapped = _swapped_revision(final_revision, result.response_json)
        if swapped is not None:
            error_label, final_revision = MODEL_MISMATCH, swapped
            hook.skip_write("model_mismatch")
        else:
            accepted = result.final_confidence >= cascade_engine.config.confidence_threshold
            await hook.offer(
                result.response_json,
                tier=result.final_tier,
                cascade_accepted=accepted,
                request_id=request_id,
                model_id=result.final_model_id,
                model_revision=result.final_model_revision,
            )

        if is_stream:
            sse_chunks = buffered_completion_to_sse_chunks(result.response_json)

            async def _stream_buffered() -> AsyncIterator[bytes]:
                for chunk in sse_chunks:
                    yield chunk

            return StreamingResponse(
                _stream_buffered(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache"},
            )
        return JSONResponse(status_code=200, content=result.response_json)
    except asyncio.CancelledError:
        client_cancelled = True
        error_label = "client_disconnected"
        for task in (cascade_task, disconnect_task):
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        _sync_from_progress()
        raise
    except InvalidToolCallsError as exc:
        tokens_in = exc.total_tokens_in
        tokens_out = exc.total_tokens_out
        cached_tokens_in = exc.total_cached_tokens_in
        actual_cost = exc.total_cost_usd
        if exc.last_tier:
            final_tier = exc.last_tier
        if exc.last_revision:
            final_revision = exc.last_revision
        error_label = exc.code
        # The detailed reason may quote model output values; keep it in the server log only.
        logger.warning("Invalid tool_calls request_id=%s reason=%r", request_id, str(exc))
        raise GatewayError(
            status_code=exc.status_code,
            message="Upstream model produced invalid tool_calls.",
            error_type=exc.error_type,
            code=exc.code,
        ) from exc
    except GatewayError as exc:
        _sync_from_progress()
        error_label = exc.code or exc.error_type
        raise
    finally:
        guard.settle_reservation(
            policy, reservation_id, actual_cost if charge_usd is None else charge_usd
        )
        timings = timer.to_stage_timings()
        hook.fill_timings(timings)
        timings.total = max(timings.total, (clock() - req_start) * 1000.0)
        record = TelemetryRecord(
            request_id=request_id,
            tenant=policy.tenant,
            user_hash=hash_text(policy.key),
            route_decision=route_decision,
            scores=scores,
            tier=final_tier,
            model_revision=final_revision,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cached_tokens_in=cached_tokens_in,
            stage_ms=timings,
            cost=hook.cost(actual_cost),
            cache_decision=hook.decision,
            cache_reason=hook.reason,
            cache_verify=hook.verify,
            cache_verify_score=hook.verify_score,
            error=error_label,
            redacted=redact_payloads,
            prompt_sha256=prompt_sha,
            prompt_text=prompt_text,
        )
        if client_cancelled:
            _write_telemetry_sync(writer, record)
        else:
            await _write_telemetry(writer, record)


app = create_app()
