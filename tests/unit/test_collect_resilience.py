"""Phase 1 Task 1.0 Stage 3 (Collector Resilience Audit) offline tests (R1-R5)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from sayzek.sim import (
    CollectError,
    QuotaPolicy,
    RetryPolicy,
    RouteItem,
    TierPricing,
    collect_outputs,
)
from sayzek.sim.collect import _parse_retry_hint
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
        with pytest.raises(CollectError, match="Malformed JSON") as exc_b:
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
    assert exc_b.value.status_code == 200
    assert "HTTP 200" in str(exc_b.value)
    assert "HTTP 0" not in str(exc_b.value)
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
    assert "HTTP 200" in res_c.failures[0]
    assert "HTTP 0" not in res_c.failures[0]
    assert store_c.iter_all() == []
    tel_c_records = read_records(tel_c)
    assert len(tel_c_records) == 2
    assert tel_c_records[1].error is not None


@pytest.mark.parametrize(
    "exc_cls",
    [httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError],
)
async def test_r2_transport_errors_retry_and_respect_max_total_wait(
    tmp_path: Path, exc_cls: type[httpx.TransportError]
) -> None:
    """R2: TransportError variants retry transiently and stop cleanly past max_total_wait_s."""
    fixed_now = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)
    slept: list[float] = []

    async def record_sleep(seconds: float) -> None:
        slept.append(seconds)

    retry_recover = RetryPolicy(
        max_retries=6,
        base_delay_s=2.0,
        max_delay_s=10.0,
        max_total_wait_s=10.0,
        jitter_ratio=0.0,
    )
    retry_capped = RetryPolicy(
        max_retries=6,
        base_delay_s=2.0,
        max_delay_s=10.0,
        max_total_wait_s=5.0,
        jitter_ratio=0.0,
    )

    # Part A: Transient transport error (2 failures) then recovery
    calls_ok = 0

    def handler_recover(request: httpx.Request) -> httpx.Response:
        nonlocal calls_ok
        calls_ok += 1
        if calls_ok == 1:
            return httpx.Response(200, json=_valid_body("probe"))
        if calls_ok in (2, 3):
            raise exc_cls(f"transient {exc_cls.__name__}", request=request)
        return httpx.Response(200, json=_valid_body("4"))

    store_ok = ImmutableParquetStore(tmp_path / f"store-ok-{exc_cls.__name__}")
    tel_ok = tmp_path / f"tel-ok-{exc_cls.__name__}.jsonl"
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_recover), base_url="http://gw/v1"
    ) as client:
        res_ok = await collect_outputs(
            _single_item(),
            _single_tier(),
            store_ok,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            retry_policy=retry_recover,
            telemetry_writer=JsonlTelemetryWriter(tel_ok),
            sleep=record_sleep,
            now=lambda: fixed_now,
        )
    assert res_ok.written == 1
    assert res_ok.failed == 0
    assert res_ok.retries == 2
    assert slept == [2.0, 4.0]
    assert len(read_records(tel_ok)) == 2

    # Part B: Persistent failure stops once next delay would exceed max_total_wait_s
    slept_fail: list[float] = []

    async def record_fail_sleep(seconds: float) -> None:
        slept_fail.append(seconds)

    def handler_always_fail(request: httpx.Request) -> httpx.Response:
        raise exc_cls(f"persistent {exc_cls.__name__}", request=request)

    store_fail = ImmutableParquetStore(tmp_path / f"store-fail-{exc_cls.__name__}")
    tel_fail = tmp_path / f"tel-fail-{exc_cls.__name__}.jsonl"
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_always_fail), base_url="http://gw/v1"
    ) as client:
        with pytest.raises(CollectError, match="max_total_wait_s"):
            await collect_outputs(
                _single_item(),
                _single_tier(),
                store_fail,
                client=client,
                sampling_params=SAMPLING,
                repeats=1,
                retry_policy=retry_capped,
                telemetry_writer=JsonlTelemetryWriter(tel_fail),
                sleep=record_fail_sleep,
                now=lambda: fixed_now,
            )
    assert slept_fail == [2.0]  # 2nd backoff (4.0s) would make 6.0s > 5.0s, so aborted early
    assert store_fail.iter_all() == []
    tel_records = read_records(tel_fail)
    assert len(tel_records) == 1
    assert tel_records[0].error is not None


async def test_r3_quota_window_reset_tsi_0300_and_start_of_run_stop(tmp_path: Path) -> None:
    """R3: Quota stops cleanly at run start if low, and resets across TSİ 03:00 rollover."""
    two_items = [
        *_single_item(),
        RouteItem(
            item_id="i2",
            package="numeric",
            prompt="3 + 3 kaç eder?",
            gold_answer="6",
            scorer_type="numeric",
            template_id="t",
            source_group_id="g2",
        ),
    ]

    # Part A: Start-of-run insufficient daily quota stops before any HTTP call or store write
    http_calls_a = 0

    def handler_should_not_run(_request: httpx.Request) -> httpx.Response:
        nonlocal http_calls_a
        http_calls_a += 1
        return httpx.Response(200, json=_valid_body("4"))

    store_a = ImmutableParquetStore(tmp_path / "store-r3a")
    tel_a = tmp_path / "tel-r3a.jsonl"
    clock_a = datetime(2026, 12, 3, 23, 59, 0, tzinfo=UTC)  # TSİ 2026-12-04 02:59
    quota_a = QuotaPolicy(
        daily_token_quota=1_000,
        used_today_tokens=900.0,
        initial_mean_input_tokens=150.0,
        quota_state_path=tmp_path / "quota-a.json",
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_should_not_run), base_url="http://gw/v1"
    ) as client:
        res_a = await collect_outputs(
            two_items,
            _single_tier(),
            store_a,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            concurrency=1,
            quota_policy=quota_a,
            telemetry_writer=JsonlTelemetryWriter(tel_a),
            sleep=_no_sleep,
            now=lambda: clock_a,
        )
    assert res_a.stopped_for_quota is True
    assert res_a.quota_stop_reason == "remaining_daily_quota_below_inflight_buffer"
    assert res_a.next_quota_reset_at == "2026-12-04T03:00:00+03:00"
    assert http_calls_a == 0
    assert store_a.iter_all() == []
    assert read_records(tel_a) == []

    # Part B: Exhaust quota at TSİ 02:59, cross TSİ 03:00 (00:00 UTC), resume remaining item
    def handler_quota(_request: httpx.Request) -> httpx.Response:
        body = _valid_body("4")
        body["usage"]["prompt_tokens"] = 20
        body["usage"]["completion_tokens"] = 5
        return httpx.Response(200, json=body)

    store_b = ImmutableParquetStore(tmp_path / "store-r3b")
    tel_b = tmp_path / "tel-r3b.jsonl"
    quota_state_b = tmp_path / "quota-b.json"

    # At TSİ 02:59 (23:59 UTC): probe uses 25, item 1 uses 25 -> 260/350 used, rem=90 < buffer 100.8
    clock_b = datetime(2026, 12, 3, 23, 59, 0, tzinfo=UTC)
    quota_b1 = QuotaPolicy(
        daily_token_quota=350,
        used_today_tokens=210.0,
        initial_mean_input_tokens=10.0,
        quota_state_path=quota_state_b,
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_quota), base_url="http://gw/v1"
    ) as client:
        res_b1 = await collect_outputs(
            two_items,
            _single_tier(),
            store_b,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            concurrency=1,
            quota_policy=quota_b1,
            telemetry_writer=JsonlTelemetryWriter(tel_b),
            sleep=_no_sleep,
            now=lambda: clock_b,
        )
    assert res_b1.written == 1
    assert res_b1.stopped_for_quota is True
    assert len(store_b.iter_all()) == 1

    # Advance injected clock across TSİ 03:00 (2026-12-04T00:00:05+00:00) and resume
    clock_b = datetime(2026, 12, 4, 0, 0, 5, tzinfo=UTC)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_quota), base_url="http://gw/v1"
    ) as client:
        res_b2 = await collect_outputs(
            two_items,
            _single_tier(),
            store_b,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            concurrency=1,
            quota_policy=QuotaPolicy(
                daily_token_quota=350,
                used_today_tokens=0.0,
                initial_mean_input_tokens=10.0,
                quota_state_path=quota_state_b,
            ),
            telemetry_writer=JsonlTelemetryWriter(tel_b),
            sleep=_no_sleep,
            now=lambda: clock_b,
        )
    assert res_b2.stopped_for_quota is False
    assert res_b2.skipped == 1
    assert res_b2.written == 1
    assert len(store_b.iter_all()) == 2
    assert all(rec.error is None for rec in read_records(tel_b))


async def test_r4_missing_revision_and_fingerprint_raises_collect_error_no_store_write(
    tmp_path: Path,
) -> None:
    """R4 (Hard Gate 8): Missing routed_model and system_fingerprint must raise CollectError."""
    fixed_now = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)

    def untraceable_body() -> dict[str, Any]:
        return {
            "model": "m-small",
            "choices": [{"message": {"role": "assistant", "content": "4"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        }

    # Case A: Missing on probe
    store_a = ImmutableParquetStore(tmp_path / "store-r4a")
    tel_a = tmp_path / "tel-r4a.jsonl"
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=untraceable_body())),
        base_url="http://gw/v1",
    ) as client:
        with pytest.raises(CollectError, match="neither routed_model nor system_fingerprint"):
            await collect_outputs(
                _single_item(),
                _single_tier(),
                store_a,
                client=client,
                sampling_params=SAMPLING,
                repeats=1,
                telemetry_writer=JsonlTelemetryWriter(tel_a),
                sleep=_no_sleep,
                now=lambda: fixed_now,
            )
    assert store_a.iter_all() == []

    # Case B: Probe traceable, work item missing both -> CollectError before store write
    calls_b = 0

    def handler_work_untraceable(_request: httpx.Request) -> httpx.Response:
        nonlocal calls_b
        calls_b += 1
        if calls_b == 1:
            return httpx.Response(200, json=_valid_body("probe"))
        return httpx.Response(200, json=untraceable_body())

    store_b = ImmutableParquetStore(tmp_path / "store-r4b")
    tel_b = tmp_path / "tel-r4b.jsonl"
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_work_untraceable), base_url="http://gw/v1"
    ) as client:
        with pytest.raises(CollectError, match="neither routed_model nor system_fingerprint"):
            await collect_outputs(
                _single_item(),
                _single_tier(),
                store_b,
                client=client,
                sampling_params=SAMPLING,
                repeats=1,
                telemetry_writer=JsonlTelemetryWriter(tel_b),
                sleep=_no_sleep,
                now=lambda: fixed_now,
            )
    assert store_b.iter_all() == []
    assert len(read_records(tel_b)) == 1  # only valid probe telemetry, no partial item


async def test_r5_retry_after_iso_and_http_date_formats(tmp_path: Path) -> None:
    """R5: Retry-After header parses ISO-8601 and RFC 7231 HTTP-date accurately."""
    now_utc = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)

    resp_http_date = httpx.Response(
        429, headers={"Retry-After": "Thu, 03 Dec 2026 12:00:45 GMT"}, json={}
    )
    wait_http, iso_http = _parse_retry_hint(resp_http_date, now_utc)
    assert wait_http == pytest.approx(45.0)
    assert iso_http == "2026-12-03T12:00:45+00:00"

    resp_iso_z = httpx.Response(503, headers={"Retry-After": "2026-12-03T12:00:30Z"}, json={})
    wait_z, iso_z = _parse_retry_hint(resp_iso_z, now_utc)
    assert wait_z == pytest.approx(30.0)
    assert iso_z == "2026-12-03T12:00:30+00:00"

    resp_iso_offset = httpx.Response(
        429, headers={"Retry-After": "2026-12-03T15:00:20+03:00"}, json={}
    )
    wait_off, _ = _parse_retry_hint(resp_iso_offset, now_utc)
    assert wait_off == pytest.approx(20.0)

    resp_past = httpx.Response(
        429, headers={"Retry-After": "Thu, 03 Dec 2026 11:59:00 GMT"}, json={}
    )
    wait_past, _ = _parse_retry_hint(resp_past, now_utc)
    assert wait_past == pytest.approx(0.0)

    resp_bad = httpx.Response(429, headers={"Retry-After": "not-a-valid-date"}, json={})
    assert _parse_retry_hint(resp_bad, now_utc) == (None, None)

    # End-to-end: HTTP-date wait > max_total_wait_s trips capacity circuit breaker immediately
    calls = 0

    def handler_long_http_date(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(200, json=_valid_body("probe"))
        return httpx.Response(
            429,
            headers={"Retry-After": "Thu, 03 Dec 2026 12:10:00 GMT"},
            json={"error": {"message": "daily rate limit"}},
        )

    store = ImmutableParquetStore(tmp_path / "store-r5")
    tel = tmp_path / "tel-r5.jsonl"
    slept: list[float] = []

    async def record_sleep(seconds: float) -> None:
        slept.append(seconds)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_long_http_date), base_url="http://gw/v1"
    ) as client:
        res = await collect_outputs(
            _single_item(),
            _single_tier(),
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            retry_policy=RetryPolicy(max_retries=5, max_total_wait_s=60.0),
            telemetry_writer=JsonlTelemetryWriter(tel),
            sleep=record_sleep,
            now=lambda: now_utc,
        )
    assert res.stopped_for_capacity is True
    assert res.next_resume_at == (now_utc + timedelta(seconds=600.0)).isoformat()
    assert slept == []
    assert store.iter_all() == []
    tel_records = read_records(tel)
    assert len(tel_records) == 2
    assert tel_records[1].error is not None
