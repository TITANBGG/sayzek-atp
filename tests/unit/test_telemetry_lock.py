"""SingleWorkerLock branch tests (AUD-TST-02: telemetry/writer.py branch coverage)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sayzek.telemetry.writer import SingleWorkerLock, read_records


def test_lock_path_sits_next_to_telemetry_file(tmp_path: Path) -> None:
    lock = SingleWorkerLock(tmp_path / "t.jsonl")
    assert lock.lock_path == tmp_path / "t.jsonl.lock"


@pytest.mark.parametrize("value", ["iki", "2.5"])
def test_invalid_web_concurrency_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("WEB_CONCURRENCY", value)
    with pytest.raises(RuntimeError, match="Invalid WEB_CONCURRENCY"):
        SingleWorkerLock(tmp_path / "t.jsonl").acquire()


def test_multi_worker_web_concurrency_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    with pytest.raises(RuntimeError, match="single-worker"):
        SingleWorkerLock(tmp_path / "t.jsonl").acquire()


def test_single_worker_web_concurrency_acquires_and_reacquires(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WEB_CONCURRENCY", "1")
    lock = SingleWorkerLock(tmp_path / "nested" / "t.jsonl")
    lock.acquire()
    try:
        second = SingleWorkerLock(tmp_path / "nested" / "t.jsonl")
        with pytest.raises(RuntimeError, match="already held"):
            second.acquire()
    finally:
        lock.release()
    # The released lock can be taken again by a new holder.
    again = SingleWorkerLock(tmp_path / "nested" / "t.jsonl")
    again.acquire()
    again.release()


def test_release_without_acquire_is_a_no_op(tmp_path: Path) -> None:
    lock = SingleWorkerLock(tmp_path / "t.jsonl")
    lock.release()
    lock.release()


def test_release_swallows_unlock_oserror_and_closes_handle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = SingleWorkerLock(tmp_path / "t.jsonl")
    lock.acquire()
    handle = lock._handle
    assert handle is not None

    def _fail(*_args: object) -> None:
        raise OSError("unlock failed")

    monkeypatch.setattr(handle, "fileno", _fail)
    lock.release()
    assert handle.closed
    assert lock._handle is None


def test_read_records_skips_blank_lines_and_missing_file(tmp_path: Path) -> None:
    assert read_records(tmp_path / "missing.jsonl") == []
    path = tmp_path / "blank.jsonl"
    path.write_text("\n   \n", encoding="utf-8")
    assert read_records(path) == []
