"""Tests for the RQ3 cells with helper costs (`rq3_design.py`)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest
from scripts import interaction_rehearsal as rehearsal
from scripts import rq3_design as rq3

from sayzek.sim.workload import WorkloadParams

NEW, REPEAT, PARAPHRASE, TIMED = (rehearsal.KINDS.index(k) for k in rehearsal.KINDS)


def _pool(n: int = 2, *, router_cost: float = 1.0) -> rehearsal.Pool:
    """Every answer costs 10 without the router; with it, even questions cost `router_cost`."""
    cost = np.full((n, 2, 3), 10.0)
    easy = np.arange(n) % 2 == 0
    cost[easy, 1] = router_cost
    cacheable = np.ones((n, 2), dtype=bool)
    cacheable[easy, 1] = False
    return rehearsal.Pool(
        eligible=np.ones(n, dtype=bool),
        easy=easy,
        component=np.arange(n) // 2,
        cost=cost,
        score=np.full((n, 2, 3), 100.0),
        cacheable=cacheable,
        embed=np.full(n, 0.1),
        verify=np.full(n, 1.0),
        route=np.full(n, 0.01),
    )


def _stream(requests: list[tuple[int, int]]) -> rehearsal.Stream:
    question = np.array([q for q, _ in requests])
    n = len(requests)
    return rehearsal.Stream(
        identity=question,
        question=question,
        kind=np.array([kind for _, kind in requests]),
        answer=np.zeros(n, dtype=np.int64),
        chance=np.full(n, 0.5),
        wrong=np.zeros(n, dtype=bool),
    )


def test_helper_calls_are_charged_where_they_happen() -> None:
    stream = _stream([(1, NEW), (1, REPEAT), (1, PARAPHRASE), (0, NEW), (0, REPEAT), (0, TIMED)])
    cells = rehearsal.run_cells(_pool(), stream, paraphrase_hit=1.0)
    # Five lookups embed. The served word-for-word repeats skip the verifier; with the router the
    # repeat of question 0 is not served, because small answers are not written.
    assert cells.helper[1, 0] == pytest.approx(5 * 0.1 + 3 * 1.0)
    # The router embeds the requests that the cache did not answer: four of six.
    assert cells.helper[1, 1] == pytest.approx(5 * 0.1 + 4 * 1.0 + 4 * 0.01)
    assert cells.helper[0].tolist() == pytest.approx([0.0, 6 * 0.01])


def test_router_first_skips_lookups_that_can_never_hit() -> None:
    """Question 0 goes to the small model, whose answers are not written, so nobody looks."""
    stream = _stream([(1, NEW), (1, REPEAT), (0, NEW), (0, REPEAT)])
    usual, first = (
        rehearsal.run_cells(replace(_pool(), router_first=flag), stream, paraphrase_hit=1.0)
        for flag in (False, True)
    )
    assert first.cost.tolist() == usual.cost.tolist()
    assert first.hits.tolist() == usual.hits.tolist()
    assert first.helper[1, 0] == usual.helper[1, 0]
    assert usual.helper[1, 1] == pytest.approx(4 * 0.1 + 3 * 1.0 + 3 * 0.01)
    # Two lookups, one of them a word-for-word hit; the router now runs on all four requests.
    assert first.helper[1, 1] == pytest.approx(2 * 0.1 + 1 * 1.0 + 4 * 0.01)


def test_without_prices_nothing_is_charged() -> None:
    bare = replace(_pool(), embed=None, verify=None, route=None)
    cells = rehearsal.run_cells(bare, _stream([(1, NEW), (1, REPEAT)]), paraphrase_hit=1.0)
    assert not cells.helper.any()


def test_verifier_price_counts_both_messages_and_the_fixed_text() -> None:
    embed, verify = rehearsal.helper_prices(np.array([100.0]))
    assert embed[0] == pytest.approx(100 * 0.037 / 1e6)
    assert verify[0] == pytest.approx((310 * 0.567 + 2 * 1.776) / 1e6)


def test_minimum_charge_lifts_paid_calls_only() -> None:
    pool = replace(_pool(), cost=np.full((2, 2, 3), 1e-6), route=np.array([0.0, 1e-7]))
    lifted = rq3.with_minimum_charge(pool)
    assert (lifted.cost == 1e-4).all()
    assert lifted.route is not None and lifted.route.tolist() == [0.0, 1e-4]


def _summary(pool: rehearsal.Pool, link: float = 0.0) -> dict[str, object]:
    skeletons = [
        rehearsal.build_skeleton(WorkloadParams(300, 0.6, 0.5, 1.0, 0.05, s), pool_size=400)
        for s in range(20)
    ]
    return rq3.summarise(
        pool, skeletons, rehearsal.Setting(link=link), seed=1, resamples=30, inner=5
    )


def test_summary_contains_the_mean_and_both_uncertainties() -> None:
    found = _summary(_pool(400))["measures"]
    assert isinstance(found, dict)
    assert set(found) == set(rq3.MEASURES)
    share = found["percent_points"]
    assert share["question_low"] < share["mean"] < share["question_high"]
    assert 0 < share["stream_half_width"] < share["question_high"] - share["question_low"]


def test_cache_loses_money_when_it_costs_more_than_the_answers_it_saves() -> None:
    cheap = _pool(400)
    found = _summary(replace(cheap, verify=np.full(400, 50.0)))["measures"]
    assert isinstance(found, dict)
    assert (
        found["net_saving_routed"]["mean"] < 0 < _summary(cheap)["measures"]["net_saving"]["mean"]
    )  # type: ignore[index]


def test_verdict_needs_every_repeat_rate() -> None:
    def level(low: float, high: float) -> dict[str, object]:
        return {"measures": {"percent_points": {"question_low": low, "question_high": high}}}

    assert rq3.verdict([level(1, 2)] * 3) == "in the direction of the hypothesis"
    assert rq3.verdict([level(-2, -1)] * 3) == "against the hypothesis"
    assert rq3.verdict([level(1, 2), level(-1, 2), level(1, 2)]) == "not shown"


def test_designs_are_the_registered_ones() -> None:
    names = list(rq3.designs())
    assert names[:3] == ["rule/link-0.5", "rule/link+0.0", "rule/link+0.5"]
    assert {d.pool for n, d in rq3.designs().items() if "link" in n} == {
        "rule/cascade_off",
        "b3c/cascade_off",
    }
