"""Opt-in, capability-aware selection for the local OpenAI model alias."""

import asyncio
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from sayzek.cache.embedder import Embedder
from sayzek.gateway.errors import GatewayError
from sayzek.router import (
    BaseRouter,
    CapabilityFilter,
    EmbeddingLogisticRouter,
    RoutingContext,
    TierCapabilities,
    TwoStageEmbeddingRouter,
)
from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.telemetry import StageTimer
from sayzek.tokens import estimate_request_input_tokens, upper_token_estimate

AUTO_MODEL = "sayzek-auto"
logger = logging.getLogger(__name__)


class RoutingConfig(BaseModel):
    """Routing stays dormant unless explicitly enabled."""

    enabled: bool = False
    router_path: Path = Path("runs/router-orta-katman-20261225/router.json")
    fallback_tier: Literal["small", "medium", "large"] = "large"
    embed_timeout_ms: int = Field(default=730, gt=0)
    # Upper estimate. The call is not charged to the key, so its size is bounded. The longest
    # train/val prompt is 1,459 tokens; the router was never measured on longer text.
    max_embed_tokens: int = Field(default=4096, gt=0)


def last_user_text(messages: list[Any]) -> str | None:
    """Return the text of the last user message; None when it has none or is not text only."""
    last = next(
        (m for m in reversed(messages) if isinstance(m, dict) and m.get("role") == "user"), {}
    )
    content = last.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list) or not content:
        return None
    texts: list[str] = []
    for part in content:
        if not isinstance(part, dict) or part.get("type") != "text":
            return None
        if not isinstance(part.get("text"), str):
            return None
        texts.append(part["text"])
    return "\n".join(texts)


class AutomaticRouter:
    """Load once at startup, retaining a safe fallback after a corrupt artifact."""

    def __init__(
        self, config: RoutingConfig, tiers: dict[str, TierCapabilities], embedder: Embedder
    ) -> None:
        self.config = config
        self.tiers = tiers
        self.embedder = embedder
        self.router: BaseRouter | None = None
        self.label = ""
        self.digest = ""  # of the router file; part of the cache scope of routed requests
        try:
            content = config.router_path.read_bytes()
            self.digest = hashlib.sha256(content).hexdigest()
            raw = json.loads(content)
            features = raw.get("feature_mode", "embedding")
            if tuple(raw["tier_order"]) != DEFAULT_TIER_ORDER or features != "embedding":
                raise ValueError("Incompatible model")
            json.dumps(raw, allow_nan=False)
            if "feature_mode" in raw:
                self.router, self.label = TwoStageEmbeddingRouter.from_dict(raw, tiers), "two_stage"
            else:  # one classifier, the form of the predicted task-type rule
                self.router, self.label = EmbeddingLogisticRouter.from_dict(raw, tiers), raw["name"]
        except Exception as exc:
            logger.error(
                "Cannot load routing model %s (%s); using fallback",
                config.router_path,
                type(exc).__name__,
            )

    async def select(
        self, payload: dict[str, Any], timer: StageTimer, agent_step: str | None
    ) -> tuple[str, str, dict[str, float] | None]:
        """Route on the most recent user prompt with the full request's constraints."""
        context = RoutingContext(
            estimated_input_tokens=estimate_request_input_tokens(payload),
            max_output_tokens=payload.get("max_completion_tokens")
            or payload.get("max_tokens")
            or 256,
            requires_tools=bool(payload.get("tools")),
            requires_logprobs=bool(payload.get("logprobs")),
            requires_structured_output=bool(payload.get("response_format")),
            agent_step=agent_step,
        )
        eligible, _ = CapabilityFilter().filter(self.tiers, context)
        if not eligible:
            raise GatewayError(
                status_code=400,
                code="no_eligible_tier",
                message="No registered model supports this request.",
                error_type="invalid_request_error",
            )
        fallback: str = self.config.fallback_tier
        if fallback not in eligible:
            fallback = eligible[-1]
        query = last_user_text(payload["messages"])
        if self.router is None:
            reason = "load"
        elif query is None:
            reason = "content"
        elif upper_token_estimate(query) > self.config.max_embed_tokens:
            reason = "too_long"
        else:
            reason = "embedding"
            try:
                with timer.stage("embed"):
                    async with asyncio.timeout(self.config.embed_timeout_ms / 1000):
                        vector = await self.embedder.embed(query)
                reason = "score"
                with timer.stage("route"):
                    decision = self.router.score(
                        query, context.model_copy(update={"embedding": vector.vector})
                    )
                tier = decision.selected_tier
                return (
                    tier,
                    f"router:{self.label}:{tier}",
                    {"small_sufficiency_score": decision.small_sufficiency_score},
                )
            except TimeoutError:
                reason = "timeout"
            except GatewayError as exc:
                if exc.status_code == 504:
                    reason = "timeout"
            except Exception:
                logger.warning("Router fallback reason=%s", reason)
        return fallback, f"router:fallback:{reason}", None
