"""Buffered cascade engine, budget ceilings, and ADR-007 SSE emitter (Faz 1.5)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel, Field, PositiveFloat

from sayzek.cascade.confidence import extract_logprob_confidence
from sayzek.cascade.tools import validate_tool_calls_against_schema
from sayzek.config import deep_merge_dicts
from sayzek.telemetry import extract_cached_input_tokens


class TierModelLike(Protocol):
    """Structural model registry entry satisfied by `gateway.app.ModelInfo`."""

    @property
    def id(self) -> str: ...

    @property
    def tier(self) -> str: ...

    @property
    def revision(self) -> str: ...

    @property
    def price_per_1m_in_usd(self) -> float: ...

    @property
    def price_per_1m_out_usd(self) -> float: ...


class CascadeTierModel(BaseModel):
    """Concrete tier model entry convenient for standalone engine instantiation and tests."""

    id: str
    tier: str
    revision: str = "unknown"
    price_per_1m_in_usd: float = Field(default=0.0, ge=0.0)
    price_per_1m_out_usd: float = Field(default=0.0, ge=0.0)
    extra_body: dict[str, Any] = Field(default_factory=dict)


class CascadeConfig(BaseModel):
    """Configuration for bounded buffered cascading (ADR-007, max 2 hops)."""

    enabled: bool = False
    tier_order: list[str] = Field(default_factory=lambda: ["small", "medium", "large"])
    max_escalations: int = Field(default=2, ge=0, le=2)
    confidence_threshold: float = Field(default=0.70, ge=0.0, le=1.0)
    temperatures_by_tier: dict[str, PositiveFloat] = Field(default_factory=dict)
    collection_defaults: bool = False
    max_request_budget_usd: float | None = Field(default=None, ge=0.0)
    request_logprobs: bool = True
    top_logprobs: int = Field(default=5, ge=1, le=20)
    strict_tool_validation: bool = True
    allow_missing_logprobs: bool = False


class CascadeAttempt(BaseModel):
    """Outcome and token/cost telemetry for one tier attempt inside a cascade."""

    tier: str
    model_id: str
    model_revision: str
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    cached_tokens_in: int = Field(default=0, ge=0)
    cost_usd: float = Field(ge=0.0)
    confidence: float = Field(ge=0.0, le=1.0)
    tool_valid: bool = True
    escalation_reason: str | None = None
    usage_missing: bool = False


@dataclass
class CascadeProgress:
    """Mutable per-request accumulator updated immediately after each completed cascade hop."""

    attempts: list[CascadeAttempt] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    cached_tokens_in: int = 0
    cost_usd: float = 0.0
    last_tier: str | None = None
    last_revision: str | None = None


class CascadeResult(BaseModel):
    """Final accepted completion and cumulative multi-hop metrics across all tries."""

    response_json: dict[str, Any]
    final_tier: str
    final_model_id: str
    final_model_revision: str
    final_confidence: float = Field(ge=0.0, le=1.0)
    escalations: int = Field(ge=0)
    attempts: list[CascadeAttempt]
    total_tokens_in: int = Field(ge=0)
    total_tokens_out: int = Field(ge=0)
    total_cached_tokens_in: int = Field(default=0, ge=0)
    total_cost_usd: float = Field(ge=0.0)
    budget_capped: bool = False

    @property
    def usage_missing(self) -> bool:
        """True when any hop returned no `usage`, so `total_cost_usd` is a lower bound (Y8)."""
        return any(attempt.usage_missing for attempt in self.attempts)


class InvalidToolCallsError(RuntimeError):
    """Raised when every cascade attempt produces invalid `tool_calls` (never leaked)."""

    def __init__(
        self,
        message: str = "Upstream model produced invalid tool_calls across all cascade tiers.",
        *,
        attempts: Sequence[CascadeAttempt] = (),
        total_tokens_in: int = 0,
        total_tokens_out: int = 0,
        total_cached_tokens_in: int = 0,
        total_cost_usd: float = 0.0,
        last_tier: str | None = None,
        last_revision: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = 502
        self.error_type = "bad_gateway_error"
        self.code = "invalid_tool_calls"
        self.attempts = list(attempts)
        self.total_tokens_in = total_tokens_in
        self.total_tokens_out = total_tokens_out
        self.total_cached_tokens_in = total_cached_tokens_in
        self.total_cost_usd = total_cost_usd
        self.last_tier = last_tier
        self.last_revision = last_revision


DEFAULT_OUTPUT_TOKEN_CAP = 256
"""Fallback output cap when neither the request nor the tier sets one (ADR-004 small/medium)."""


def output_token_cap(payload: Mapping[str, Any], model: TierModelLike) -> int:
    """Return the output-token bound used for budget estimates of one hop.

    The client's `max_tokens` / `max_completion_tokens` wins; otherwise the tier's
    `max_output_tokens` from `configs/models.yaml`; otherwise `DEFAULT_OUTPUT_TOKEN_CAP`.
    Non-positive or non-integer values are ignored (the gateway rejects them with 400).
    """
    for key in ("max_tokens", "max_completion_tokens"):
        value = payload.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
            return value
    tier_cap = getattr(model, "max_output_tokens", None)
    if isinstance(tier_cap, int) and not isinstance(tier_cap, bool) and tier_cap >= 1:
        return tier_cap
    return DEFAULT_OUTPUT_TOKEN_CAP


def _attempt_cost_usd(model: TierModelLike, tokens_in: int, tokens_out: int) -> float:
    return (tokens_in / 1_000_000.0) * model.price_per_1m_in_usd + (
        tokens_out / 1_000_000.0
    ) * model.price_per_1m_out_usd


def buffered_completion_to_sse_chunks(response_json: Mapping[str, Any]) -> list[bytes]:
    """Convert an accepted buffered chat completion JSON into OpenAI SSE byte chunks."""
    comp_id = str(response_json.get("id") or f"chatcmpl-{uuid.uuid4().hex[:12]}")
    created = int(response_json.get("created") or 0)
    model_name = str(response_json.get("model") or "sayzek-atp")

    choices = response_json.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices else {}
    message = choice.get("message") if isinstance(choice, Mapping) else {}
    if not isinstance(message, Mapping):
        message = {}
    role = str(message.get("role") or "assistant")
    content = message.get("content")
    tool_calls = message.get("tool_calls")
    finish_reason = choice.get("finish_reason") if isinstance(choice, Mapping) else "stop"

    chunks: list[bytes] = []

    def _emit(payload: Mapping[str, Any]) -> None:
        chunks.append(f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode())

    delta_payload: dict[str, Any] = {"role": role}
    if isinstance(content, str):
        delta_payload["content"] = content
    if isinstance(tool_calls, list) and tool_calls:
        delta_payload["tool_calls"] = [
            {
                "index": idx,
                "id": tc.get("id"),
                "type": tc.get("type", "function"),
                "function": tc.get("function"),
            }
            for idx, tc in enumerate(tool_calls)
            if isinstance(tc, Mapping)
        ]

    _emit(
        {
            "id": comp_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model_name,
            "choices": [{"index": 0, "delta": delta_payload, "finish_reason": None}],
        }
    )

    final_chunk: dict[str, Any] = {
        "id": comp_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model_name,
        "choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason or "stop"}],
    }
    usage = response_json.get("usage")
    if isinstance(usage, Mapping):
        final_chunk["usage"] = dict(usage)
    _emit(final_chunk)
    chunks.append(b"data: [DONE]\n\n")
    return chunks


UpstreamCallFn = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class CascadeEngine:
    """Bounded sequential escalation engine enforcing tool schemas and budget caps."""

    def __init__(
        self,
        *,
        tier_models: Mapping[str, TierModelLike],
        config: CascadeConfig,
        default_body: Mapping[str, Any] | None = None,
    ) -> None:
        self.tier_models: dict[str, TierModelLike] = dict(tier_models)
        self.config = config
        self.default_body: dict[str, Any] = dict(default_body) if default_body else {}
        self._active_tiers = [t for t in config.tier_order if t in self.tier_models]
        if not self._active_tiers:
            msg = f"No configured tiers {config.tier_order!r} exist in tier_models"
            raise ValueError(msg)

    def _tier_chain(self, start_tier: str | None) -> list[str]:
        if start_tier is None or start_tier not in self._active_tiers:
            start_idx = 0
        else:
            start_idx = self._active_tiers.index(start_tier)
        max_len = 1 + self.config.max_escalations
        return self._active_tiers[start_idx : start_idx + max_len]

    def chain_models(self, start_tier: str | None = None) -> list[TierModelLike]:
        """Return ordered registered tier models reachable from `start_tier`."""
        return [self.tier_models[t] for t in self._tier_chain(start_tier)]

    def estimate_worst_chain_cost_usd(
        self,
        *,
        start_tier: str | None = None,
        estimated_input_tokens: int,
        max_output_tokens: int | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> float:
        """Estimate worst-case cumulative cost across all hops from `start_tier`.

        With `payload`, each hop uses `output_token_cap(payload, model)` so a missing
        `max_tokens` reserves each tier's own cap (e.g. 4096 for `large`), not a global 256.
        """
        in_tok = max(0, int(estimated_input_tokens))
        total = 0.0
        for model in self.chain_models(start_tier):
            if payload is not None:
                out_tok = output_token_cap(payload, model)
            else:
                out_tok = max(0, int(max_output_tokens or 0))
            total += _attempt_cost_usd(model, in_tok, out_tok)
        return total

    async def execute(
        self,
        payload: Mapping[str, Any],
        *,
        call_fn: UpstreamCallFn,
        start_tier: str | None = None,
        remaining_budget_usd: float | None = None,
        progress: CascadeProgress | None = None,
    ) -> CascadeResult:
        """Execute up to `1 + max_escalations` buffered calls along `tier_order`."""
        chain = self._tier_chain(start_tier)
        raw_tools = payload.get("tools")
        tools: Sequence[Mapping[str, Any]] = raw_tools if isinstance(raw_tools, list) else ()
        tool_choice = payload.get("tool_choice")

        attempts: list[CascadeAttempt] = []
        total_in = 0
        total_out = 0
        total_cached = 0
        total_usd = 0.0
        effective_cap: float | None = self.config.max_request_budget_usd
        if remaining_budget_usd is not None:
            effective_cap = (
                min(effective_cap, remaining_budget_usd)
                if effective_cap is not None
                else remaining_budget_usd
            )

        for hop_idx, tier_name in enumerate(chain):
            tier_model = self.tier_models[tier_name]
            tier_extra = getattr(tier_model, "extra_body", None)
            tier_defaults = (
                deep_merge_dicts(self.default_body, tier_extra)
                if isinstance(tier_extra, Mapping)
                else dict(self.default_body)
            )
            hop_payload = deep_merge_dicts(tier_defaults, payload)
            hop_payload["model"] = getattr(tier_model, "upstream_model", None) or tier_model.id
            if self.config.collection_defaults and "stream" not in payload:
                # Collector v1 omits stream and chooses the output cap after tier selection.
                hop_payload.pop("stream", None)
                if "max_tokens" not in payload and "max_completion_tokens" not in payload:
                    hop_payload["max_tokens"] = output_token_cap(payload, tier_model)
            else:
                hop_payload["stream"] = False
            hop_payload.pop("stream_options", None)
            if self.config.request_logprobs:
                hop_payload.setdefault("logprobs", True)
                hop_payload.setdefault("top_logprobs", self.config.top_logprobs)

            response_json = await call_fn(hop_payload)
            usage = response_json.get("usage")
            usage_missing = not isinstance(usage, Mapping)
            u_in = int(usage.get("prompt_tokens", 0)) if isinstance(usage, Mapping) else 0
            u_out = int(usage.get("completion_tokens", 0)) if isinstance(usage, Mapping) else 0
            u_cached = extract_cached_input_tokens(dict(usage)) if isinstance(usage, Mapping) else 0
            hop_cost = _attempt_cost_usd(tier_model, u_in, u_out)

            total_in += u_in
            total_out += u_out
            total_cached += u_cached
            total_usd += hop_cost

            conf_info = extract_logprob_confidence(
                response_json, temperature=self.config.temperatures_by_tier.get(tier_name, 1.0)
            )
            if conf_info.n_tokens == 0 and self.config.allow_missing_logprobs:
                confidence = 1.0
            else:
                confidence = conf_info.confidence

            tool_valid = True
            tool_err_reason: str | None = None
            if tools and self.config.strict_tool_validation:
                tv = validate_tool_calls_against_schema(
                    response_json, tools, tool_choice=tool_choice
                )
                tool_valid = tv.valid
                if not tv.valid:
                    tool_err_reason = "; ".join(e.reason for e in tv.errors[:3])

            is_last = hop_idx == len(chain) - 1
            wants_escalation = (not tool_valid) or (confidence < self.config.confidence_threshold)

            reason: str | None = None
            if not tool_valid:
                reason = f"invalid_tool_calls: {tool_err_reason}"
            elif confidence < self.config.confidence_threshold:
                reason = (
                    f"low_confidence ({confidence:.3f} < {self.config.confidence_threshold:.3f})"
                )

            budget_blocks_escalation = False
            if wants_escalation and not is_last and effective_cap is not None:
                next_model = self.tier_models[chain[hop_idx + 1]]
                max_out = output_token_cap(payload, next_model)
                est_next_cost = _attempt_cost_usd(next_model, u_in, max_out)
                if total_usd + est_next_cost > effective_cap and (
                    total_usd > 0.0 or est_next_cost > 0.0
                ):
                    budget_blocks_escalation = True

            attempt = CascadeAttempt(
                tier=tier_name,
                model_id=tier_model.id,
                model_revision=tier_model.revision,
                tokens_in=u_in,
                tokens_out=u_out,
                cached_tokens_in=u_cached,
                cost_usd=hop_cost,
                confidence=confidence,
                tool_valid=tool_valid,
                escalation_reason=reason if (wants_escalation and not is_last) else None,
                usage_missing=usage_missing,
            )
            attempts.append(attempt)
            if progress is not None:
                progress.attempts.append(attempt)
                progress.tokens_in = total_in
                progress.tokens_out = total_out
                progress.cached_tokens_in = total_cached
                progress.cost_usd = total_usd
                progress.last_tier = tier_name
                progress.last_revision = tier_model.revision

            if not wants_escalation:
                return CascadeResult(
                    response_json=response_json,
                    final_tier=tier_name,
                    final_model_id=tier_model.id,
                    final_model_revision=tier_model.revision,
                    final_confidence=confidence,
                    escalations=hop_idx,
                    attempts=attempts,
                    total_tokens_in=total_in,
                    total_tokens_out=total_out,
                    total_cached_tokens_in=total_cached,
                    total_cost_usd=total_usd,
                    budget_capped=False,
                )

            if is_last or budget_blocks_escalation:
                if not tool_valid:
                    raise InvalidToolCallsError(
                        f"Invalid tool_calls on tier '{tier_name}': {tool_err_reason}",
                        attempts=attempts,
                        total_tokens_in=total_in,
                        total_tokens_out=total_out,
                        total_cached_tokens_in=total_cached,
                        total_cost_usd=total_usd,
                        last_tier=tier_name,
                        last_revision=tier_model.revision,
                    )
                return CascadeResult(
                    response_json=response_json,
                    final_tier=tier_name,
                    final_model_id=tier_model.id,
                    final_model_revision=tier_model.revision,
                    final_confidence=confidence,
                    escalations=hop_idx,
                    attempts=attempts,
                    total_tokens_in=total_in,
                    total_tokens_out=total_out,
                    total_cached_tokens_in=total_cached,
                    total_cost_usd=total_usd,
                    budget_capped=budget_blocks_escalation,
                )

        raise InvalidToolCallsError(
            "Cascade chain exhausted unexpectedly.",
            attempts=attempts,
            total_tokens_in=total_in,
            total_tokens_out=total_out,
            total_cached_tokens_in=total_cached,
            total_cost_usd=total_usd,
        )
