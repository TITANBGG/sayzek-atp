"""Phase 1 Task 1.0 Stage 3 (Collector Resilience Audit) offline tests (R1-R5)."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from sayzek.sim import (
    CollectError,
    RetryPolicy,
    RouteItem,
    TierPricing,
    collect_outputs,
)
from sayzek.store import ImmutableParquetStore
from sayzek.telemetry import JsonlTelemetryWriter, read_records

SAMPLING: dict[str, Any] = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 64}


def _single_item() -> list[RouteItem]:
    return [
        RouteItem(
            item_id="i1",
            package="numeric",
            prompt="2 + 2 kaç eder?",
            gold_answer="4",
            scorer_type="numeric",
            template_id="t",
            source_group_id="g1",
        )
    ]


def _single_tier() -> dict[str, TierPricing]:
    return {"small": TierPricing(tier="small", name="m-small", revision="unused")}


async def _no_sleep(_seconds: float) -> None:
    return None


def _valid_body(content: str = "4") -> dict[str, Any]:
    return {
        "model": "m-small",
        "system_fingerprint": "fp-r1",
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": 2,
            "evren": {"routed_model": "vendor/m-small"},
        },
    }


async def test_r1_http_200_malformed_and_non_object_json_retry_and_fail_cleanly(
    tmp_path: Path,
) -> None:
    """R1: HTTP 200 with malformed or non-object JSON must retry within budget cleanly."""
    fixed_now = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)
    retry_policy = RetryPolicy(
        max_retries=2,
        base_delay_s=1.0,
        max_delay_s=4.0,
        max_total_wait_s=5.0,
        jitter_ratio=0.0,
    )

    # Case A: Transient malformed 200 HTML/truncated JSON twice, then 200 valid JSON recovers
    calls_a = 0

    def handler_recover(_request: httpx.Request) -> httpx.Response:
        nonlocal calls_a
        calls_a += 1
        if calls_a == 1:
            return httpx.Response(200, json=_valid_body("probe"))
        if calls_a in (2, 3):
            return httpx.Response(200, content=b"<html>proxy hiccup</html>")
        return httpx.Response(200, json=_valid_body("4"))

    store_a = ImmutableParquetStore(tmp_path / "store-a")
    tel_a = tmp_path / "tel-a.jsonl"
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_recover), base_url="http://gw/v1"
    ) as client:
        res_a = await collect_outputs(
            _single_item(),
            _single_tier(),
            store_a,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            retry_policy=retry_policy,
            telemetry_writer=JsonlTelemetryWriter(tel_a),
            sleep=_no_sleep,
            now=lambda: fixed_now,
        )
    assert res_a.written == 1
    assert res_a.failed == 0
    assert res_a.retries == 2
    assert len(store_a.iter_all()) == 1
    assert len(read_records(tel_a)) == 2  # 1 probe + 1 item

    # Case B: Persistent malformed JSON on probe exhausts retries -> CollectError, empty store
    calls_b = 0

    def handler_bad_probe(_request: httpx.Request) -> httpx.Response:
        nonlocal calls_b
        calls_b += 1
        return httpx.Response(200, content=b"{truncated")

    store_b = ImmutableParquetStore(tmp_path / "store-b")
    tel_b = tmp_path / "tel-b.jsonl"
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_bad_probe), base_url="http://gw/v1"
    ) as client:
        with pytest.raises(CollectError, match="Malformed JSON"):
            await collect_outputs(
                _single_item(),
                _single_tier(),
                store_b,
                client=client,
                sampling_params=SAMPLING,
                repeats=1,
                retry_policy=retry_policy,
                telemetry_writer=JsonlTelemetryWriter(tel_b),
                sleep=_no_sleep,
                now=lambda: fixed_now,
            )
    assert calls_b == 3  # 1 initial + 2 retries
    assert store_b.iter_all() == []
    tel_b_records = read_records(tel_b)
    assert len(tel_b_records) == 1
    assert tel_b_records[0].error is not None

    # Case C: Non-object JSON ([1, 2, 3]) on work item retries until max_retries, no store write
    calls_c = 0

    def handler_non_dict(_request: httpx.Request) -> httpx.Response:
        nonlocal calls_c
        calls_c += 1
        if calls_c == 1:
            return httpx.Response(200, json=_valid_body("probe"))
        return httpx.Response(200, json=[1, 2, 3])

    store_c = ImmutableParquetStore(tmp_path / "store-c")
    tel_c = tmp_path / "tel-c.jsonl"
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_non_dict), base_url="http://gw/v1"
    ) as client:
        res_c = await collect_outputs(
            _single_item(),
            _single_tier(),
            store_c,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            retry_policy=retry_policy,
            telemetry_writer=JsonlTelemetryWriter(tel_c),
            sleep=_no_sleep,
            now=lambda: fixed_now,
        )
    assert calls_c == 4  # 1 probe + 1 work + 2 retries
    assert res_c.written == 0
    assert res_c.failed == 1
    assert res_c.retries == 2
    assert store_c.iter_all() == []
    tel_c_records = read_records(tel_c)
    assert len(tel_c_records) == 2
    assert tel_c_records[1].error is not None
