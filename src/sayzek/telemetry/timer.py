"""Per-stage latency timer for gateway and evaluation pipelines."""

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sayzek.telemetry.schema import StageTimings

VALID_STAGES: frozenset[str] = frozenset(
    {"normalize", "embed", "search", "guard", "route", "upstream"}
)


class StageTimer:
    """Measure elapsed milliseconds across named pipeline stages."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        """Initialize the timer with a monotonic clock returning seconds."""
        self._clock = clock
        self._durations_ms: dict[str, float] = {}

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        """Time a single named stage and accumulate its duration in milliseconds."""
        if name not in VALID_STAGES:
            msg = f"Unknown stage {name!r}; expected one of {sorted(VALID_STAGES)}"
            raise ValueError(msg)
        start = self._clock()
        try:
            yield
        finally:
            elapsed_ms = max(0.0, (self._clock() - start) * 1000.0)
            self._durations_ms[name] = self._durations_ms.get(name, 0.0) + elapsed_ms

    def to_stage_timings(self) -> StageTimings:
        """Convert accumulated stage durations into a validated StageTimings model."""
        total = sum(self._durations_ms.values())
        return StageTimings(
            normalize=self._durations_ms.get("normalize"),
            embed=self._durations_ms.get("embed"),
            search=self._durations_ms.get("search"),
            guard=self._durations_ms.get("guard"),
            route=self._durations_ms.get("route"),
            upstream=self._durations_ms.get("upstream"),
            total=total,
        )
