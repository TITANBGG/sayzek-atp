"""Cost model v1 (Faz 1.6, ADR-005): traffic-mix weighting, price-ratio curve, GPU views.

Inputs are per-item call lists, so a cascade item counts every tier it called and auxiliary
components (embedding, guard, router) are just more calls with their own price. Token cost
(`$`/`CR` per 1M tokens) and the two GPU-second views (isolated, amortized) are reported side
by side and never folded into one number. A component whose price is unknown
(`TODO(ölçülecek)`) is passed with price `None`: its tokens are counted, its cost is not, and
the summary says the total is incomplete instead of treating it as free.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sayzek.sim.b0_b1 import TierPricing
from sayzek.store.parquet_store import OutputRecord

PREREG_TRAFFIC_WEIGHTS: Mapping[str, float] = {
    "extraction": 250 / 900,
    "comparison": 200 / 900,
    "numeric": 200 / 900,
    "classification": 150 / 900,
    "agent": 100 / 900,
}
"""Declared traffic mix (PREREG §3, decisions K2 + K6), keyed by RouteBench `package`."""

_WEIGHT_TOLERANCE = 1e-9


@dataclass(frozen=True)
class TokenPrice:
    """Price per 1M input and output tokens for one component."""

    in_per_1m: float
    out_per_1m: float


@dataclass(frozen=True)
class CallCost:
    """Token and measured GPU-second usage of one model or auxiliary call."""

    component: str
    tokens_in: int
    tokens_out: int
    gpu_seconds_isolated: float | None = None
    gpu_seconds_amortized: float | None = None


@dataclass(frozen=True)
class ItemCost:
    """All calls one policy made for one item, with the item's quality score."""

    item_id: str
    package: str
    score: float
    calls: tuple[CallCost, ...]


@dataclass(frozen=True)
class PackageSummary:
    """Unweighted per-item means inside one task package."""

    n_items: int
    mean_score: float
    cost_per_item_usd: float
    tokens_per_item: float
    gpu_seconds_isolated_per_item: float | None
    gpu_seconds_amortized_per_item: float | None


@dataclass(frozen=True)
class MixSummary:
    """Traffic-mix weighted expectation per request; GPU views kept apart from cost."""

    mean_score: float
    cost_per_item_usd: float
    tokens_per_item: float
    cost_per_1m_tokens_usd: float
    gpu_seconds_isolated_per_item: float | None
    gpu_seconds_amortized_per_item: float | None
    cost_complete: bool
    unpriced_components: list[str]
    per_package: dict[str, PackageSummary]


@dataclass(frozen=True)
class SensitivityPoint:
    """Policy vs baseline mix cost at one price ratio."""

    ratio: float
    policy_cost_per_item_usd: float
    baseline_cost_per_item_usd: float
    cost_reduction_pct: float | None


def prices_from_tiers(tiers: Mapping[str, TierPricing]) -> dict[str, TokenPrice]:
    """Convert registered tier pricing to `TokenPrice` keyed by tier name."""
    return {
        name: TokenPrice(float(t.price_per_1m_in_usd), float(t.price_per_1m_out_usd))
        for name, t in tiers.items()
    }


def item_cost_from_records(
    item_id: str, package: str, score: float, records: Iterable[OutputRecord]
) -> ItemCost:
    """Build an `ItemCost` from the immutable-store records a policy used for one item."""
    calls = tuple(
        CallCost(
            component=r.tier,
            tokens_in=r.tokens_in,
            tokens_out=r.tokens_out,
            gpu_seconds_isolated=r.gpu_seconds_isolated,
            gpu_seconds_amortized=r.gpu_seconds_amortized,
        )
        for r in records
    )
    return ItemCost(item_id=item_id, package=package, score=score, calls=calls)


def restrict_weights(weights: Mapping[str, float], packages: Iterable[str]) -> dict[str, float]:
    """Renormalize `weights` to the given packages (e.g. a pilot that lacks some packages)."""
    chosen = sorted(set(packages))
    unknown = [p for p in chosen if p not in weights]
    if unknown:
        msg = f"unknown packages for the traffic mix: {unknown}"
        raise ValueError(msg)
    total = sum(weights[p] for p in chosen)
    if total <= 0.0:
        msg = "restricted traffic weights sum to zero"
        raise ValueError(msg)
    return {p: weights[p] / total for p in chosen}


def _validate_weights(weights: Mapping[str, float], packages: set[str]) -> None:
    if any(w < 0.0 for w in weights.values()):
        msg = "traffic weights must be non-negative"
        raise ValueError(msg)
    if not math.isclose(sum(weights.values()), 1.0, abs_tol=_WEIGHT_TOLERANCE):
        msg = f"traffic weights must sum to 1, got {sum(weights.values())}"
        raise ValueError(msg)
    missing = sorted(p for p, w in weights.items() if w > 0.0 and p not in packages)
    if missing:
        msg = f"weighted packages without items: {missing}"
        raise ValueError(msg)
    extra = sorted(packages - set(weights))
    if extra:
        msg = f"items in packages outside the traffic weights: {extra}"
        raise ValueError(msg)


def _call_cost(call: CallCost, prices: Mapping[str, TokenPrice | None]) -> float | None:
    if call.component not in prices:
        msg = f"no price entry for component {call.component!r}"
        raise KeyError(msg)
    price = prices[call.component]
    if price is None:
        return None
    return (call.tokens_in * price.in_per_1m + call.tokens_out * price.out_per_1m) / 1_000_000.0


def _gpu_total(calls: Iterable[CallCost], view: str) -> float | None:
    total = 0.0
    for call in calls:
        value: float | None = getattr(call, view)
        if value is None:
            return None
        total += value
    return total


def _mean_or_none(values: Sequence[float | None]) -> float | None:
    if any(v is None for v in values):
        return None
    present = [v for v in values if v is not None]
    return sum(present) / len(present)


def _package_summary(
    items: Sequence[ItemCost], prices: Mapping[str, TokenPrice | None], unpriced: set[str]
) -> PackageSummary:
    costs: list[float] = []
    tokens: list[int] = []
    for item in items:
        item_cost = 0.0
        for call in item.calls:
            cost = _call_cost(call, prices)
            if cost is None:
                unpriced.add(call.component)
            else:
                item_cost += cost
        costs.append(item_cost)
        tokens.append(sum(c.tokens_in + c.tokens_out for c in item.calls))
    n = len(items)
    return PackageSummary(
        n_items=n,
        mean_score=sum(i.score for i in items) / n,
        cost_per_item_usd=sum(costs) / n,
        tokens_per_item=sum(tokens) / n,
        gpu_seconds_isolated_per_item=_mean_or_none(
            [_gpu_total(i.calls, "gpu_seconds_isolated") for i in items]
        ),
        gpu_seconds_amortized_per_item=_mean_or_none(
            [_gpu_total(i.calls, "gpu_seconds_amortized") for i in items]
        ),
    )


def _weighted_or_none(
    weights: Mapping[str, float], values: Mapping[str, float | None]
) -> float | None:
    total = 0.0
    for package, weight in weights.items():
        if weight == 0.0:
            continue
        value = values[package]
        if value is None:
            return None
        total += weight * value
    return total


def mix_summary(
    items: Sequence[ItemCost],
    weights: Mapping[str, float],
    prices: Mapping[str, TokenPrice | None],
) -> MixSummary:
    """Per-request expectation under the traffic mix: package means weighted by `weights`.

    Weighting is by package, not by item count, so an over-sampled package does not dominate.
    """
    by_package: dict[str, list[ItemCost]] = defaultdict(list)
    for item in items:
        by_package[item.package].append(item)
    _validate_weights(weights, set(by_package))
    unpriced: set[str] = set()
    per_package = {p: _package_summary(by_package[p], prices, unpriced) for p in sorted(by_package)}
    active = {p: w for p, w in weights.items() if w > 0.0}

    def weighted(attr: str) -> float:
        return sum(w * float(getattr(per_package[p], attr)) for p, w in active.items())

    cost = weighted("cost_per_item_usd")
    tokens = weighted("tokens_per_item")
    return MixSummary(
        mean_score=weighted("mean_score"),
        cost_per_item_usd=cost,
        tokens_per_item=tokens,
        cost_per_1m_tokens_usd=(cost * 1_000_000.0 / tokens) if tokens > 0 else 0.0,
        gpu_seconds_isolated_per_item=_weighted_or_none(
            active, {p: s.gpu_seconds_isolated_per_item for p, s in per_package.items()}
        ),
        gpu_seconds_amortized_per_item=_weighted_or_none(
            active, {p: s.gpu_seconds_amortized_per_item for p, s in per_package.items()}
        ),
        cost_complete=not unpriced,
        unpriced_components=sorted(unpriced),
        per_package=per_package,
    )


def price_ratio_curve(
    policy: Sequence[ItemCost],
    baseline: Sequence[ItemCost],
    weights: Mapping[str, float],
    prices: Mapping[str, TokenPrice | None],
    *,
    ratios: Sequence[float],
    scaled_tier: str = "large",
    reference_tier: str = "small",
) -> list[SensitivityPoint]:
    """Mix cost of `policy` vs `baseline` (e.g. B1) as the `scaled_tier` price varies.

    At ratio `r` the scaled tier costs `r` times the reference tier for both input and output
    tokens; every other price stays as given. Quality does not depend on price, so only cost
    and the percentage reduction are returned.
    """
    reference = prices.get(reference_tier)
    if reference is None or reference.in_per_1m <= 0.0 or reference.out_per_1m <= 0.0:
        msg = f"reference tier {reference_tier!r} needs positive input and output prices"
        raise ValueError(msg)
    points: list[SensitivityPoint] = []
    for ratio in ratios:
        if ratio <= 0.0:
            msg = f"price ratio must be positive, got {ratio}"
            raise ValueError(msg)
        scaled = dict(prices)
        scaled[scaled_tier] = TokenPrice(reference.in_per_1m * ratio, reference.out_per_1m * ratio)
        policy_cost = mix_summary(policy, weights, scaled).cost_per_item_usd
        baseline_cost = mix_summary(baseline, weights, scaled).cost_per_item_usd
        reduction = 100.0 * (1.0 - policy_cost / baseline_cost) if baseline_cost > 0.0 else None
        points.append(
            SensitivityPoint(
                ratio=ratio,
                policy_cost_per_item_usd=policy_cost,
                baseline_cost_per_item_usd=baseline_cost,
                cost_reduction_pct=reduction,
            )
        )
    return points
