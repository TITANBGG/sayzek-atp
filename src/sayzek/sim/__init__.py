"""Offline B0/B1 simulator for Phase 0."""

from sayzek.sim.b0_b1 import (
    BaselineSummary,
    RouteItem,
    TierPricing,
    effective_sampling_params,
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
    run_experiment_from_config,
    score_item,
    simulate_b0_b1,
)
from sayzek.sim.collect import (
    CollectError,
    CollectResult,
    RevisionDriftError,
    collect_outputs,
)
from sayzek.sim.splits import (
    AuditMode,
    LeakageAuditReport,
    NearDuplicateMatch,
    SplitDataset,
    SplitRatios,
    audit_splits,
    render_audit_markdown,
    split_route_items,
)

__all__ = [
    "BaselineSummary",
    "CollectError",
    "CollectResult",
    "RevisionDriftError",
    "collect_outputs",
    "AuditMode",
    "LeakageAuditReport",
    "NearDuplicateMatch",
    "RouteItem",
    "SplitDataset",
    "SplitRatios",
    "TierPricing",
    "audit_splits",
    "effective_sampling_params",
    "load_route_items",
    "load_sampling_config",
    "load_tier_pricing",
    "render_audit_markdown",
    "run_experiment_from_config",
    "score_item",
    "simulate_b0_b1",
    "split_route_items",
]
