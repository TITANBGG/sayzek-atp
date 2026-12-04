"""T08 (Faz 2.6): the parametric workload generator's measured stats match its parameters.

Pools are synthetic; real pools (RouteBench dev questions, CacheBench positives) arrive with 2.1.
"""

import pytest

from sayzek.sim.workload import (
    BaseQuery,
    WorkloadParams,
    estimate_zipf_exponent,
    generate_workload,
    measure_workload,
)


def _bases(n: int, *, paraphrased_every: int = 1) -> list[BaseQuery]:
    return [
        BaseQuery(
            query_id=f"q{i}",
            text=f"soru {i}",
            paraphrases=(f"soru {i} başka biçimde",) if i % paraphrased_every == 0 else (),
        )
        for i in range(n)
    ]


TIME_POOL = [BaseQuery(query_id=f"t{i}", text=f"bugün kur {i}?") for i in range(50)]


def _params(**overrides: float | int) -> WorkloadParams:
    values: dict[str, float | int] = {
        "n_requests": 20_000,
        "repeat_rate": 0.5,
        "paraphrase_rate": 0.3,
        "zipf_s": 1.0,
        "time_sensitive_rate": 0.1,
        "seed": 7,
    }
    values.update(overrides)
    return WorkloadParams(**values)  # type: ignore[arg-type]


def test_measured_stats_match_parameters() -> None:
    params = _params()
    stream = generate_workload(_bases(12_000), TIME_POOL, params)
    stats = measure_workload(stream)
    assert stats.n_requests == params.n_requests
    assert stats.time_sensitive_rate == pytest.approx(params.time_sensitive_rate, abs=0.01)
    assert stats.repeat_rate == pytest.approx(params.repeat_rate, abs=0.015)
    assert stats.paraphrase_rate == pytest.approx(params.paraphrase_rate, abs=0.015)
    assert stats.zipf_s == pytest.approx(params.zipf_s, abs=0.1)


@pytest.mark.parametrize("zipf_s", [0.0, 0.6, 1.4])
def test_zipf_exponent_is_recovered(zipf_s: float) -> None:
    params = _params(zipf_s=zipf_s, n_requests=15_000)
    stats = measure_workload(generate_workload(_bases(12_000), TIME_POOL, params))
    assert stats.zipf_s == pytest.approx(zipf_s, abs=0.1)


def test_same_seed_same_stream_and_different_seed_differs() -> None:
    params = _params(n_requests=500)
    first = generate_workload(_bases(600), TIME_POOL, params)
    assert first == generate_workload(_bases(600), TIME_POOL, params)
    other = generate_workload(_bases(600), TIME_POOL, _params(n_requests=500, seed=8))
    assert first != other


def test_requests_reference_only_earlier_queries_and_their_paraphrases() -> None:
    bases = {b.query_id: b for b in _bases(600)}
    stream = generate_workload(list(bases.values()), TIME_POOL, _params(n_requests=1_000))
    seen: set[str] = set()
    for req in stream:
        if req.kind == "time_sensitive":
            assert req.query_id.startswith("t")
            continue
        base = bases[req.query_id]
        if req.kind == "new":
            assert req.query_id not in seen
            assert req.text == base.text
            seen.add(req.query_id)
        else:
            assert req.query_id in seen
            assert req.zipf_rank is not None and req.zipf_candidates is not None
            assert 1 <= req.zipf_rank <= req.zipf_candidates
            expected = base.paraphrases if req.kind == "paraphrase" else (base.text,)
            assert req.text in expected


def test_paraphrase_targets_only_queries_that_have_paraphrases() -> None:
    """Half the bases lack a paraphrase; the requested rate must still be met."""
    stream = generate_workload(
        _bases(12_000, paraphrased_every=2), TIME_POOL, _params(time_sensitive_rate=0.0)
    )
    stats = measure_workload(stream)
    assert stats.paraphrase_rate == pytest.approx(0.3, abs=0.015)
    assert stats.time_sensitive_rate == 0.0


def test_no_repeat_stream_is_all_new() -> None:
    stream = generate_workload(
        _bases(300), [], _params(n_requests=300, repeat_rate=0.0, time_sensitive_rate=0.0)
    )
    assert {r.kind for r in stream} == {"new"}
    stats = measure_workload(stream)
    assert stats.repeat_rate == 0.0
    assert stats.paraphrase_rate is None
    assert stats.zipf_s is None


def test_exhausted_catalog_is_an_error_not_a_silent_repeat() -> None:
    with pytest.raises(ValueError, match="exhausted"):
        generate_workload(_bases(10), [], _params(n_requests=100, time_sensitive_rate=0.0))


@pytest.mark.parametrize(
    "overrides",
    [
        {"n_requests": 0},
        {"repeat_rate": 1.2},
        {"paraphrase_rate": -0.1},
        {"time_sensitive_rate": 1.0},
        {"zipf_s": -1.0},
    ],
)
def test_invalid_parameters_are_rejected(overrides: dict[str, float | int]) -> None:
    with pytest.raises(ValueError):
        _params(**overrides)


def test_missing_pools_are_rejected() -> None:
    with pytest.raises(ValueError, match="time-sensitive"):
        generate_workload(_bases(100), [], _params(n_requests=50))
    no_paraphrase = [BaseQuery(query_id="a", text="a")]
    with pytest.raises(ValueError, match="paraphrase"):
        generate_workload(no_paraphrase, TIME_POOL, _params(n_requests=50))
    with pytest.raises(ValueError, match="duplicate"):
        generate_workload(
            [BaseQuery("a", "a"), BaseQuery("a", "b")],
            TIME_POOL,
            _params(n_requests=5, paraphrase_rate=0.0),
        )


def test_measure_rejects_empty_stream() -> None:
    with pytest.raises(ValueError):
        measure_workload([])


def test_zipf_estimator_on_hand_made_events() -> None:
    """Always picking rank 1 among many candidates pushes the estimate to the upper bound."""
    assert estimate_zipf_exponent([(1, 50)] * 200) == pytest.approx(5.0, abs=1e-3)
    assert estimate_zipf_exponent([]) is None
