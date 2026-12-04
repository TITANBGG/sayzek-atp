"""T08 parametric workload generator (Faz 2.6) for the RQ3 2x2 factorial experiment.

Per request, in order: with probability `time_sensitive_rate` draw from the time-sensitive pool
(the cache must bypass these); otherwise with probability `repeat_rate` return to an earlier
query (a `paraphrase_rate` share of those as a paraphrase, the rest verbatim); otherwise emit
a new query. The earlier query is chosen with weight `rank ** -zipf_s`, where rank is the order
of first appearance among the candidates (rank 1 = oldest = most popular). Paraphrase targets
are drawn only from seen queries that have a paraphrase, so the paraphrase rate is honored even
when part of the pool (e.g. RouteBench questions) has none.

Each repeat records its rank and candidate count, so `measure_workload` can recover the Zipf
exponent by maximum likelihood and the acceptance check "measured stats match the parameters"
is testable. Pools must come from dev/val data only; this module never reads test splits.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
import numpy.typing as npt

RequestKind = Literal["new", "repeat", "paraphrase", "time_sensitive"]

ZIPF_S_MAX = 5.0
"""Upper bound of the Zipf exponent search."""


@dataclass(frozen=True)
class BaseQuery:
    """A pool query and its known paraphrases (e.g. CacheBench positive counterparts)."""

    query_id: str
    text: str
    paraphrases: tuple[str, ...] = ()


@dataclass(frozen=True)
class WorkloadParams:
    """Generator parameters; validated on construction."""

    n_requests: int
    repeat_rate: float
    paraphrase_rate: float
    zipf_s: float
    time_sensitive_rate: float
    seed: int

    def __post_init__(self) -> None:
        if self.n_requests <= 0:
            msg = f"n_requests must be positive, got {self.n_requests}"
            raise ValueError(msg)
        for name in ("repeat_rate", "paraphrase_rate"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                msg = f"{name} must be in [0, 1], got {value}"
                raise ValueError(msg)
        if not 0.0 <= self.time_sensitive_rate < 1.0:
            msg = f"time_sensitive_rate must be in [0, 1), got {self.time_sensitive_rate}"
            raise ValueError(msg)
        if not 0.0 <= self.zipf_s <= ZIPF_S_MAX:
            msg = f"zipf_s must be in [0, {ZIPF_S_MAX}], got {self.zipf_s}"
            raise ValueError(msg)


@dataclass(frozen=True)
class WorkloadRequest:
    """One request of the generated stream."""

    seq: int
    kind: RequestKind
    query_id: str
    text: str
    zipf_rank: int | None = None
    zipf_candidates: int | None = None


@dataclass(frozen=True)
class WorkloadStats:
    """Statistics measured from a stream, comparable with `WorkloadParams`."""

    n_requests: int
    time_sensitive_rate: float
    repeat_rate: float
    paraphrase_rate: float | None
    zipf_s: float | None


class _ZipfSampler:
    """Samples a rank in `1..m` with weight `rank ** -s` using one shared cumulative table."""

    def __init__(self, s: float, max_rank: int, rng: np.random.Generator) -> None:
        weights = np.arange(1, max_rank + 1, dtype=np.float64) ** -s
        self._cumulative: npt.NDArray[np.float64] = np.cumsum(weights)
        self._rng = rng

    def rank(self, m: int) -> int:
        u = self._rng.random() * self._cumulative[m - 1]
        return int(np.searchsorted(self._cumulative[:m], u, side="right")) + 1


def _validate_pools(
    bases: Sequence[BaseQuery], time_pool: Sequence[BaseQuery], params: WorkloadParams
) -> None:
    ids = [b.query_id for b in bases]
    if len(set(ids)) != len(ids):
        msg = "duplicate query_id in the base pool"
        raise ValueError(msg)
    if params.time_sensitive_rate > 0.0 and not time_pool:
        msg = "time_sensitive_rate > 0 needs a non-empty time-sensitive pool"
        raise ValueError(msg)
    wants_paraphrase = params.repeat_rate > 0.0 and params.paraphrase_rate > 0.0
    if wants_paraphrase and not any(b.paraphrases for b in bases):
        msg = "paraphrase_rate > 0 needs at least one base query with a paraphrase"
        raise ValueError(msg)


def generate_workload(
    bases: Sequence[BaseQuery], time_pool: Sequence[BaseQuery], params: WorkloadParams
) -> list[WorkloadRequest]:
    """Generate a seeded request stream; raises if the base pool runs out of new queries."""
    _validate_pools(bases, time_pool, params)
    rng = np.random.default_rng(params.seed)
    order = rng.permutation(len(bases))
    sampler = _ZipfSampler(params.zipf_s, max(len(bases), 1), rng)
    seen: list[BaseQuery] = []
    seen_paraphrasable: list[BaseQuery] = []
    next_new = 0
    stream: list[WorkloadRequest] = []

    for seq in range(params.n_requests):
        if rng.random() < params.time_sensitive_rate:
            pick = time_pool[int(rng.integers(len(time_pool)))]
            stream.append(WorkloadRequest(seq, "time_sensitive", pick.query_id, pick.text))
            continue
        if seen and rng.random() < params.repeat_rate:
            if seen_paraphrasable and rng.random() < params.paraphrase_rate:
                m = len(seen_paraphrasable)
                rank = sampler.rank(m)
                target = seen_paraphrasable[rank - 1]
                text = target.paraphrases[int(rng.integers(len(target.paraphrases)))]
                kind: RequestKind = "paraphrase"
            else:
                m = len(seen)
                rank = sampler.rank(m)
                target = seen[rank - 1]
                text = target.text
                kind = "repeat"
            stream.append(WorkloadRequest(seq, kind, target.query_id, text, rank, m))
            continue
        if next_new >= len(bases):
            msg = f"base pool exhausted after {next_new} new queries at request {seq}"
            raise ValueError(msg)
        base = bases[int(order[next_new])]
        next_new += 1
        seen.append(base)
        if base.paraphrases:
            seen_paraphrasable.append(base)
        stream.append(WorkloadRequest(seq, "new", base.query_id, base.text))
    return stream


def estimate_zipf_exponent(events: Sequence[tuple[int, int]]) -> float | None:
    """Maximum-likelihood `s` from `(rank, candidate_count)` events, searched in `[0, 5]`.

    The log-likelihood `-s * sum(ln k) - sum(ln H(m, s))` is concave in `s`, so a golden-section
    search finds the maximum. Returns None when there are no events.
    """
    if not events:
        return None
    ranks = np.array([k for k, _ in events], dtype=np.float64)
    counts = np.array([m for _, m in events], dtype=np.int64)
    log_rank_sum = float(np.log(ranks).sum())
    log_k = np.log(np.arange(1, int(counts.max()) + 1, dtype=np.float64))

    def log_likelihood(s: float) -> float:
        harmonic = np.cumsum(np.exp(-s * log_k))
        return -s * log_rank_sum - float(np.log(harmonic[counts - 1]).sum())

    inv_phi = (math.sqrt(5.0) - 1.0) / 2.0
    lo, hi = 0.0, ZIPF_S_MAX
    for _ in range(80):
        a = hi - inv_phi * (hi - lo)
        b = lo + inv_phi * (hi - lo)
        if log_likelihood(a) < log_likelihood(b):
            lo = a
        else:
            hi = b
    return (lo + hi) / 2.0


def measure_workload(stream: Sequence[WorkloadRequest]) -> WorkloadStats:
    """Measure rates and the Zipf exponent of a generated stream."""
    if not stream:
        msg = "cannot measure an empty stream"
        raise ValueError(msg)
    n = len(stream)
    time_sensitive = sum(1 for r in stream if r.kind == "time_sensitive")
    returns = [r for r in stream if r.kind in ("repeat", "paraphrase")]
    paraphrases = sum(1 for r in returns if r.kind == "paraphrase")
    cacheable = n - time_sensitive
    events = [
        (r.zipf_rank, r.zipf_candidates)
        for r in returns
        if r.zipf_rank is not None and r.zipf_candidates is not None
    ]
    return WorkloadStats(
        n_requests=n,
        time_sensitive_rate=time_sensitive / n,
        repeat_rate=len(returns) / cacheable if cacheable else 0.0,
        paraphrase_rate=paraphrases / len(returns) if returns else None,
        zipf_s=estimate_zipf_exponent(events),
    )
