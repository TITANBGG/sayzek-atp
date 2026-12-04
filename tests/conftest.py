"""Shared pytest hooks.

`SAYZEK_REQUIRE_PILOT=1` turns a skipped `pilot` test into a failure, so CI cannot silently
pass `pytest -m pilot` when the optional zeyrek/zemberek extras are missing (AUD-TST-01).
"""

from __future__ import annotations

import os
from collections.abc import Generator

import pytest

REQUIRE_PILOT_ENV = "SAYZEK_REQUIRE_PILOT"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, None]:
    """Fail pilot tests that skip while `SAYZEK_REQUIRE_PILOT=1` is set."""
    outcome = yield
    report = outcome.get_result()
    if (
        report.skipped
        and os.environ.get(REQUIRE_PILOT_ENV) == "1"
        and item.get_closest_marker("pilot") is not None
    ):
        report.outcome = "failed"
        report.longrepr = (
            f"pilot test skipped while {REQUIRE_PILOT_ENV}=1: install the extras with "
            "`uv sync --all-groups --extra pilot`"
        )
