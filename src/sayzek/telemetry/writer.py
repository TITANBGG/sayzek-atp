"""Async-safe single-line JSONL telemetry writer, reader, and single-worker lock."""

import asyncio
import os
import sys
import threading
from io import BufferedRandom
from pathlib import Path

from sayzek.telemetry.schema import TelemetryRecord


class SingleWorkerLock:
    """Process-level lock enforcing single-worker access to a JSONL telemetry file."""

    def __init__(self, telemetry_path: Path) -> None:
        """Bind a companion lock file path next to the telemetry file."""
        self._lock_path = telemetry_path.with_suffix(telemetry_path.suffix + ".lock")
        self._handle: BufferedRandom | None = None

    @property
    def lock_path(self) -> Path:
        """Return the companion lock file path."""
        return self._lock_path

    def acquire(self) -> None:
        """Reject multi-worker startup and acquire an exclusive non-blocking file lock."""
        raw_workers = os.environ.get("WEB_CONCURRENCY", "").strip()
        if raw_workers:
            try:
                workers = int(raw_workers)
            except ValueError as exc:
                msg = f"Invalid WEB_CONCURRENCY value: {raw_workers!r}"
                raise RuntimeError(msg) from exc
            if workers > 1:
                msg = (
                    "SAYZEK-ATP gateway only supports single-worker mode "
                    f"(WEB_CONCURRENCY={workers} is not supported)."
                )
                raise RuntimeError(msg)

        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = self._lock_path.open("a+b")
        try:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            msg = (
                "Telemetry lock is already held by another process; "
                "multi-worker mode is not supported."
            )
            raise RuntimeError(msg) from exc
        self._handle = handle

    def release(self) -> None:
        """Release the process lock and close the underlying file descriptor."""
        handle = self._handle
        if handle is None:
            return
        self._handle = None
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            handle.close()


class JsonlTelemetryWriter:
    """Append validated TelemetryRecord objects as single UTF-8 JSONL lines."""

    def __init__(self, path: Path) -> None:
        """Bind writer to a target JSONL file path."""
        self._path = path
        self._lock = asyncio.Lock()
        # Guards the append itself: `write_sync` runs on the event loop thread while `write`
        # runs it in a worker thread, and Windows O_APPEND is not atomic (Stage 6 Y4).
        self._file_lock = threading.Lock()

    @property
    def path(self) -> Path:
        """Return the destination JSONL file path."""
        return self._path

    def write_sync(self, record: TelemetryRecord) -> None:
        """Synchronously append a single JSONL record, creating parent directories."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        line = record.model_dump_json() + "\n"
        with self._file_lock, self._path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line)
            handle.flush()

    async def write(self, record: TelemetryRecord) -> None:
        """Asynchronously serialize and append a single JSONL record."""
        async with self._lock:
            await asyncio.to_thread(self.write_sync, record)


def read_records(path: Path) -> list[TelemetryRecord]:
    """Read all TelemetryRecord lines from a JSONL file (empty list if absent)."""
    if not path.exists():
        return []
    records: list[TelemetryRecord] = []
    with path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            stripped = raw_line.strip()
            if stripped:
                records.append(TelemetryRecord.model_validate_json(stripped))
    return records
