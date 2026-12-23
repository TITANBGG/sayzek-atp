"""Tests for the rehearsal of the cache and router experiment (`interaction_rehearsal.py`)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from scripts import interaction_rehearsal as rehearsal

from sayzek.sim import RouteItem
from sayzek.sim.workload import WorkloadParams
from sayzek.sim.workload_pools import route_bases

NEW, REPEAT, PARAPHRASE, TIMED = (rehearsal.KINDS.index(k) for k in rehearsal.KINDS)


def _pool() -> rehearsal.Pool:
    """Question 0 and 1 may be cached, 2 may not; the router sends 1 to the small model."""
    large, small = 10.0, 1.0
    cost = np.array([[large, large], [large, small], [large, large]])
    score = np.array([[100.0, 100.0], [100.0, 0.0], [100.0, 100.0]])
    return rehearsal.Pool(
        eligible=np.array([True, True, False]),
        easy=np.array([False, True, False]),
        component=np.array([0, 1, 2]),
        cost=np.repeat(cost[:, :, None], 3, axis=2),
        score=np.repeat(score[:, :, None], 3, axis=2),
        cacheable=np.array([[True, True], [True, False], [True, True]]),
    )


def _stream(requests: list[tuple[int, int]], *, wrong: tuple[int, ...] = ()) -> rehearsal.Stream:
    question = np.array([q for q, _ in requests])
    n = len(requests)
    return rehearsal.Stream(
        identity=question,
        question=question,
        kind=np.array([kind for _, kind in requests]),
        answer=np.zeros(n, dtype=np.int64),
        chance=np.full(n, 0.5),
        wrong=np.isin(np.arange(n), wrong),
    )


def test_kinds_follow_the_generator() -> None:
    assert rehearsal.KINDS == ("new", "repeat", "paraphrase", "time_sensitive")


def test_cache_answers_repeats_of_written_answers_only() -> None:
    stream = _stream([(0, NEW), (0, REPEAT), (1, NEW), (1, REPEAT), (2, NEW), (2, REPEAT)])
    cells = rehearsal.run_cells(_pool(), stream, paraphrase_hit=1.0)
    # cost[cache][router]: the small answer of question 1 is not written, question 2 may not enter
    assert cells.cost.tolist() == [[60.0, 42.0], [40.0, 32.0]]
    assert cells.hits.tolist() == [2, 1]
    assert cells.lookups == 4


def test_counts_the_lookups_that_can_never_hit() -> None:
    """With the router, question 1 goes to the small model and its answer is never written."""
    assert rehearsal.lookups_without_a_chance(_pool()) == [0.0, 0.5]


def test_describes_the_stored_answers_of_each_tier() -> None:
    cost = np.array([[[1.0, 3.0], [2.0, 2.0], [5.0, 7.0]], [[2.0, 2.0], [2.0, 2.0], [6.0, 6.0]]])
    latency = 10 * cost
    latency[0, 0, 1] = 900.0  # one slow answer moves the mean, not the median
    facts = rehearsal.answer_facts(cost, latency)
    assert list(facts) == ["small", "medium", "large"]
    assert facts["small"] == {"mean_price_cr": 2.0, "median_latency_ms": 20.0}
    assert facts["large"] == {"mean_price_cr": 6.0, "median_latency_ms": 60.0}


def test_paraphrase_hits_only_below_its_chance() -> None:
    stream = _stream([(0, NEW), (0, PARAPHRASE)])
    assert rehearsal.run_cells(_pool(), stream, paraphrase_hit=0.6).hits.tolist() == [1, 1]
    assert rehearsal.run_cells(_pool(), stream, paraphrase_hit=0.4).hits.tolist() == [0, 0]


def test_time_sensitive_requests_never_touch_the_cache() -> None:
    stream = _stream([(0, TIMED), (0, REPEAT), (0, TIMED)])
    cells = rehearsal.run_cells(_pool(), stream, paraphrase_hit=1.0)
    assert (cells.hits.tolist(), cells.lookups) == ([0, 0], 1)


def test_a_hit_repeats_the_first_answer() -> None:
    pool = _pool()
    pool.score[0, :, 1] = 0.0  # the second stored answer is wrong
    stream = _stream([(0, NEW), (0, REPEAT)])
    second = rehearsal.Stream(**{**vars(stream), "answer": np.array([1, 0])})
    cells = rehearsal.run_cells(pool, second, paraphrase_hit=1.0)
    assert cells.score.tolist() == [[50.0, 50.0], [0.0, 0.0]]


def test_a_wrong_match_stays_wrong_for_the_same_question() -> None:
    stream = _stream([(0, NEW), (0, REPEAT), (0, PARAPHRASE)], wrong=(0,))
    cells = rehearsal.run_cells(_pool(), stream, paraphrase_hit=0.4)
    # the new request and its repeat get another question's answer, the paraphrase misses
    assert cells.hits.tolist() == [2, 2]
    assert cells.cost[1].tolist() == [10.0, 10.0]
    assert cells.score[1].tolist() == pytest.approx([100 / 3, 100 / 3])


def test_share_of_easy_questions_among_the_hits() -> None:
    stream = _stream([(0, NEW), (1, NEW), (0, REPEAT), (1, REPEAT), (1, REPEAT)])
    cells = rehearsal.run_cells(_pool(), stream, paraphrase_hit=1.0)
    assert cells.easy_hits.tolist() == [2, 0]
    assert cells.easy_requests == 3


def test_interaction_is_zero_only_on_the_scale_that_ignores_volume() -> None:
    """A cache that removes half of every kind of request keeps the router's share."""
    cost = np.array([[100.0, 40.0], [50.0, 20.0]])
    score = np.array([[90.0, 88.0], [90.0, 88.0]])
    found = rehearsal.interaction(cost, score, requests=100)
    assert found["cost_per_1000"] == pytest.approx(300.0)
    assert found["percent_points"] == pytest.approx(0.0)
    assert found["score_points"] == pytest.approx(0.0)


def test_interaction_is_positive_when_the_cache_takes_the_easy_requests() -> None:
    found = rehearsal.interaction(
        np.array([[100.0, 40.0], [50.0, 30.0]]), np.zeros((2, 2)), requests=100
    )
    assert found["percent_points"] == pytest.approx(20.0)


def test_skeleton_keeps_the_registered_rates() -> None:
    params = WorkloadParams(1300, 0.4, 0.5, 1.0, 0.05, 42)
    skeleton = rehearsal.build_skeleton(params, pool_size=1119)
    assert len(skeleton.kind) == 1300
    timed = skeleton.kind == TIMED
    assert np.mean(timed) == pytest.approx(0.05, abs=0.02)
    assert (skeleton.identity[timed] == -1).all()
    first_seen = skeleton.identity[skeleton.kind == NEW]
    assert first_seen.tolist() == list(range(skeleton.n_new))
    assert np.mean(skeleton.kind[~timed] != NEW) == pytest.approx(0.4, abs=0.05)


def test_registered_length_rule() -> None:
    assert rehearsal.request_count(959) == 1100
    assert rehearsal.request_count(1546) == 1500


def test_questions_are_those_of_the_registered_pool() -> None:
    """The registered workload leaves out questions that carry tool schemas."""
    tools = {"tools": [{"type": "function", "function": {"name": "f", "parameters": {}}}]}
    items = [
        RouteItem(
            item_id=item_id,
            package="agent" if spec else "numeric",
            prompt="Kaç eder?",
            gold_answer="1",
            scorer_type="numeric",
            template_id="t",
            source_group_id=item_id,
            agent_spec=spec,
        )
        for item_id, spec in (("a", tools), ("b", None), ("c", None))
    ]
    kept = rehearsal.registered_questions(items)
    assert [item.item_id for item in kept] == ["b", "c"]
    assert [f"rb:{item.item_id}" for item in kept] == [b.query_id for b in route_bases(items)]


def test_registered_stream_counts_the_requests_without_a_gold_answer() -> None:
    """Paraphrases and time-sensitive messages come from CacheBench, which has no answers."""
    params = [WorkloadParams(1500, 0.6, 0.5, 1.0, 0.05, seed) for seed in range(5)]
    found = rehearsal.registered_mix(route=1283, cache=250, params=params)
    paraphrases = 0.95 * 0.6 * 0.5
    assert found["paraphrase_share"] == pytest.approx(paraphrases, abs=0.02)
    assert found["without_gold_share"] > found["paraphrase_share"] + 0.04
    assert found["questions_behind_paraphrases"] < 250
    only_route = rehearsal.registered_mix(
        route=1283, cache=0, params=[replace(p, paraphrase_rate=0.0) for p in params]
    )
    assert only_route["without_gold_share"] == pytest.approx(0.05, abs=0.02)


def _wide_pool(n: int) -> rehearsal.Pool:
    ones = np.ones((n, 2, 3))
    return rehearsal.Pool(
        eligible=np.ones(n, dtype=bool),
        easy=np.arange(n) % 2 == 0,
        component=np.arange(n) // 4,
        cost=ones,
        score=ones,
        cacheable=np.ones((n, 2), dtype=bool),
    )


def test_link_reorders_the_same_questions() -> None:
    pool = _wide_pool(400)
    skeleton = rehearsal.build_skeleton(WorkloadParams(300, 0.4, 0.5, 1.0, 0.05, 1), pool_size=400)

    def easy_share_of_popular(link: float) -> float:
        rng = np.random.default_rng(3)
        stream = rehearsal.draw_stream(skeleton, pool, np.arange(400), rng, link=link)
        asked = {int(i): int(q) for i, q in zip(stream.identity, stream.question, strict=True)}
        used.append({q for i, q in asked.items() if i >= 0})
        return float(np.mean([pool.easy[asked[i]] for i in range(40)]))

    used: list[set[int]] = []
    assert easy_share_of_popular(0.9) > 0.8
    assert easy_share_of_popular(-0.9) < 0.2
    assert used[0] == used[1]


def test_resampling_draws_whole_components() -> None:
    pool = _wide_pool(40)
    rows = rehearsal.resample_components(pool.component, np.random.default_rng(0), at_least=58)
    assert len(rows) >= 58
    counts = np.bincount(rows, minlength=40).reshape(10, 4)
    assert (counts == counts[:, :1]).all()


def test_needed_streams_uses_the_widest_rate() -> None:
    assert rehearsal.needed_streams([0.4, 0.5]) == 1
    assert rehearsal.needed_streams([0.4, 2.0]) == 20
    assert rehearsal.needed_streams([100.0]) is None


def test_pilot_pass_probability_matches_the_binomial() -> None:
    """Without correlation and early stops the ratio test is a plain binomial."""
    blocks = [2] * 10
    found = rehearsal.pass_probability(
        0.9, 0.9, blocks, correlation=0.0, stops=False, draws=200_000, seed=1
    )
    assert found == pytest.approx(0.9**20 + 20 * 0.1 * 0.9**19 + 190 * 0.01 * 0.9**18, abs=0.005)


def test_a_task_that_stops_at_its_first_error_counts_one_wrong_call() -> None:
    """A task of two calls ends as 2/2 (0.49), 1/2 (0.21) or 0/1 (0.30) at a rate of 0.7."""
    found = rehearsal.pass_probability(
        0.7, 0.6, [2, 2], correlation=0.0, stops=True, draws=200_000, seed=1
    )
    # 4/4, 3/4 and 2/3 pass; without the early stop 2/3 would be 2/4 and fail
    assert found == pytest.approx(0.49**2 + 2 * 0.49 * 0.21 + 2 * 0.49 * 0.30, abs=0.005)


def test_correlated_calls_make_the_pilot_less_certain() -> None:
    def chance(correlation: float) -> float:
        return rehearsal.pass_probability(
            0.96, 0.9, [4] * 20, correlation=correlation, stops=False, draws=20_000, seed=1
        )

    assert chance(0.3) < chance(0.1) < chance(0.0)


def test_policy_without_cascade_uses_the_chosen_tier() -> None:
    cost = np.array([[[1.0] * 3, [2.0] * 3, [9.0] * 3]] * 2)
    policy = rehearsal.policy_answers(np.array([0, 2]), cost, 10 * cost, None)
    assert policy.cost[:, 0].tolist() == [1.0, 9.0]
    assert policy.score[:, 0].tolist() == [10.0, 90.0]
    assert policy.cacheable.tolist() == [False, True]


def test_policy_with_cascade_pays_every_tier_until_one_is_accepted() -> None:
    cost = np.array([[[1.0] * 3, [2.0] * 3, [9.0] * 3]])
    accepted = np.zeros((1, 3, 3), dtype=bool)
    accepted[0, 0, 0] = accepted[0, 1, 1] = True
    policy = rehearsal.policy_answers(np.array([0]), cost, 10 * cost, accepted)
    assert policy.cost.tolist() == [[1.0, 3.0, 12.0]]
    assert policy.score.tolist() == [[10.0, 20.0, 90.0]]
    assert policy.cacheable.tolist() == [True]
    from_medium = rehearsal.policy_answers(np.array([1]), cost, 10 * cost, accepted)
    assert from_medium.cost.tolist() == [[11.0, 2.0, 11.0]]


def _routed_pool(n: int) -> rehearsal.Pool:
    """The router makes easy questions ten times cheaper; every answer may be written."""
    pool = _wide_pool(n)
    cost = pool.cost.copy()
    cost[pool.easy, 1] = 0.1
    return rehearsal.Pool(**{**vars(pool), "cost": cost})


def _skeletons(rate: float) -> list[rehearsal.Skeleton]:
    return [
        rehearsal.build_skeleton(WorkloadParams(300, rate, 0.5, 1.0, 0.05, seed), pool_size=400)
        for seed in range(40)
    ]


def test_independent_popularity_leaves_the_router_share_alone() -> None:
    pool = _routed_pool(400)
    low, high = (
        rehearsal.simulate_design(pool, _skeletons(rate), rehearsal.Setting(1.0), seed=1)
        for rate in (0.2, 0.6)
    )
    for found in (low, high):
        assert abs(found["interaction"]["percent_points"]["mean"]) < 1.5
    assert (
        high["interaction"]["cost_per_1000"]["mean"] > low["interaction"]["cost_per_1000"]["mean"]
    )
    assert high["hits_per_1000"][1] > low["hits_per_1000"][1]


def test_popular_easy_questions_shrink_the_router_share() -> None:
    pool = _routed_pool(400)
    easy, hard = (
        rehearsal.simulate_design(pool, _skeletons(0.6), rehearsal.Setting(1.0, link), seed=1)
        for link in (0.9, -0.9)
    )
    assert easy["interaction"]["percent_points"]["mean"] > 5
    assert hard["interaction"]["percent_points"]["mean"] < -5
    assert easy["easy_share_of_hits"][0] > easy["easy_share_of_requests"] + 0.1


def test_resampled_questions_widen_the_interval() -> None:
    pool = _routed_pool(400)
    fixed, resampled = (
        rehearsal.simulate_design(
            pool, _skeletons(0.6), rehearsal.Setting(1.0), seed=1, resample=resample
        )["cost_per_1000"][0][1]["sd"]
        for resample in (False, True)
    )
    assert resampled > fixed


def test_pilot_command_writes_a_new_file_only(tmp_path: Path) -> None:
    out = tmp_path / "pilot.json"
    command = ["pilot", "--out", str(out), "--draws", "200"]
    assert rehearsal.main(command) == 0
    table = json.loads(out.read_text("utf-8"))
    assert {row["check"] for row in table} == {"valid_tool_calls", "step_label"}
    assert rehearsal.main(command) == 1
