"""Async-safe single-line JSONL telemetry writer and reader."""

import asyncio
from pathlib import Path

from sayzek.telemetry.schema import TelemetryRecord


class JsonlTelemetryWriter:
    """Append validated TelemetryRecord objects as single UTF-8 JSONL lines."""

    def __init__(self, path: Path) -> None:
        """Bind writer to a target JSONL file path."""
        self._path = path
        self._lock = asyncio.Lock()

    @property
    def path(self) -> Path:
        """Return the destination JSONL file path."""
        return self._path

    def write_sync(self, record: TelemetryRecord) -> None:
        """Synchronously append a single JSONL record, creating parent directories."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        line = record.model_dump_json() + "\n"
        with self._path.open("a", encoding="utf-8", newline="\n") as handle:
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
