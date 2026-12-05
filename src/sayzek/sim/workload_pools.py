"""Real query pools for the T08 workload generator (Faz 2.6), from dev/train data only.

- RouteBench `train` prompts become paraphrase-free base queries. Items that carry tool schemas
  are skipped: tool requests never enter the cache (ADR-006 rule 1), and the generator only
  replays text.
- CacheBench `dev` positives (`paraphrase`, `ascii_mixed`) become base queries whose
  `query_b` is a known paraphrase; pairs whose `query_a` matches after Turkish casefold and
  whitespace collapsing merge into one base query (first raw text kept).
- CacheBench `dev` `time_sensitive` pairs fill the time-sensitive pool (both sides).
- Other hard negatives are not used. Independent negatives (Hard Gate 6) are refused outright.

`load_workload_pools` splits both datasets itself with the T03 splitters and keeps only
RouteBench `train` and CacheBench `dev`, so a test split can never reach a workload.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sayzek.normalize import turkish_casefold
from sayzek.sim.b0_b1 import RouteItem, extract_item_tools, load_route_items
from sayzek.sim.cache_splits import CachePair, load_cache_pairs, split_cache_pairs
from sayzek.sim.splits import split_route_items
from sayzek.sim.workload import BaseQuery

POSITIVE_CATEGORIES: frozenset[str] = frozenset({"paraphrase", "ascii_mixed"})
TIME_SENSITIVE_CATEGORY = "time_sensitive"


@dataclass(frozen=True)
class WorkloadPools:
    """Base and time-sensitive pools ready for `generate_workload`."""

    bases: tuple[BaseQuery, ...]
    time_pool: tuple[BaseQuery, ...]


def route_bases(items: Sequence[RouteItem]) -> list[BaseQuery]:
    """Paraphrase-free base queries from RouteBench items without tool schemas."""
    return [
        BaseQuery(query_id=f"rb:{item.item_id}", text=item.prompt)
        for item in sorted(items, key=lambda it: it.item_id)
        if not extract_item_tools(item)
    ]


def cache_pools(pairs: Sequence[CachePair]) -> tuple[list[BaseQuery], list[BaseQuery]]:
    """Return `(bases, time_pool)` from CacheBench pairs; raises on independent negatives."""
    independent = sorted(p.pair_id for p in pairs if p.independent)
    if independent:
        msg = f"independent test negatives must not enter a workload: {independent[:5]}"
        raise ValueError(msg)

    ordered = sorted(pairs, key=lambda p: p.pair_id)
    grouped: dict[str, tuple[str, str, list[str]]] = {}  # key -> (first id, text, paraphrases)
    time_pool: list[BaseQuery] = []
    for pair in ordered:
        if pair.category in POSITIVE_CATEGORIES:
            # Group on Turkish casefold + collapsed whitespace; keep the first raw text.
            key = turkish_casefold(" ".join(pair.query_a.split()))
            if key not in grouped:
                grouped[key] = (pair.pair_id, pair.query_a.strip(), [])
            grouped[key][2].append(pair.query_b)
        elif pair.category == TIME_SENSITIVE_CATEGORY:
            time_pool.append(BaseQuery(query_id=f"ts:{pair.pair_id}:a", text=pair.query_a))
            time_pool.append(BaseQuery(query_id=f"ts:{pair.pair_id}:b", text=pair.query_b))
    bases = [
        BaseQuery(query_id=f"cb:{first_id}", text=text, paraphrases=tuple(paraphrases))
        for first_id, text, paraphrases in grouped.values()
    ]
    return bases, time_pool


def build_workload_pools(
    route_items: Sequence[RouteItem], cache_pairs: Sequence[CachePair]
) -> WorkloadPools:
    """Combine RouteBench and CacheBench pools; callers pass dev/train data only."""
    cache_bases, time_pool = cache_pools(cache_pairs)
    return WorkloadPools(
        bases=tuple(route_bases(route_items) + cache_bases), time_pool=tuple(time_pool)
    )


def load_workload_pools(
    routebench_path: Path, cachebench_path: Path, *, seed: int = 42
) -> WorkloadPools:
    """Load full datasets, split them with the T03 splitters and keep train/dev only."""
    route_train = split_route_items(load_route_items(routebench_path), seed=seed).train
    cache_dev = split_cache_pairs(load_cache_pairs(cachebench_path), seed=seed).dev
    return build_workload_pools(route_train, cache_dev)
