"""Regression tests: retry-exhausted HTTP 429 failures count as transient capacity.

Stage 3b (2026-12-10 07:49 TSİ) aborted with "21 non-capacity failure(s)" although every
failure was an upstream 503 or 429 that had exhausted its per-call retries.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from tests.unit.test_collect_tiers_and_wrapper import _write_test_fixture

from sayzek.sim import CollectError, CollectResult

# Verbatim (truncated) failure entries from `collect-20261209-164842-b8b10f98`.
FAIL_503 = (
    "large/rb1-cmp-143-03/r0: HTTP 503 after 8 retries: "
    '{"error":{"message":"Upstream model is at capacity; retry after a short delay.",'
    '"type":"service_unavailable_error","param":null,"code":"upstream_overloaded"}}'
)
FAIL_429 = (
    "large/rb1-num-019-06/r0: HTTP 429 after 8 retries: "
    '{"error":{"message":"Upstream provider rate limit or token quota exceeded.",'
    '"type":"rate_limit_error","param":null,"code":"upstream_rate_limited"}}'
)
FAIL_429_BUDGET = (
    "large/rb1-num-019-02/r1: HTTP 429 after 7 retries (next wait 67.25s exceeds "
    'max_total_wait_s=300.00s): {"error":{"message":"Upstream provider rate limit or token '
    'quota exceeded.","type":"rate_limit_error","param":null,"code":"upstream_rate_limited"}}'
)
FAIL_400 = 'large/rb1-cmp-001-01/r0: HTTP 400: {"error":{"message":"bad request"}}'


def _result(*, written: int, failures: list[str]) -> CollectResult:
    return CollectResult(
        revisions={"large": "glm-5.3@zai/glm-5.3-fp8"},
        written=written,
        failed=len(failures),
        failures=failures,
    )


@pytest.mark.parametrize(
    "failures",
    [
        [FAIL_429],
        [FAIL_429_BUDGET],
        [FAIL_503, FAIL_429, FAIL_429_BUDGET],
    ],
)
def test_classify_treats_retry_exhausted_429_as_capacity(failures: list[str]) -> None:
    """Failures made only of 429/503 retry exhaustion are capacity, not hard errors."""
    from scripts.collect_resilient import classify_collect_result

    outcome, _ = classify_collect_result(_result(written=5, failures=failures))
    assert outcome == "capacity"


def test_classify_mixed_429_and_non_capacity_failure_is_error() -> None:
    """A single genuine non-capacity failure still aborts the wrapper."""
    from scripts.collect_resilient import classify_collect_result

    outcome, reason = classify_collect_result(
        _result(written=5, failures=[FAIL_429, FAIL_503, FAIL_400])
    )
    assert outcome == "error"
    assert reason == "3 non-capacity failure(s)"


def test_is_capacity_collect_error_accepts_raised_429() -> None:
    """A raised probe-level 429 `CollectError` is retried like a 503."""
    from scripts.collect_resilient import is_capacity_collect_error

    exc = CollectError(
        "HTTP 429 after 8 retries: upstream_rate_limited", status_code=429, retries=8
    )
    assert is_capacity_collect_error(exc) is True
    assert is_capacity_collect_error(CollectError("HTTP 400 bad", status_code=400)) is False


def test_persistent_429_is_bounded_by_stall_budget(tmp_path: Path) -> None:
    """Endless 429 (e.g. an upstream daily quota) backs off and exits 2, never loops forever."""
    from scripts.collect_resilient import run_resilient_collection

    cfg_path, env_path, _, _, _ = _write_test_fixture(tmp_path)
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    raw["collect"]["wrapper_wait_s"] = 5.0
    raw["collect"]["wrapper_max_wait_s"] = 20.0
    raw["collect"]["wrapper_max_stall_s"] = 20.0
    cfg_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    def runner(*_a: Any, **_kw: Any) -> Path:
        raise CollectError("HTTP 429 after 8 retries: upstream_rate_limited", status_code=429)

    sleeps: list[float] = []
    clock = [0.0]

    def fake_sleep(sec: float) -> None:
        sleeps.append(sec)
        clock[0] += sec

    summary = run_resilient_collection(
        cfg_path, env_file=env_path, runner=runner, sleep=fake_sleep, monotonic=lambda: clock[0]
    )
    assert summary.stop_reason == "capacity_stall_exceeded"
    assert summary.exit_code == 2
    assert sleeps == [5.0, 10.0]


def test_wrapper_resumes_after_mixed_429_503_pass_and_completes(tmp_path: Path) -> None:
    """Reproduces Stage 3b: mixed 429/503 tail failures sleep `wrapper_wait_s` and resume."""
    from scripts.collect_resilient import run_resilient_collection

    cfg_path, env_path, _, _, _ = _write_test_fixture(tmp_path)
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    raw["collect"]["wrapper_wait_s"] = 300.0
    cfg_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    outcomes = [
        _result(written=2608, failures=[FAIL_503, FAIL_429, FAIL_429_BUDGET]),
        _result(written=3, failures=[]),
    ]
    calls = 0

    def runner(*_a: Any, **_kw: Any) -> Path:
        nonlocal calls
        res = outcomes[calls]
        calls += 1
        run_dir = tmp_path / f"run-{calls}"
        run_dir.mkdir()
        (run_dir / "collect_result.json").write_text(res.model_dump_json(), encoding="utf-8")
        return run_dir

    sleeps: list[float] = []
    summary = run_resilient_collection(
        cfg_path, env_file=env_path, runner=runner, sleep=sleeps.append
    )
    assert summary.stop_reason == "complete"
    assert summary.exit_code == 0
    assert summary.attempts == 2
    assert sleeps == [300.0]
