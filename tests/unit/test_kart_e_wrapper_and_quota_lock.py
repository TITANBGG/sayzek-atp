"""TDD tests for Kart E: exponential backoff, progress reset, stall cap, quota wait, and lock."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from tests.unit.test_collect_tiers_and_wrapper import _write_test_fixture

from sayzek.sim import CollectError, CollectResult, RevisionDriftError

FIXED_NOW = datetime(2026, 12, 6, 21, 0, 0, tzinfo=UTC)


def _write_collect_result(run_dir: Path, result: CollectResult) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "collect_result.json").write_text(result.model_dump_json(), encoding="utf-8")
    return run_dir


def _set_wrapper_cfg(
    cfg_path: Path,
    *,
    wrapper_wait_s: float,
    wrapper_max_wait_s: float,
    wrapper_max_stall_s: float,
) -> None:
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    raw["collect"]["wrapper_wait_s"] = wrapper_wait_s
    raw["collect"]["wrapper_max_wait_s"] = wrapper_max_wait_s
    raw["collect"]["wrapper_max_stall_s"] = wrapper_max_stall_s
    raw["collect"].pop("wrapper_max_attempts", None)
    cfg_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")


def test_resilient_wrapper_resets_backoff_and_stall_on_progress(tmp_path: Path) -> None:
    """Writing `written > 0` resets exponential counter `k=0` and the stall timer."""
    from scripts.collect_resilient import run_resilient_collection

    cfg_path, env_path, _, _, _ = _write_test_fixture(tmp_path)
    _set_wrapper_cfg(
        cfg_path, wrapper_wait_s=10.0, wrapper_max_wait_s=40.0, wrapper_max_stall_s=60.0
    )

    outcomes = [
        CollectResult(
            revisions={"small": "s"},
            written=0,
            stopped_for_capacity=True,
            capacity_stop_reason="capacity_wait_exceeded_max_total_wait",
        ),
        CollectResult(
            revisions={"small": "s"},
            written=0,
            stopped_for_capacity=True,
            capacity_stop_reason="capacity_wait_exceeded_max_total_wait",
        ),
        CollectResult(
            revisions={"small": "s"},
            written=3,
            stopped_for_capacity=True,
            capacity_stop_reason="capacity_wait_exceeded_max_total_wait",
        ),
        CollectResult(
            revisions={"small": "s"},
            written=0,
            stopped_for_capacity=True,
            capacity_stop_reason="capacity_wait_exceeded_max_total_wait",
        ),
        CollectResult(revisions={"small": "s"}, written=2),
    ]
    call_idx = 0

    def runner(*_a: Any, **_kw: Any) -> Path:
        nonlocal call_idx
        res = outcomes[call_idx]
        call_idx += 1
        return _write_collect_result(tmp_path / f"run-{call_idx}", res)

    sleeps: list[float] = []
    clock = [0.0]

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    summary = run_resilient_collection(
        cfg_path,
        env_file=env_path,
        runner=runner,
        sleep=fake_sleep,
        monotonic=lambda: clock[0],
    )
    assert summary.exit_code == 0
    assert summary.stop_reason == "complete"
    assert summary.attempts == 5
    # 10 (k=0), 20 (k=1), progress reset -> 10 (k=0), 20 (k=1).
    assert sleeps == [10.0, 20.0, 10.0, 20.0]


def test_resilient_wrapper_exponential_cap_and_stall_exit_code_2(tmp_path: Path) -> None:
    """Exponential sleep is capped at `wrapper_max_wait_s` and exits 2 once stall budget is hit."""
    from scripts.collect_resilient import run_resilient_collection

    cfg_path, env_path, _, _, _ = _write_test_fixture(tmp_path)
    _set_wrapper_cfg(
        cfg_path, wrapper_wait_s=10.0, wrapper_max_wait_s=25.0, wrapper_max_stall_s=60.0
    )

    def cap_runner(*_a: Any, **_kw: Any) -> Path:
        raise CollectError("HTTP 503 upstream_overloaded", status_code=503, capacity_trip=True)

    sleeps: list[float] = []
    clock = [0.0]

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    summary = run_resilient_collection(
        cfg_path,
        env_file=env_path,
        runner=cap_runner,
        sleep=fake_sleep,
        monotonic=lambda: clock[0],
    )
    assert summary.exit_code == 2
    assert summary.stop_reason == "capacity_stall_exceeded"
    # Sleeps: 10 (k=0), 20 (k=1), 25 (k=2, capped from 40). Cumulative stall = 55; next 25 > 60.
    assert sleeps == [10.0, 20.0, 25.0]
    assert summary.attempts == 4


def test_resilient_wrapper_revision_drift_exit_code_3(tmp_path: Path) -> None:
    """RevisionDriftError must exit with code 3 immediately."""
    from scripts.collect_resilient import run_resilient_collection

    cfg_path, env_path, _, _, _ = _write_test_fixture(tmp_path)
    _set_wrapper_cfg(
        cfg_path, wrapper_wait_s=5.0, wrapper_max_wait_s=20.0, wrapper_max_stall_s=60.0
    )

    def drift_runner(*_a: Any, **_kw: Any) -> Path:
        raise RevisionDriftError("Probe revision changed for large tier")

    sleeps: list[float] = []
    summary = run_resilient_collection(
        cfg_path, env_file=env_path, runner=drift_runner, sleep=sleeps.append
    )
    assert summary.exit_code == 3
    assert summary.stop_reason == "revision_drift"
    assert summary.attempts == 1
    assert sleeps == []


def test_resilient_wrapper_wait_for_quota_reset_and_cli_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--wait-for-quota-reset` sleeps until `next_quota_reset_at` and resumes cleanly."""
    from scripts.collect_resilient import main as wrapper_main
    from scripts.collect_resilient import run_resilient_collection

    cfg_path, env_path, _, _, _ = _write_test_fixture(tmp_path)
    _set_wrapper_cfg(
        cfg_path, wrapper_wait_s=10.0, wrapper_max_wait_s=20.0, wrapper_max_stall_s=30.0
    )

    now_box = [FIXED_NOW]
    reset_at = FIXED_NOW + timedelta(seconds=120)
    seen_quotas: list[int | None] = []
    calls = 0

    def quota_then_ok_runner(
        _c_path: Path,
        *,
        env_file: Path = Path(".env"),
        quota_used_today: int | None = None,
        tiers_filter: tuple[str, ...] | None = None,
    ) -> Path:
        nonlocal calls
        _ = (env_file, tiers_filter)
        calls += 1
        seen_quotas.append(quota_used_today)
        if calls == 1:
            return _write_collect_result(
                tmp_path / "run-quota",
                CollectResult(
                    revisions={"small": "s"},
                    stopped_for_quota=True,
                    quota_stop_reason="daily_quota_reached",
                    next_quota_reset_at=reset_at.isoformat(),
                ),
            )
        return _write_collect_result(
            tmp_path / "run-ok", CollectResult(revisions={"small": "s"}, written=2)
        )

    # Without flag -> stops with exit code 4.
    sleeps_off: list[float] = []
    s_off = run_resilient_collection(
        cfg_path,
        env_file=env_path,
        quota_used_today=500,
        runner=quota_then_ok_runner,
        sleep=sleeps_off.append,
        now=lambda: now_box[0],
        wait_for_quota_reset=False,
    )
    assert s_off.exit_code == 4
    assert s_off.stop_reason == "quota"
    assert sleeps_off == []

    # With wait_for_quota_reset=True -> waits 120s (outside stall budget!) and resumes.
    calls = 0
    seen_quotas.clear()
    sleeps_on: list[float] = []
    clock = [0.0]

    def fake_sleep(sec: float) -> None:
        sleeps_on.append(sec)
        clock[0] += sec
        now_box[0] = now_box[0] + timedelta(seconds=sec)

    s_on = run_resilient_collection(
        cfg_path,
        env_file=env_path,
        quota_used_today=500,
        runner=quota_then_ok_runner,
        sleep=fake_sleep,
        now=lambda: now_box[0],
        monotonic=lambda: clock[0],
        wait_for_quota_reset=True,
    )
    assert s_on.exit_code == 0
    assert s_on.stop_reason == "complete"
    assert sleeps_on == [120.0]
    assert seen_quotas == [500, None]

    # Verify CLI flag wiring (`--wait-for-quota-reset`).
    monkeypatch.setattr(
        "scripts.collect_resilient.run_resilient_collection",
        lambda *_a, **kw: (
            pytest.fail("unexpected")
            if not kw.get("wait_for_quota_reset")
            else type("S", (), {"exit_code": 0})()
        ),
    )
    assert wrapper_main([str(cfg_path), "--wait-for-quota-reset"]) == 0


def test_two_processes_concurrent_quota_writes_no_lost_updates(tmp_path: Path) -> None:
    """Two concurrent processes preserve every quota update via lockfile + `os.replace`."""
    quota_path = tmp_path / "evren-quota.json"
    go_flag = tmp_path / "go.flag"
    n_updates = 40
    per_update = 12.5

    worker_code = (
        "import time, sys\n"
        "from datetime import UTC, datetime\n"
        "from pathlib import Path\n"
        "from sayzek.sim.collect import QuotaPolicy, _QuotaTracker\n"
        "qpath = Path(sys.argv[1])\n"
        "go = Path(sys.argv[2])\n"
        "n = int(sys.argv[3])\n"
        "amt = float(sys.argv[4])\n"
        "now_utc = datetime(2026, 12, 6, 21, 0, 0, tzinfo=UTC)\n"
        "policy = QuotaPolicy(daily_token_quota=10_000_000, quota_state_path=qpath)\n"
        "tracker = _QuotaTracker(policy, "
        "now_utc, n_items=10, concurrency=1, max_tokens=256)\n"
        "while not go.exists():\n"
        "    time.sleep(0.01)\n"
        "for _ in range(n):\n"
        "    tracker.record_usage(10, amt, now_utc)\n"
    )
    p1 = subprocess.Popen(
        [
            sys.executable,
            "-c",
            worker_code,
            str(quota_path),
            str(go_flag),
            str(n_updates),
            str(per_update),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    p2 = subprocess.Popen(
        [
            sys.executable,
            "-c",
            worker_code,
            str(quota_path),
            str(go_flag),
            str(n_updates),
            str(per_update),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    go_flag.write_text("go", encoding="utf-8")
    out1, err1 = p1.communicate(timeout=60)
    out2, err2 = p2.communicate(timeout=60)
    assert p1.returncode == 0, f"p1 failed: {out1}\n{err1}"
    assert p2.returncode == 0, f"p2 failed: {out2}\n{err2}"

    payload = json.loads(quota_path.read_text(encoding="utf-8"))
    assert payload["used_today_tokens"] == pytest.approx(2 * n_updates * per_update)
    leftover_locks = list(tmp_path.glob("*.lock")) + list(tmp_path.glob("*.tmp"))
    assert leftover_locks == []
