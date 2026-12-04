"""FastAPI OpenAI-compatible pass-through gateway application (Phase 0)."""

import asyncio
import codecs
import json
import logging
import math
import os
import time
import uuid
from collections.abc import AsyncIterator, Iterable, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, SecretStr, field_validator

from sayzek.cascade import (
    CascadeConfig,
    CascadeEngine,
    CascadeProgress,
    CascadeResult,
    InvalidToolCallsError,
    buffered_completion_to_sse_chunks,
)
from sayzek.config import (
    GatewaySettings,
    deep_merge_dicts,
    load_yaml_config,
    validate_loopback_host,
)
from sayzek.gateway.auth import ApiKeyPolicy, AuthAndQuotaGuard
from sayzek.gateway.errors import GatewayError, gateway_error_to_response
from sayzek.gateway.upstream import UpstreamClient
from sayzek.telemetry import (
    CostRecord,
    JsonlTelemetryWriter,
    SingleWorkerLock,
    StageTimer,
    TelemetryRecord,
    extract_cached_input_tokens,
    hash_text,
)

logger = logging.getLogger(__name__)


class ModelInfo(BaseModel):
    """Registered model metadata exposed via `/v1/models` and used for cost accounting."""

    id: str
    tier: str = "small"
    revision: str = "TODO(ölçülecek)"
    owned_by: str = "sayzek-atp"
    price_per_1m_in_usd: float = Field(default=0.0, ge=0.0)
    price_per_1m_out_usd: float = Field(default=0.0, ge=0.0)
    extra_body: dict[str, Any] = Field(default_factory=dict)


class GatewayRuntimeConfig(BaseModel):
    """Runtime configuration for the pass-through gateway."""

    host: str = "127.0.0.1"
    port: int = 8000
    redact_payloads: bool = True
    upstream_base_url: str = "http://127.0.0.1:11434/v1"
    upstream_api_key: SecretStr | None = None
    upstream_timeout_s: float = 60.0
    telemetry_path: Path = Path("runs/gateway-telemetry.jsonl")
    api_keys: list[ApiKeyPolicy] = Field(default_factory=list)
    models: list[ModelInfo] = Field(default_factory=list)
    default_body: dict[str, Any] = Field(default_factory=dict)
    cascade: CascadeConfig = Field(default_factory=CascadeConfig)

    @field_validator("host")
    @classmethod
    def _validate_host(cls, value: str) -> str:
        return validate_loopback_host(value)


def load_runtime_config(
    gateway_yaml: Path = Path("configs/gateway.yaml"),
    models_yaml: Path = Path("configs/models.yaml"),
) -> GatewayRuntimeConfig:
    """Build GatewayRuntimeConfig from GatewaySettings and repository YAML configs."""
    settings = GatewaySettings()
    host = settings.gateway_host
    port = settings.gateway_port
    upstream_timeout_s = settings.upstream_timeout_s
    api_keys: list[ApiKeyPolicy] = []
    models: list[ModelInfo] = []
    default_body: dict[str, Any] = {}
    cascade_config = CascadeConfig()
    telemetry_path = Path("runs/gateway-telemetry.jsonl")
    redact_payloads = settings.redact_payloads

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
        if isinstance(gw_cfg.get("cascade"), Mapping):
            cascade_config = CascadeConfig.model_validate(gw_cfg["cascade"])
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
                models.append(
                    ModelInfo(
                        id=str(spec.get("name", tier_name)),
                        tier=str(tier_name),
                        revision=str(spec.get("revision", "TODO(ölçülecek)")),
                        price_per_1m_in_usd=float(spec.get("price_per_1m_in_usd", 0.0)),
                        price_per_1m_out_usd=float(spec.get("price_per_1m_out_usd", 0.0)),
                        extra_body=tier_extra,
                    )
                )

    return GatewayRuntimeConfig(
        host=host,
        port=port,
        redact_payloads=redact_payloads,
        upstream_base_url=settings.upstream_base_url,
        upstream_api_key=settings.upstream_api_key,
        upstream_timeout_s=upstream_timeout_s,
        telemetry_path=telemetry_path,
        api_keys=api_keys,
        models=models,
        default_body=default_body,
        cascade=cascade_config,
    )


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


def create_app(
    config: GatewayRuntimeConfig | None = None,
    upstream_client: UpstreamClient | None = None,
) -> FastAPI:
    """Create the OpenAI-compatible pass-through FastAPI application."""
    runtime = config or load_runtime_config()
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
    )
    model_map: dict[str, ModelInfo] = {m.id: m for m in runtime.models}
    cascade_engine: CascadeEngine | None = None
    if runtime.cascade.enabled:
        tier_models = {m.tier: m for m in runtime.models}
        cascade_engine = CascadeEngine(
            tier_models=tier_models,
            config=runtime.cascade,
            default_body=runtime.default_body,
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        worker_lock.acquire()
        try:
            yield
        finally:
            worker_lock.release()
            if owns_upstream:
                await upstream.aclose()

    fastapi_app = FastAPI(title="SAYZEK-ATP Gateway", version="0.0.1", lifespan=lifespan)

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
                for model in runtime.models
            ],
        }

    @fastapi_app.post("/v1/chat/completions", response_model=None)
    async def chat_completions(
        request: Request,
        authorization: str | None = Header(default=None),
        x_agent_step: str | None = Header(default=None),
    ) -> JSONResponse | StreamingResponse:
        request_id = f"req-{uuid.uuid4().hex[:12]}"
        req_start = time.perf_counter()
        policy = guard.authenticate(authorization)
        guard.check_and_consume_quota(policy)

        try:
            raw_body: Any = await request.json()
        except json.JSONDecodeError as exc:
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
        if model_info is None:
            raise GatewayError(
                status_code=400,
                message=f"Model '{model_id}' is not registered in gateway configuration.",
                error_type="invalid_request_error",
                param="model",
                code="model_not_found",
            )
        prompt_summary = _extract_prompt_summary(messages)
        prompt_sha = hash_text(prompt_summary)
        prompt_text = None if runtime.redact_payloads else prompt_summary
        is_stream = bool(raw_body.get("stream", False))
        route_hint = f"passthrough:{x_agent_step}" if x_agent_step else "passthrough"
        timer = StageTimer()

        if cascade_engine is not None:
            return await _handle_cascade_completion(
                request=request,
                request_id=request_id,
                req_start=req_start,
                policy=policy,
                payload=raw_body,
                requested_model=model_info,
                is_stream=is_stream,
                x_agent_step=x_agent_step,
                prompt_sha=prompt_sha,
                prompt_text=prompt_text,
                timer=timer,
                upstream=upstream,
                guard=guard,
                writer=writer,
                cascade_engine=cascade_engine,
                redact_payloads=runtime.redact_payloads,
            )

        effective_defaults = deep_merge_dicts(runtime.default_body, model_info.extra_body)
        raw_body = apply_default_body(raw_body, effective_defaults)

        if is_stream:
            return await _handle_streaming_completion(
                request=request,
                request_id=request_id,
                req_start=req_start,
                policy=policy,
                payload=_with_stream_usage(raw_body),
                model_info=model_info,
                prompt_sha=prompt_sha,
                prompt_text=prompt_text,
                route_hint=route_hint,
                timer=timer,
                upstream=upstream,
                guard=guard,
                writer=writer,
                redact_payloads=runtime.redact_payloads,
            )

        tokens_in = 0
        tokens_out = 0
        cached_tokens_in = 0
        error_label: str | None = None
        client_cancelled = False
        upstream_task: asyncio.Task[dict[str, Any]] | None = None
        disconnect_task: asyncio.Task[None] | None = None
        try:
            with timer.stage("upstream"):
                upstream_task = asyncio.create_task(upstream.chat_completion(raw_body))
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
            else:
                error_label = "upstream_usage_missing"
            cost_usd = _compute_token_cost(model_info, tokens_in, tokens_out)
            guard.record_spend(policy, cost_usd)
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
            timings = timer.to_stage_timings()
            timings.total = max(timings.total, (time.perf_counter() - req_start) * 1000.0)
            cost_usd = _compute_token_cost(model_info, tokens_in, tokens_out)
            record = TelemetryRecord(
                request_id=request_id,
                tenant=policy.tenant,
                user_hash=hash_text(policy.key),
                route_decision=route_hint,
                tier=model_info.tier if model_info else None,
                model_revision=model_info.revision if model_info else None,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                cached_tokens_in=cached_tokens_in,
                stage_ms=timings,
                cost=CostRecord(usd=cost_usd),
                error=error_label,
                redacted=runtime.redact_payloads,
                prompt_sha256=prompt_sha,
                prompt_text=prompt_text,
            )
            if client_cancelled:
                writer.write_sync(record)
            else:
                await writer.write(record)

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
    timer: StageTimer,
    upstream: UpstreamClient,
    guard: AuthAndQuotaGuard,
    writer: JsonlTelemetryWriter,
    redact_payloads: bool,
) -> StreamingResponse | JSONResponse:
    """Return an SSE StreamingResponse that cancels upstream and avoids partial caching.

    The first upstream chunk is awaited before the response starts, so an upstream error that
    arrives before any byte (e.g. 503/429) keeps its HTTP status and `Retry-After` (Y7).
    """

    def build_record(
        tokens_in: int, tokens_out: int, cached_tokens_in: int, error_label: str | None
    ) -> TelemetryRecord:
        timings = timer.to_stage_timings()
        timings.total = max(timings.total, (time.perf_counter() - req_start) * 1000.0)
        return TelemetryRecord(
            request_id=request_id,
            tenant=policy.tenant,
            user_hash=hash_text(policy.key),
            route_decision=route_hint,
            tier=model_info.tier if model_info else None,
            model_revision=model_info.revision if model_info else None,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cached_tokens_in=cached_tokens_in,
            stage_ms=timings,
            cost=CostRecord(usd=_compute_token_cost(model_info, tokens_in, tokens_out)),
            error=error_label,
            redacted=redact_payloads,
            prompt_sha256=prompt_sha,
            prompt_text=prompt_text,
        )

    stream_iter = upstream.stream_chat_completion(payload)
    try:
        with timer.stage("upstream"):
            first_chunk, disconnected = await _prime_first_chunk(request, stream_iter)
    except GatewayError as exc:
        await writer.write(build_record(0, 0, 0, exc.code or exc.error_type))
        raise
    except asyncio.CancelledError:
        # The request task itself was cancelled (e.g. shutdown): upstream is already cancelled
        # inside the generator; still log exactly one record, synchronously, before re-raising.
        writer.write_sync(build_record(0, 0, 0, "client_disconnected"))
        raise
    if disconnected:
        writer.write_sync(build_record(0, 0, 0, "client_disconnected"))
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

    async def event_stream() -> AsyncIterator[bytes]:
        tokens_in = 0
        tokens_out = 0
        cached_tokens_in = 0
        error_label: str | None = None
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
                    else:
                        try:
                            chunk = await anext(stream_iter)
                        except StopAsyncIteration:
                            break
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
                    if any(_line_is_done(line) for line in lines):
                        saw_done = True
                    yield chunk
                sse_tail += decoder.decode(b"", final=True)
                if sse_tail:
                    usage = _extract_sse_usage([sse_tail])
                    if usage is not None:
                        saw_usage = True
                        tokens_in, tokens_out, cached_tokens_in = usage
                    if _line_is_done(sse_tail):
                        saw_done = True
            if saw_done:
                completed = True
                if not saw_usage:
                    error_label = "upstream_usage_missing"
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
            record = build_record(tokens_in, tokens_out, cached_tokens_in, error_label)
            if completed:
                guard.record_spend(policy, record.cost.usd)
            # Use synchronous append in finally so cancelled/GeneratorExit paths never await.
            writer.write_sync(record)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


def _estimate_untruncated_input_tokens(payload: Mapping[str, Any]) -> int:
    """Estimate conservative input token count directly from untruncated `messages` and `tools`."""
    serialized = json.dumps(payload.get("messages") or [], ensure_ascii=False)
    tools = payload.get("tools")
    if tools:
        serialized += json.dumps(tools, ensure_ascii=False)
    return max(1, math.ceil(len(serialized) / 3.0))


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
) -> JSONResponse | StreamingResponse:
    """Execute buffered cascade (ADR-007), reserve S4 chain budget, and stream if requested."""
    est_in = _estimate_untruncated_input_tokens(payload)
    est_out = int(payload.get("max_tokens") or 256)
    worst_chain_cost = cascade_engine.estimate_worst_chain_cost_usd(
        start_tier=requested_model.tier,
        estimated_input_tokens=est_in,
        max_output_tokens=est_out,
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
        raise GatewayError(
            status_code=exc.status_code,
            message=str(exc),
            error_type=exc.error_type,
            code=exc.code,
        ) from exc
    except GatewayError as exc:
        _sync_from_progress()
        error_label = exc.code or exc.error_type
        raise
    finally:
        guard.settle_reservation(policy, reservation_id, actual_cost)
        timings = timer.to_stage_timings()
        timings.total = max(timings.total, (time.perf_counter() - req_start) * 1000.0)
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
            cost=CostRecord(usd=actual_cost),
            error=error_label,
            redacted=redact_payloads,
            prompt_sha256=prompt_sha,
            prompt_text=prompt_text,
        )
        if client_cancelled:
            writer.write_sync(record)
        else:
            await writer.write(record)


app = create_app()
