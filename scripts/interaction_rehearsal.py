"""Rehearse the cache and router experiment (RQ3) and the agent pilot's decision rule (T09).

`simulate` replays the registered workload (PREREG section 7) over stored train answers in four
cells, cache {off, on} x router {off, on}, and asks what one such experiment could show.
`pilot` gives the chance that a pilot of 20 tasks passes the thresholds proposed to the owner.
Offline; validation and test questions are not used. Rules, fixed before the first run:
docs/superpowers/specs/2026-12-23-cache-router-interaction-design.md
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple, get_args

import numpy as np
import numpy.typing as npt

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.faz1_package_baseline import select_package_rule  # noqa: E402
from scripts.faz1_val_analysis import (  # noqa: E402
    StoreContext,
    _add_common,
    build_store_context,
    load_trainval_items,
    read_jsonl,
)

from sayzek.cache.eligibility import assess_eligibility  # noqa: E402
from sayzek.router.types import DEFAULT_TIER_ORDER  # noqa: E402
from sayzek.sim.b0_b1 import RouteItem, extract_item_tools  # noqa: E402
from sayzek.sim.baselines import _record_cost_usd, logprob_confidence_from_record  # noqa: E402
from sayzek.sim.splits import connected_component_ids  # noqa: E402
from sayzek.sim.workload import (  # noqa: E402
    BaseQuery,
    RequestKind,
    WorkloadParams,
    generate_workload,
)

logger = logging.getLogger(__name__)

IntArray = npt.NDArray[np.int64]
FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]

KINDS: tuple[str, ...] = get_args(RequestKind)
NEW, REPEAT, PARAPHRASE, TIME_SENSITIVE = (
    KINDS.index(k) for k in ("new", "repeat", "paraphrase", "time_sensitive")
)
REGISTERED_REQUESTS = 1500
CACHE_QUESTIONS = 250  # PREREG section 7: at most this many CacheBench dev positives
REPEAT_RATES = (0.20, 0.40, 0.60)
STREAM_COUNTS = (1, 5, 10, 20, 50, 100, 200, 500)
REPEATS = 3  # stored answers per question and tier
# List prices in CR per million tokens and the length of the verifier's fixed text
# (docs/superpowers/specs/2026-12-30-rq3-new-models-rehearsal-design.md).
EMBED_PRICE, VERIFY_PRICE_IN, VERIFY_PRICE_OUT = 0.037, 0.567, 1.776
VERIFY_PROMPT_TOKENS, VERIFY_ANSWER_TOKENS = 110, 2
LARGE = DEFAULT_TIER_ORDER.index("large")


class Setting(NamedTuple):
    """What the registered workload leaves open; the defaults are the main setting."""

    paraphrase_hit: float = 0.60  # RQ2 target
    link: float = 0.0  # > 0: easy questions are the popular ones
    false_hit: float = 0.0


VARIANTS = {
    "main": Setting(),
    "easy_popular": Setting(link=0.5),
    "hard_popular": Setting(link=-0.5),
    "no_paraphrase_hits": Setting(paraphrase_hit=0.0),
    "all_paraphrase_hits": Setting(paraphrase_hit=1.0),
    "false_hits_2pct": Setting(false_hit=0.02),
}
# T09: tool steps of the 20 frozen tasks; every task also has a plan and a summary call per run.
PILOT_TOOL_CALLS = (2,) * 5 + (3,) * 5 + (4,) * 7 + (5,) * 3
PILOT_LABELS = tuple(n + 2 for n in PILOT_TOOL_CALLS) * 2
PILOT_CHECKS: dict[str, tuple[float, tuple[int, ...], bool, tuple[float, ...]]] = {
    "valid_tool_calls": (0.90, PILOT_TOOL_CALLS, True, (0.80, 0.85, 0.90, 0.95, 0.98, 0.99)),
    "step_label": (0.85, PILOT_LABELS, False, (0.75, 0.80, 0.85, 0.90, 0.95, 0.98)),
}
CORRELATIONS = (0.0, 0.1, 0.3)


@dataclass(frozen=True)
class Pool:
    """What each question costs and scores without (0) and with (1) the router."""

    eligible: BoolArray  # (questions,): ADR-006 lets the request use the cache
    easy: BoolArray  # (questions,): the small tier is enough
    component: IntArray  # (questions,): questions that share a template or source
    cost: FloatArray  # (questions, 2, stored answers), CR
    score: FloatArray  # (questions, 2, stored answers), 0-100
    cacheable: BoolArray  # (questions, 2): ADR-006 rule 4 lets the answer be written
    # Helper calls in CR; None leaves them out, as the first rehearsal did.
    embed: FloatArray | None = None  # (questions,): one embedding of the question
    verify: FloatArray | None = None  # (questions,): one verifier call (ADR-011)
    route: FloatArray | None = None  # (questions,): what the router pays to choose a tier
    router_first: bool = False  # ask the cache only when the chosen tier's answers are written


@dataclass(frozen=True)
class Skeleton:
    """A generated stream before questions are filled in."""

    identity: IntArray  # order of first appearance, -1 for time-sensitive requests
    kind: IntArray  # position in KINDS

    @property
    def n_new(self) -> int:
        """Number of different questions in the stream."""
        return int(self.identity.max()) + 1


@dataclass(frozen=True)
class Stream:
    """One request stream; every array has one entry per request."""

    identity: IntArray
    question: IntArray  # row of the pool
    kind: IntArray
    answer: IntArray  # which stored answer a model call returns
    chance: FloatArray  # decides whether a paraphrase finds its stored message
    wrong: BoolArray  # a new question that is matched with another question's answer


@dataclass(frozen=True)
class Cells:
    """Totals of one stream, indexed [cache][router]."""

    cost: FloatArray  # model calls only
    helper: FloatArray  # embedding and verifier calls of the cache and the router
    score: FloatArray  # mean per request
    hits: IntArray  # with the cache, per router setting
    easy_hits: IntArray
    easy_requests: int
    lookups: int


@dataclass(frozen=True)
class Policy:
    """What one routing policy costs and scores on every question."""

    cost: FloatArray  # (questions, stored answers)
    score: FloatArray
    cacheable: BoolArray  # (questions,)


def policy_answers(
    start: IntArray, cost: FloatArray, score: FloatArray, accepted: BoolArray | None
) -> Policy:
    """Answer every question from its first tier; arrays are (questions, tiers, answers).

    With `accepted`, an answer below the confidence threshold moves on to the next tier and every
    call is paid. The final answer is then accepted or comes from the large tier, so ADR-006 lets
    the cache keep it. Without a cascade, small-tier answers are not written.
    """
    rows, answers = np.arange(len(start))[:, None], np.arange(cost.shape[2])[None, :]
    tier = np.repeat(start[:, None], cost.shape[2], axis=1)
    paid = cost[rows, tier, answers].copy()
    if accepted is None:
        return Policy(paid, score[rows, tier, answers], start > 0)
    for _ in range(LARGE):
        moves = (tier < LARGE) & ~accepted[rows, tier, answers]
        tier = tier + moves
        paid += np.where(moves, cost[rows, tier, answers], 0.0)
    return Policy(paid, score[rows, tier, answers], np.ones(len(start), dtype=bool))


# --- One stream --------------------------------------------------------------------


def request_count(pool_size: int) -> int:
    """Stream length after the registered correction for a small pool (PREREG section 7)."""
    if 0.95 * pool_size >= 0.76 * REGISTERED_REQUESTS:
        return REGISTERED_REQUESTS
    return 100 * math.floor(0.95 * pool_size / 76)


def build_skeleton(params: WorkloadParams, *, pool_size: int) -> Skeleton:
    """Run the registered generator with nameless questions that all have a paraphrase."""
    bases = [BaseQuery(str(i), str(i), ("p",)) for i in range(pool_size)]
    requests = generate_workload(bases, [BaseQuery("t", "t")], params)
    position: dict[str, int] = {}
    identity = [
        -1 if r.kind == "time_sensitive" else position.setdefault(r.query_id, len(position))
        for r in requests
    ]
    return Skeleton(np.array(identity), np.array([KINDS.index(r.kind) for r in requests]))


def registered_mix(*, route: int, cache: int, params: Sequence[WorkloadParams]) -> dict[str, float]:
    """Mean make-up of the registered stream, whose paraphrases all come from CacheBench.

    CacheBench messages, time-sensitive ones included, have no gold answer to score against.
    """
    bases = [BaseQuery(f"rb:{i}", "q") for i in range(route)]
    bases += [BaseQuery(f"cb:{i}", "q", ("p",)) for i in range(cache)]
    rows = []
    for one in params:
        requests = generate_workload(bases, [BaseQuery("ts:0", "t")], one)
        paraphrases = [r.query_id for r in requests if r.kind == "paraphrase"]
        unscored = sum(not r.query_id.startswith("rb:") for r in requests)
        rows.append(
            (
                len(paraphrases) / len(requests),
                unscored / len(requests),
                len(set(paraphrases)),
            )
        )
    names = ("paraphrase_share", "without_gold_share", "questions_behind_paraphrases")
    return dict(zip(names, np.mean(rows, axis=0).tolist(), strict=True))


def draw_stream(
    skeleton: Skeleton,
    pool: Pool,
    rows: IntArray,
    rng: np.random.Generator,
    *,
    link: float = 0.0,
    false_hit: float = 0.0,
) -> Stream:
    """Fill the skeleton with questions; `link` > 0 makes easy questions the popular ones.

    The link only reorders the drawn questions, so the set of questions stays the same.
    """
    n = len(skeleton.kind)
    chosen = rng.permutation(rows)[: skeleton.n_new]
    hard = (~pool.easy[chosen]).astype(np.float64)
    spread = float(hard.std())
    if link and spread > 0.0:
        noise = rng.normal(size=len(chosen))
        order = link * (hard - hard.mean()) / spread + math.sqrt(1.0 - link**2) * noise
        chosen = chosen[np.argsort(order, kind="stable")]
    timed = rng.choice(rows, size=n)
    return Stream(
        identity=skeleton.identity,
        question=np.where(skeleton.identity >= 0, chosen[skeleton.identity], timed),
        kind=skeleton.kind,
        answer=rng.integers(pool.cost.shape[2], size=n),
        chance=rng.random(n),
        wrong=(skeleton.kind == NEW) & (rng.random(n) < false_hit),
    )


def run_cells(pool: Pool, stream: Stream, *, paraphrase_hit: float) -> Cells:
    """Answer the same stream in the four cells.

    A hit repeats the first written answer of the question. A wrong match stays wrong for later
    word-for-word repeats of that question, because the cache would find the same entry again.
    """
    n = len(stream.kind)
    usable = pool.eligible[stream.question] & (stream.kind != TIME_SENSITIVE)
    first = np.arange(n)
    asked = np.flatnonzero(usable)
    _, start, member = np.unique(stream.identity[asked], return_index=True, return_inverse=True)
    first[asked] = asked[start][member]
    found = usable & ((stream.kind != PARAPHRASE) | (stream.chance < paraphrase_hit))
    mismatched = found & stream.wrong[first]
    repeated = found & ~stream.wrong[first] & (first < np.arange(n))

    cost, score, helper = np.zeros((2, 2)), np.zeros((2, 2)), np.zeros((2, 2))
    embed, verify, route = (
        np.zeros(n) if price is None else price[stream.question]
        for price in (pool.embed, pool.verify, pool.route)
    )
    hits, easy_hits = np.zeros(2, dtype=np.int64), np.zeros(2, dtype=np.int64)
    easy = pool.easy[stream.question]
    for router in (0, 1):
        call_cost = pool.cost[stream.question, router, stream.answer]
        call_score = pool.score[stream.question, router, stream.answer]
        served = repeated & pool.cacheable[stream.question, router]
        cost[0, router], score[0, router] = call_cost.sum(), call_score.mean()
        cost[1, router] = call_cost[~(served | mismatched)].sum()
        with_cache = np.where(served, call_score[first], call_score)
        score[1, router] = np.where(mismatched, 0.0, with_cache).mean()
        hits[router] = np.sum(served | mismatched)
        easy_hits[router] = np.sum((served | mismatched) & easy)
        # The same text is served without asking the verifier (ADR-011).
        looks = usable
        if router and pool.router_first:
            looks = usable & pool.cacheable[stream.question, router]
        asks = looks & ~(served & (stream.kind == REPEAT))
        helper[1, router] = embed[looks].sum() + verify[asks].sum()
        if router:
            helper[0, router] = route.sum()
            routed = np.ones(n, dtype=bool) if pool.router_first else ~(served | mismatched)
            helper[1, router] += route[routed].sum()
    return Cells(cost, helper, score, hits, easy_hits, int(easy.sum()), int(usable.sum()))


def interaction(cost: FloatArray, score: FloatArray, *, requests: int) -> dict[str, float]:
    """How much the router's gain shrinks when the cache is on, on three scales."""
    alone, with_cache = cost[:, 0] - cost[:, 1]
    share = 1.0 - cost[:, 1] / cost[:, 0]
    gain = score[:, 1] - score[:, 0]
    return {
        "cost_per_1000": float(alone - with_cache) * 1000.0 / requests,
        "percent_points": 100.0 * float(share[0] - share[1]),
        "score_points": float(gain[0] - gain[1]),
    }


# --- Many streams ------------------------------------------------------------------


def resample_components(
    component: IntArray, rng: np.random.Generator, *, at_least: int
) -> IntArray:
    """Draw whole components with replacement and return their question rows."""
    members = [np.flatnonzero(component == c) for c in np.unique(component)]
    drawn: list[IntArray] = []
    while sum(map(len, drawn)) < at_least or len(drawn) < len(members):
        drawn.append(members[int(rng.integers(len(members)))])
    return np.concatenate(drawn)


def _spread(values: Sequence[float] | FloatArray) -> dict[str, float]:
    data = np.asarray(values, dtype=np.float64)
    low, high = np.percentile(data, [2.5, 97.5])
    return {
        "mean": float(data.mean()),
        "sd": float(data.std(ddof=1)),
        "low": float(low),
        "high": float(high),
    }


def simulate_design(
    pool: Pool,
    skeletons: Sequence[Skeleton],
    setting: Setting,
    *,
    seed: int,
    resample: bool = False,
) -> dict[str, Any]:
    """Summarise the four cells and their interaction over many streams.

    Without `resample` only the stream changes; with it the questions are drawn anew as well, so
    the spread is that of one whole experiment.
    """
    all_rows = np.arange(len(pool.easy))
    cells = []
    for i, skeleton in enumerate(skeletons):
        rng = np.random.default_rng([seed, i])
        rows = all_rows
        if resample:
            rows = resample_components(pool.component, rng, at_least=skeleton.n_new)
        stream = draw_stream(
            skeleton, pool, rows, rng, link=setting.link, false_hit=setting.false_hit
        )
        cells.append(run_cells(pool, stream, paraphrase_hit=setting.paraphrase_hit))
    requests = len(skeletons[0].kind)
    per_1000 = 1000.0 / requests
    cost = np.array([c.cost for c in cells]) * per_1000
    score = np.array([c.score for c in cells])
    hits = np.array([c.hits for c in cells])
    found = [interaction(c.cost, c.score, requests=requests) for c in cells]
    lookups = per_1000 * float(np.mean([c.lookups for c in cells]))
    saving = cost[:, 0] - cost[:, 1]
    return {
        "streams": len(cells),
        "requests": requests,
        "cost_per_1000": [[_spread(cost[:, c, r]) for r in (0, 1)] for c in (0, 1)],
        "score": [[_spread(score[:, c, r]) for r in (0, 1)] for c in (0, 1)],
        "hits_per_1000": (hits.mean(axis=0) * per_1000).tolist(),
        "lookups_per_1000": lookups,
        "easy_share_of_hits": [
            sum(int(c.easy_hits[r]) for c in cells) / max(int(hits[:, r].sum()), 1) for r in (0, 1)
        ],
        "easy_share_of_requests": sum(c.easy_requests for c in cells) / (requests * len(cells)),
        "cache_saving_per_1000": [_spread(saving[:, r]) for r in (0, 1)],
        "break_even_cost_per_lookup": (saving.mean(axis=0) / lookups).tolist(),
        "interaction": {key: _spread([f[key] for f in found]) for key in found[0]},
    }


def needed_streams(deviations: Sequence[float], *, half_width: float = 1.0) -> int | None:
    """Smallest listed number of streams whose mean is known within the half width."""
    widest = 1.96 * max(deviations)
    return next((m for m in STREAM_COUNTS if widest / math.sqrt(m) <= half_width), None)


# --- Agent pilot -------------------------------------------------------------------


def pass_probability(
    true_rate: float,
    threshold: float,
    blocks: Sequence[int],
    *,
    correlation: float,
    stops: bool,
    draws: int,
    seed: int,
) -> float:
    """Chance that the observed share of correct calls reaches the threshold.

    `blocks` holds the number of calls of each task. Calls of one task share a success rate drawn
    from a beta distribution. With `stops`, a task ends at its first wrong call.
    """
    rng = np.random.default_rng(seed)
    sizes = np.array(blocks)
    rate: FloatArray = np.full((draws, len(sizes)), true_rate)
    if correlation > 0.0:
        weight = (1.0 - correlation) / correlation
        rate = rng.beta(true_rate * weight, (1.0 - true_rate) * weight, size=rate.shape)
    if stops:
        failure = np.clip(1.0 - rate, 1e-12, 1.0)
        right = np.minimum(rng.geometric(failure) - 1, sizes)
        total = np.minimum(right + 1, sizes)
    else:
        right = rng.binomial(sizes, rate)
        total = np.broadcast_to(sizes, right.shape)
    share = right.sum(axis=1) / total.sum(axis=1)
    return float(np.mean(share >= threshold - 1e-12))


def pilot_table(draws: int) -> list[dict[str, Any]]:
    """Chance to pass each proposed threshold for a range of true rates."""
    return [
        {
            "check": check,
            "threshold": threshold,
            "calls": sum(blocks),
            "true_rate": rate,
            "correlation": correlation,
            "pass_probability": pass_probability(
                rate, threshold, blocks, correlation=correlation, stops=stops, draws=draws, seed=42
            ),
        }
        for check, (threshold, blocks, stops, rates) in PILOT_CHECKS.items()
        for rate in rates
        for correlation in CORRELATIONS
    ]


# --- Stored train answers ----------------------------------------------------------


def _by_tier(items: Sequence[RouteItem], value: Any) -> npt.NDArray[Any]:
    return np.array(
        [
            [[value(it, tier, k) for k in range(REPEATS)] for tier in DEFAULT_TIER_ORDER]
            for it in items
        ]
    )


def registered_questions(items: Sequence[RouteItem]) -> list[RouteItem]:
    """Keep what the registered workload draws from: no question with a tool schema."""
    return [item for item in items if not extract_item_tools(item)]


def _is_eligible(item: RouteItem) -> bool:
    return assess_eligibility({"messages": [{"role": "user", "content": item.prompt}]}).eligible


def lookups_without_a_chance(pool: Pool) -> list[float]:
    """Share of lookups for questions whose answer is never written, without and with the router."""
    never = 1.0 - pool.cacheable[pool.eligible].mean(axis=0)
    return [float(share) for share in never]


def answer_facts(cost: FloatArray, latency_ms: FloatArray) -> dict[str, dict[str, float]]:
    """Mean list price and median time of the stored answers; axes are question, tier, repeat."""
    return {
        tier: {
            "mean_price_cr": float(cost[:, i].mean()),
            "median_latency_ms": float(np.median(latency_ms[:, i])),
        }
        for i, tier in enumerate(DEFAULT_TIER_ORDER)
    }


def helper_prices(tokens: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Price of embedding a question and of verifying it against one of the same length."""
    verify_in = 2 * tokens + VERIFY_PROMPT_TOKENS
    verify = verify_in * VERIFY_PRICE_IN + VERIFY_ANSWER_TOKENS * VERIFY_PRICE_OUT
    return tokens * EMBED_PRICE / 1e6, verify / 1e6


def load_pools(
    args: argparse.Namespace, train: Sequence[RouteItem]
) -> tuple[dict[str, Pool], dict[str, dict[str, float]]]:
    """Build one pool per router and cascade reading, and describe the stored train answers."""
    labelled = {r["item_id"]: r for r in read_jsonl(args.labels) if r["status"] == "labeled"}
    items = registered_questions([it for it in train if it.item_id in labelled])
    repeats = {it.item_id: labelled[it.item_id]["repeat_scores_by_tier"] for it in items}
    ctx: StoreContext = build_store_context(args.config, args.models, args.store)
    calibration = json.loads(args.calibration.read_text(encoding="utf-8"))
    limit = float(calibration["cascade_threshold_selection"]["selected_threshold"])
    temperature = {
        tier: float(row["selected_temperature"])
        for tier, row in calibration["temperature_calibrations"].items()
    }

    def cost_of(item: RouteItem, tier: str, k: int) -> float:
        return _record_cost_usd(ctx.record(item, tier, k), ctx.tiers[tier])

    def is_accepted(item: RouteItem, tier: str, k: int) -> bool:
        if tier not in temperature:
            return True
        record = ctx.record(item, tier, k)
        confidence = logprob_confidence_from_record(
            item, tier, record, temperature=temperature[tier]
        )
        return confidence >= limit

    cost = _by_tier(items, cost_of)
    score = _by_tier(items, lambda it, tier, k: float(repeats[it.item_id][tier][k]))
    accepted = _by_tier(items, is_accepted)

    decisions = json.loads(args.decisions.read_text(encoding="utf-8"))["decisions"]
    rule = select_package_rule(items, repeats)
    tier_index = {tier: i for i, tier in enumerate(DEFAULT_TIER_ORDER)}
    routers = {
        "b3c": np.array([tier_index[decisions[it.item_id][0]] for it in items]),
        "rule": np.array([tier_index[rule[it.package]] for it in items]),
    }
    components = connected_component_ids(train)
    embed, verify = helper_prices(
        np.array([float(ctx.record(it, "small", 0).tokens_in) for it in items])
    )
    route = {"b3c": embed, "rule": np.zeros(len(items))}  # the rule is told the task type
    shared: dict[str, Any] = {
        "embed": embed,
        "verify": verify,
        "eligible": np.array([_is_eligible(it) for it in items]),
        "easy": np.array([labelled[it.item_id]["oracle_label"] == "small" for it in items]),
        "component": np.array([components[it.item_id] for it in items]),
    }
    pools = {}
    for router, start in routers.items():
        for cascade, flags in (("cascade_off", None), ("cascade_on", accepted)):
            first = LARGE if flags is None else 0
            both = [
                policy_answers(tier, cost, score, flags)
                for tier in (np.full(len(items), first), start)
            ]
            pools[f"{router}/{cascade}"] = Pool(
                **shared,
                route=route[router],
                cost=np.stack([p.cost for p in both], axis=1),
                score=np.stack([p.score for p in both], axis=1),
                cacheable=np.stack([p.cacheable for p in both], axis=1),
            )
    latency_ms = _by_tier(items, lambda it, tier, k: ctx.record(it, tier, k).latency_ms)
    return pools, answer_facts(cost, latency_ms)


def simulate(args: argparse.Namespace) -> dict[str, Any]:
    """Run every variant at the three registered repeat rates."""
    train, _ = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    pools, stored_answers = load_pools(args, train)
    size = len(next(iter(pools.values())).easy)
    requests = request_count(size)
    result: dict[str, Any] = {
        "test_split_read": False,
        "questions": size,
        "requests": requests,
        "streams": args.streams,
        "stored_answers": stored_answers,
        "lookups_without_a_chance": {
            name: lookups_without_a_chance(pool) for name, pool in pools.items()
        },
        "registered_mix": {
            f"{rate:.2f}": registered_mix(
                route=len(registered_questions(train)),
                cache=CACHE_QUESTIONS,
                params=[
                    WorkloadParams(REGISTERED_REQUESTS, rate, 0.50, 1.0, 0.05, args.seed + i)
                    for i in range(100)
                ],
            )
            for rate in REPEAT_RATES
        },
        "designs": {},
    }
    deviations: dict[str, list[float]] = {}
    for rate in REPEAT_RATES:
        skeletons = [
            build_skeleton(
                WorkloadParams(requests, rate, 0.50, 1.0, 0.05, args.seed + i), pool_size=size
            )
            for i in range(args.streams)
        ]
        rows: dict[str, Any] = {}
        for name, pool in pools.items():
            for variant, setting in VARIANTS.items():
                if variant != "main" and name != "b3c/cascade_off":
                    continue
                key = name if variant == "main" else f"{name}/{variant}"
                rows[key] = simulate_design(pool, skeletons, setting, seed=args.seed)
                spread = rows[key]["interaction"]["percent_points"]["sd"]
                deviations.setdefault(key, []).append(spread)
            rows[f"{name}/one_experiment"] = simulate_design(
                pool, skeletons, Setting(), seed=args.seed, resample=True
            )
        result["designs"][f"{rate:.2f}"] = rows
        logger.info("Repeat rate %.2f done", rate)
    result["needed_streams"] = {key: needed_streams(values) for key, values in deviations.items()}
    return result


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("simulate")
    _add_common(replay)
    replay.add_argument("--labels", type=Path, required=True, help="oracle_labels.jsonl")
    replay.add_argument("--decisions", type=Path, required=True, help="Out-of-fold train decisions")
    replay.add_argument("--calibration", type=Path, required=True, help="calibration_report.json")
    replay.add_argument("--streams", type=int, default=1000)
    replay.add_argument("--seed", type=int, default=42)
    pilot = commands.add_parser("pilot")
    pilot.add_argument("--draws", type=int, default=100_000)
    pilot.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    out: Path = args.out if args.command == "pilot" else args.out_dir / "interaction.json"
    if out.exists():
        logger.error("%s exists", out)
        return 1
    found = pilot_table(args.draws) if args.command == "pilot" else simulate(args)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(found, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
