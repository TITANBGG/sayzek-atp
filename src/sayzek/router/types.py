"""Shared router interface, capability model, and capability filter (Faz 1.4)."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from sayzek.config import load_yaml_config

DEFAULT_TIER_ORDER: tuple[str, ...] = ("small", "medium", "large")


class NoEligibleTierError(RuntimeError):
    """Raised when the capability filter excludes every registered model tier."""


class TierCapabilities(BaseModel):
    """Static capability and token pricing metadata for one registered model tier."""

    tier: str = Field(min_length=1)
    name: str = Field(min_length=1)
    context_window: int = Field(gt=0)
    supports_tools: bool = True
    supports_logprobs: bool = True
    supports_structured_output: bool = True
    price_per_1m_in_usd: float = Field(default=0.0, ge=0.0)
    price_per_1m_out_usd: float = Field(default=0.0, ge=0.0)


def load_tier_capabilities(models_yaml: Path) -> dict[str, TierCapabilities]:
    """Load `TierCapabilities` per tier from `configs/models.yaml`."""
    raw = load_yaml_config(models_yaml)
    tiers_raw = raw.get("tiers")
    if not isinstance(tiers_raw, dict) or not tiers_raw:
        msg = f"Expected non-empty `tiers` mapping in {models_yaml}"
        raise ValueError(msg)

    caps: dict[str, TierCapabilities] = {}
    for tier_name, spec in tiers_raw.items():
        if not isinstance(spec, dict):
            continue
        tier_key = str(tier_name)
        caps[tier_key] = TierCapabilities(
            tier=tier_key,
            name=str(spec.get("name", tier_key)),
            context_window=int(spec.get("context_window", 8192)),
            supports_tools=bool(spec.get("supports_tools", True)),
            supports_logprobs=bool(spec.get("supports_logprobs", True)),
            supports_structured_output=bool(spec.get("supports_structured_output", True)),
            price_per_1m_in_usd=float(spec.get("price_per_1m_in_usd", 0.0)),
            price_per_1m_out_usd=float(spec.get("price_per_1m_out_usd", 0.0)),
        )
    if not caps:
        msg = f"No valid tier entries found in {models_yaml}"
        raise ValueError(msg)
    return caps


def estimate_tokens(text: str) -> int:
    """Return a conservative Turkish token count estimate without external tokenizers."""
    stripped = text.strip()
    if not stripped:
        return 0
    return max(len(stripped.split()), math.ceil(len(stripped) / 3.5))


class RoutingContext(BaseModel):
    """Per-request routing constraints, hints, and optional precomputed embedding."""

    estimated_input_tokens: int = Field(default=0, ge=0)
    max_output_tokens: int = Field(default=256, ge=0)
    requires_tools: bool = False
    requires_logprobs: bool = False
    requires_structured_output: bool = False
    agent_step: str | None = None
    budget_remaining_usd: float | None = Field(default=None, ge=0.0)
    embedding: list[float] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TierDistribution(BaseModel):
    """Normalized routing decision and diagnostic probabilities across tiers."""

    probabilities: dict[str, float]
    selected_tier: str
    eligible_tiers: list[str]
    excluded_reasons: dict[str, list[str]]
    confidence: float = Field(ge=0.0, le=1.0)
    small_sufficiency_score: float = Field(ge=0.0, le=1.0)
    router_name: str
    features: dict[str, float] = Field(default_factory=dict)


class CapabilityFilter:
    """Hard feasibility filter enforcing context, feature support, and remaining budget."""

    def filter(
        self,
        tiers: Mapping[str, TierCapabilities],
        context: RoutingContext,
        *,
        tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
    ) -> tuple[list[str], dict[str, list[str]]]:
        """Partition registered tiers into eligible names and rejection reasons."""
        ordered_names = [t for t in tier_order if t in tiers]
        for extra in sorted(tiers):
            if extra not in ordered_names:
                ordered_names.append(extra)

        eligible: list[str] = []
        excluded: dict[str, list[str]] = {}
        total_tokens = context.estimated_input_tokens + context.max_output_tokens

        for tier_name in ordered_names:
            cap = tiers[tier_name]
            reasons: list[str] = []
            if total_tokens > cap.context_window:
                reasons.append(f"context_window ({total_tokens} > {cap.context_window})")
            if context.requires_tools and not cap.supports_tools:
                reasons.append("supports_tools")
            if context.requires_logprobs and not cap.supports_logprobs:
                reasons.append("supports_logprobs")
            if context.requires_structured_output and not cap.supports_structured_output:
                reasons.append("supports_structured_output")
            if context.budget_remaining_usd is not None:
                worst_cost = (context.estimated_input_tokens / 1_000_000.0) * (
                    cap.price_per_1m_in_usd
                ) + (context.max_output_tokens / 1_000_000.0) * cap.price_per_1m_out_usd
                if worst_cost > context.budget_remaining_usd:
                    reasons.append(
                        f"budget ({worst_cost:.6f} > {context.budget_remaining_usd:.6f})"
                    )
            if reasons:
                excluded[tier_name] = reasons
            else:
                eligible.append(tier_name)

        return eligible, excluded


class BaseRouter(ABC):
    """Single-class interface shared by all Faz 1 difficulty routers."""

    def __init__(
        self,
        tiers: Mapping[str, TierCapabilities],
        *,
        tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
        capability_filter: CapabilityFilter | None = None,
        name: str | None = None,
    ) -> None:
        self.tiers: dict[str, TierCapabilities] = dict(tiers)
        self.tier_order: tuple[str, ...] = tuple(t for t in tier_order if t in self.tiers)
        if not self.tier_order:
            msg = "Router requires at least one registered tier in `tier_order`"
            raise ValueError(msg)
        self.capability_filter = capability_filter or CapabilityFilter()
        self.name = name or type(self).__name__

    @abstractmethod
    def _raw_scores(
        self, query: str, context: RoutingContext
    ) -> tuple[dict[str, float], float, dict[str, float]]:
        """Compute unnormalized tier scores, small-sufficiency score, and features."""

    def score(
        self,
        query: str,
        context: RoutingContext | None = None,
    ) -> TierDistribution:
        """Score a query under capability constraints and return a normalized distribution."""
        ctx = context or RoutingContext()
        if ctx.estimated_input_tokens == 0 and query.strip():
            ctx = ctx.model_copy(update={"estimated_input_tokens": estimate_tokens(query)})

        # Only tiers the router scores may become eligible; a registered tier outside
        # `tier_order` has no score and would otherwise raise KeyError (AUD-ENG-05).
        routable = {t: self.tiers[t] for t in self.tier_order}
        eligible, excluded = self.capability_filter.filter(
            routable, ctx, tier_order=self.tier_order
        )
        if not eligible:
            msg = f"No eligible tiers remain after capability filtering: {excluded}"
            raise NoEligibleTierError(msg)

        raw_scores, raw_small_suff, features = self._raw_scores(query, ctx)
        eligible_weights = {t: max(0.0, float(raw_scores.get(t, 0.0))) for t in eligible}
        total_weight = sum(eligible_weights.values())

        probabilities: dict[str, float] = {}
        for tier_name in self.tier_order:
            if tier_name not in eligible_weights:
                probabilities[tier_name] = 0.0
            elif total_weight > 0.0:
                probabilities[tier_name] = eligible_weights[tier_name] / total_weight
            else:
                probabilities[tier_name] = 1.0 / len(eligible)

        order_rank = {tier_name: idx for idx, tier_name in enumerate(self.tier_order)}
        selected_tier = max(
            eligible,
            key=lambda tier_name: (probabilities[tier_name], -order_rank.get(tier_name, 999)),
        )
        small_suff = max(0.0, min(1.0, float(raw_small_suff)))
        confidence = max(0.0, min(1.0, float(probabilities[selected_tier])))

        return TierDistribution(
            probabilities=probabilities,
            selected_tier=selected_tier,
            eligible_tiers=eligible,
            excluded_reasons=excluded,
            confidence=confidence,
            small_sufficiency_score=small_suff,
            router_name=self.name,
            features=features,
        )
