"""Single-interface difficulty routers and capability filtering (Faz 1.4)."""

from sayzek.router.routers import (
    EmbeddingLogisticRouter,
    KnnEmbeddingRouter,
    RuleRouter,
    TwoStageEmbeddingRouter,
    extract_rule_features,
)
from sayzek.router.types import (
    DEFAULT_TIER_ORDER,
    BaseRouter,
    CapabilityFilter,
    NoEligibleTierError,
    RoutingContext,
    TierCapabilities,
    TierDistribution,
    estimate_tokens,
    load_tier_capabilities,
)

__all__ = [
    "DEFAULT_TIER_ORDER",
    "BaseRouter",
    "CapabilityFilter",
    "EmbeddingLogisticRouter",
    "KnnEmbeddingRouter",
    "NoEligibleTierError",
    "RoutingContext",
    "RuleRouter",
    "TwoStageEmbeddingRouter",
    "TierCapabilities",
    "TierDistribution",
    "estimate_tokens",
    "extract_rule_features",
    "load_tier_capabilities",
]
