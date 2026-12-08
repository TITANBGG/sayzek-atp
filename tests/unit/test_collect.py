"""Unit tests for the oracle output collector (EVREN pilot runs)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from sayzek.config import load_env_file
from sayzek.sim import (
    CollectError,
    QuotaPolicy,
    RetryPolicy,
    RevisionDriftError,
    RouteItem,
    TierPricing,
    collect_outputs,
    compute_daily_quota_buffer,
    compute_quota_weighted_tokens,
    next_evren_quota_reset,
    resolve_run_token_cap,
    simulate_b0_b1,
)
from sayzek.store import ImmutableParquetStore
from sayzek.telemetry import JsonlTelemetryWriter, read_records

SAMPLING = {"temperature": 0.7, "top_p": 0.95, "max_tokens": 64}


def _items() -> list[RouteItem]:
    return [
        RouteItem(
            item_id=f"i{n}",
            package="numeric",
            prompt=f"{n} + {n} kaç eder?",
            gold_answer=str(2 * n),
            scorer_type="numeric",
            template_id="t",
            source_group_id=f"g{n}",
        )
        for n in (1, 2)
    ]


def _tiers() -> dict[str, TierPricing]:
    return {
        "small": TierPricing(tier="small", name="m-small", revision="unused"),
        "large": TierPricing(
            tier="large", name="m-large", revision="unused", price_per_1m_out_usd=10.0
        ),
    }


class FakeUpstream:
    """Scriptable OpenAI-compatible upstream recording every request body."""

    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []
        self.fail_first: dict[str, int] = {}
        self.fingerprint: dict[str, str] = {"m-small": "fp-s", "m-large": "fp-l"}
        self.drift_after: int | None = None
        self.fail_work: set[str] = set()

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        model = body["model"]
        if model in self.fail_work and body.get("max_tokens") != 1:
            return httpx.Response(503, json={"error": {"message": "busy"}})
        if self.fail_first.get(model, 0) > 0:
            self.fail_first[model] -= 1
            return httpx.Response(503, json={"error": {"message": "busy"}})
        # EVREN load-balances replicas: the deployment fingerprint alternates per request,
        # while the routed source model stays fixed unless the provider swaps the model.
        fp = f"{self.fingerprint[model]}-r{len(self.bodies) % 2}"
        routed = f"vendor/{model}"
        if self.drift_after is not None and len(self.bodies) > self.drift_after:
            routed = f"vendor/{model}-v2"
        first_word = body["messages"][0]["content"].split(" ")[0]
        n = int(first_word) if first_word.isdigit() else 0
        answer = str(2 * n) if model == "m-large" else "0"
        return httpx.Response(
            200,
            json={
                "model": model,
                "system_fingerprint": fp,
                "choices": [{"message": {"role": "assistant", "content": answer}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 2,
                    "evren": {"routed_model": routed, "credits_charged_cr": "0.0001"},
                },
            },
        )


async def _no_sleep(_seconds: float) -> None:
    return None


async def _collect(fake: FakeUpstream, store: ImmutableParquetStore, **kwargs: Any) -> Any:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fake.handler), base_url="http://gw/v1"
    ) as client:
        return await collect_outputs(
            _items(),
            _tiers(),
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=3,
            base_seed=42,
            sleep=_no_sleep,
            **kwargs,
        )


async def test_collect_writes_all_repeats_and_feeds_the_simulator(tmp_path: Path) -> None:
    """Every tier × item × repeat lands in the store under keys the simulator can read."""
    fake = FakeUpstream()
    store = ImmutableParquetStore(tmp_path / "store")
    result = await _collect(fake, store)

    assert result.written == 2 * 2 * 3
    assert result.failed == 0
    assert result.revisions == {
        "small": "m-small@vendor/m-small",
        "large": "m-large@vendor/m-large",
    }
    assert len(store.iter_all()) == 12
    # Replica fingerprints vary but do not abort; they are counted and stored per output.
    assert set(result.fingerprints["small"]) == {"fp-s-r0", "fp-s-r1"}
    assert sum(result.fingerprints["small"].values()) == 6
    assert {r.upstream_fingerprint for r in store.iter_all() if r.tier == "large"} == {
        "fp-l-r0",
        "fp-l-r1",
    }
    assert result.credits_charged == pytest.approx(0.0001 * 14)

    resolved = {
        name: tier.model_copy(update={"revision": result.revisions[name]})
        for name, tier in _tiers().items()
    }
    summaries, _ = simulate_b0_b1(
        _items(), store, resolved, sampling_params=SAMPLING, key_version="v1"
    )
    by_baseline = {s.baseline: s for s in summaries}
    assert by_baseline["B0"].mean_score == 0.0
    assert by_baseline["B1"].mean_score == 100.0


async def test_collect_sends_sampling_params_and_distinct_seeds(tmp_path: Path) -> None:
    """Requests carry the experiment sampling params and a distinct seed per repeat."""
    fake = FakeUpstream()
    await _collect(fake, ImmutableParquetStore(tmp_path / "store"))
    work = [b for b in fake.bodies if b.get("max_tokens") == SAMPLING["max_tokens"]]
    assert all(b["temperature"] == 0.7 and b["top_p"] == 0.95 for b in work)
    seeds = {(b["model"], b["messages"][0]["content"], b["seed"]) for b in work}
    assert len(seeds) == 12
    assert {b["seed"] for b in work} == {42_000, 42_001, 42_002}


async def test_collect_resumes_without_new_calls(tmp_path: Path) -> None:
    """A second run only re-probes revisions and writes nothing new."""
    store = ImmutableParquetStore(tmp_path / "store")
    await _collect(FakeUpstream(), store)
    fake = FakeUpstream()
    result = await _collect(fake, store)
    assert result.written == 0
    assert result.skipped == 12
    assert len(fake.bodies) == 2  # one revision probe per tier


async def test_collect_retries_capacity_errors(tmp_path: Path) -> None:
    """Upstream 503s are retried with backoff and then succeed."""
    fake = FakeUpstream()
    fake.fail_first = {"m-large": 3}
    result = await _collect(fake, ImmutableParquetStore(tmp_path / "store"), max_retries=5)
    assert result.failed == 0
    assert result.written == 12
    assert result.retries >= 3


async def test_collect_gives_up_without_writing_partial_output(tmp_path: Path) -> None:
    """When retries are exhausted the item is counted as failed and nothing is stored."""
    fake = FakeUpstream()
    store = ImmutableParquetStore(tmp_path / "store")
    fake.fail_work = {"m-large"}
    result = await _collect(fake, store, max_retries=2, concurrency=1)
    assert result.failed == 2 * 3
    assert len(result.failures) == 6
    assert {r.tier for r in store.iter_all()} == {"small"}


async def test_collect_refuses_to_start_without_pinned_revision(tmp_path: Path) -> None:
    """If a tier's revision probe keeps failing, nothing is collected at all."""
    fake = FakeUpstream()
    fake.fail_first = {"m-large": 10_000}
    store = ImmutableParquetStore(tmp_path / "store")
    with pytest.raises(CollectError):
        await _collect(fake, store, max_retries=2)
    assert store.iter_all() == []


async def test_collect_aborts_on_revision_drift(tmp_path: Path) -> None:
    """A changed routed source model mid-run aborts (Hard Gate 8: new experiment)."""
    fake = FakeUpstream()
    fake.drift_after = 4
    with pytest.raises(RevisionDriftError):
        await _collect(fake, ImmutableParquetStore(tmp_path / "store"), concurrency=1)


async def test_collect_refuses_when_probe_differs_from_registered_revision(
    tmp_path: Path,
) -> None:
    """A registry revision `<model>@<source>` must match the probe before any work call."""
    fake = FakeUpstream()
    tiers = _tiers()
    tiers["large"] = tiers["large"].model_copy(update={"revision": "m-large@vendor/other"})
    store = ImmutableParquetStore(tmp_path / "store")
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fake.handler), base_url="http://gw/v1"
    ) as client:
        with pytest.raises(RevisionDriftError, match="registered"):
            await collect_outputs(
                _items(),
                tiers,
                store,
                client=client,
                sampling_params=SAMPLING,
                repeats=1,
                base_seed=42,
                sleep=_no_sleep,
            )
    assert store.iter_all() == []
    assert all(b.get("max_tokens") == 1 for b in fake.bodies)


async def test_collect_accepts_matching_registered_revision(tmp_path: Path) -> None:
    fake = FakeUpstream()
    tiers = {
        name: tier.model_copy(update={"revision": f"{tier.name}@vendor/{tier.name}"})
        for name, tier in _tiers().items()
    }
    store = ImmutableParquetStore(tmp_path / "store")
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fake.handler), base_url="http://gw/v1"
    ) as client:
        result = await collect_outputs(
            _items(),
            tiers,
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            base_seed=42,
            sleep=_no_sleep,
        )
    assert result.revisions == {
        "small": "m-small@vendor/m-small",
        "large": "m-large@vendor/m-large",
    }


def test_load_env_file_parses_and_keeps_existing(tmp_path: Path) -> None:
    """`.env` lines become a mapping; comments, blanks and quotes are handled."""
    env = tmp_path / ".env"
    env.write_text('# comment\n\nA=1\nB = "two"\nC=x=y\n', encoding="utf-8")
    assert load_env_file(env) == {"A": "1", "B": "two", "C": "x=y"}
    assert load_env_file(tmp_path / "missing") == {}


def test_run_collection_from_config_goes_through_gateway(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end: config → in-process gateway → upstream; manifest, telemetry, store written."""
    monkeypatch.delenv("SAYZEK_UPSTREAM_API_KEY", raising=False)
    monkeypatch.delenv("SAYZEK_UPSTREAM_BASE_URL", raising=False)
    import yaml

    from sayzek.sim.collect import run_collection_from_config

    data = tmp_path / "pilot.jsonl"
    data.write_text("".join(item.model_dump_json() + "\n" for item in _items()), encoding="utf-8")
    models = tmp_path / "models.yaml"
    models.write_text(
        yaml.safe_dump(
            {
                "defaults": {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
                "tiers": {
                    "small": {"name": "m-small", "revision": "x"},
                    "large": {"name": "m-large", "revision": "x"},
                },
            }
        ),
        encoding="utf-8",
    )
    config = tmp_path / "exp.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "experiment_id": "t",
                "seed": 42,
                "data_version": "t",
                "data_path": str(data),
                "models_config": str(models),
                "output_store_dir": str(tmp_path / "store"),
                "runs_dir": str(tmp_path / "runs"),
                "sampling_params": SAMPLING,
                "collect": {"repeats": 3, "concurrency": 2, "max_retries": 1},
            }
        ),
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "SAYZEK_UPSTREAM_BASE_URL=https://remote/v1\nSAYZEK_UPSTREAM_API_KEY=sk-test\n",
        encoding="utf-8",
    )
    fake = FakeUpstream()
    seen_auth: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("authorization"))
        return fake.handler(request)

    run_dir = run_collection_from_config(
        config, env_file=env, transport=httpx.MockTransport(handler), sleep=_no_sleep
    )

    assert set(seen_auth) == {"Bearer sk-test"}
    assert all(b["chat_template_kwargs"] == {"enable_thinking": False} for b in fake.bodies)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert {m["tier"]: m["revision"] for m in manifest["models"]} == {
        "small": "m-small@vendor/m-small",
        "large": "m-large@vendor/m-large",
    }
    summary = json.loads((run_dir / "collect_result.json").read_text(encoding="utf-8"))
    assert summary["written"] == 12
    telemetry = (run_dir / "gateway-telemetry.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(telemetry) == 12 + 2  # work calls + one probe per tier
    assert "sk-test" not in (run_dir / "manifest.json").read_text(encoding="utf-8")


async def test_collect_falls_back_to_fingerprint_without_routed_model(tmp_path: Path) -> None:
    """Providers without `usage.evren.routed_model` pin on system_fingerprint instead."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "system_fingerprint": "fp-fixed",
                "choices": [{"message": {"content": "0"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                "model": body["model"],
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://gw/v1"
    ) as client:
        result = await collect_outputs(
            _items(),
            _tiers(),
            ImmutableParquetStore(tmp_path / "store"),
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            sleep=_no_sleep,
        )
    assert result.revisions == {"small": "m-small@fp-fixed", "large": "m-large@fp-fixed"}


class FakeClock:
    """Deterministic fake UTC clock + async sleep advancing simulated time with zero real wait."""

    def __init__(self, start_utc: datetime) -> None:
        self.now_utc = start_utc
        self.sleeps: list[float] = []

    def __call__(self) -> datetime:
        return self.now_utc

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now_utc = self.now_utc + timedelta(seconds=seconds)


async def test_collect_retries_503_with_backoff_jitter_and_telemetry(tmp_path: Path) -> None:
    """503s retry with exponential backoff + jitter and record per-call telemetry."""
    clock = FakeClock(datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC))
    fake = FakeUpstream()
    fake.fail_first = {"m-large": 2}
    store = ImmutableParquetStore(tmp_path / "store")
    telemetry_path = tmp_path / "collect-telemetry.jsonl"
    writer = JsonlTelemetryWriter(telemetry_path)
    policy = RetryPolicy(
        max_retries=4, base_delay_s=2.0, max_delay_s=60.0, max_total_wait_s=120.0, jitter_ratio=0.25
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fake.handler), base_url="http://gw/v1"
    ) as client:
        result = await collect_outputs(
            [_items()[0]],
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            base_seed=42,
            concurrency=1,
            retry_policy=policy,
            telemetry_writer=writer,
            sleep=clock.sleep,
            now=clock,
            jitter_fn=lambda _u: 0.5,  # deterministic +12.5% jitter -> factor 1.125
        )

    assert result.failed == 0
    assert result.written == 1
    assert result.retries == 2
    assert result.retry_wait_s == pytest.approx(2.25 + 4.5)
    assert clock.sleeps == pytest.approx([2.25, 4.5])
    # All attempts on work call kept seed 42000 unchanged.
    work_bodies = [b for b in fake.bodies if b.get("max_tokens") == SAMPLING["max_tokens"]]
    assert [b["seed"] for b in work_bodies] == [42_000]

    records = read_records(telemetry_path)
    probe_rec = [r for r in records if r.tier == "large" and r.retry_count == 2]
    assert len(probe_rec) == 1
    assert probe_rec[0].retry_wait_ms == pytest.approx((2.25 + 4.5) * 1000.0)


async def test_collect_honors_resets_at_and_retry_after_on_503_and_429(tmp_path: Path) -> None:
    """Collector waits at least until `resets_at` (503 JSON) and `Retry-After` (429 header)."""
    clock = FakeClock(datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC))
    work_calls = 0
    seen_work_seeds: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal work_calls
        body = json.loads(request.content)
        if body.get("max_tokens") == 1:
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "choices": [{"message": {"content": "hi"}}],
                    "usage": {
                        "prompt_tokens": 1,
                        "completion_tokens": 1,
                        "evren": {"routed_model": "vendor/m-large"},
                    },
                },
            )
        work_calls += 1
        seen_work_seeds.append(int(body["seed"]))
        if work_calls == 1:
            resets = (clock.now_utc + timedelta(seconds=12)).isoformat()
            return httpx.Response(503, json={"error": {"message": "busy", "resets_at": resets}})
        if work_calls == 2:
            return httpx.Response(
                429, headers={"Retry-After": "9"}, json={"error": {"message": "rate limit"}}
            )
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [{"message": {"content": "2"}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 2,
                    "evren": {"routed_model": "vendor/m-large"},
                },
            },
        )

    store = ImmutableParquetStore(tmp_path / "store")
    policy = RetryPolicy(
        max_retries=5, base_delay_s=1.0, max_delay_s=60.0, max_total_wait_s=60.0, jitter_ratio=0.0
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://gw/v1"
    ) as client:
        result = await collect_outputs(
            [_items()[0]],
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            retry_policy=policy,
            sleep=clock.sleep,
            now=clock,
        )

    assert result.written == 1
    assert result.retries == 2
    assert seen_work_seeds == [42_000, 42_000, 42_000]
    assert len(clock.sleeps) == 2
    assert clock.sleeps[0] >= 12.0
    assert clock.sleeps[1] >= 9.0


async def test_collect_stops_when_max_total_wait_exceeded_without_partial_write(
    tmp_path: Path,
) -> None:
    """When `max_total_wait_s` would be exceeded, collector stops without partial store writes."""
    clock = FakeClock(datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC))
    telemetry_path = tmp_path / "collect-telemetry.jsonl"
    writer = JsonlTelemetryWriter(telemetry_path)

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body.get("max_tokens") == 1:
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {
                        "prompt_tokens": 1,
                        "completion_tokens": 1,
                        "evren": {"routed_model": "vendor/m-large"},
                    },
                },
            )
        resets = (clock.now_utc + timedelta(seconds=60)).isoformat()
        return httpx.Response(503, json={"error": {"message": "exhausted", "resets_at": resets}})

    store = ImmutableParquetStore(tmp_path / "store")
    policy = RetryPolicy(
        max_retries=8, base_delay_s=2.0, max_delay_s=60.0, max_total_wait_s=10.0, jitter_ratio=0.0
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://gw/v1"
    ) as client:
        result = await collect_outputs(
            [_items()[0]],
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            retry_policy=policy,
            telemetry_writer=writer,
            sleep=clock.sleep,
            now=clock,
        )

    assert result.written == 0
    assert result.failed == 1
    assert sum(clock.sleeps) <= 10.0
    assert store.iter_all() == []
    records = read_records(telemetry_path)
    failed_recs = [r for r in records if r.error is not None]
    assert len(failed_recs) == 1
    assert failed_recs[0].retry_count == 0
    assert failed_recs[0].retry_wait_ms == 0.0


async def test_collect_does_not_retry_400_bad_request(tmp_path: Path) -> None:
    """Non-429 4xx responses fail immediately with zero retries and no sleep."""
    clock = FakeClock(datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC))
    work_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal work_attempts
        body = json.loads(request.content)
        if body.get("max_tokens") == 1:
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {
                        "prompt_tokens": 1,
                        "completion_tokens": 1,
                        "evren": {"routed_model": "vendor/m-large"},
                    },
                },
            )
        work_attempts += 1
        return httpx.Response(400, json={"error": {"message": "bad prompt"}})

    store = ImmutableParquetStore(tmp_path / "store")
    policy = RetryPolicy(max_retries=5, base_delay_s=2.0, max_total_wait_s=60.0)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://gw/v1"
    ) as client:
        result = await collect_outputs(
            [_items()[0]],
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=2,
            retry_policy=policy,
            sleep=clock.sleep,
            now=clock,
        )

    assert work_attempts == 2
    assert result.retries == 0
    assert result.failed == 2
    assert clock.sleeps == []
    assert store.iter_all() == []


async def test_collect_records_cached_tokens_and_weighted_quota(tmp_path: Path) -> None:
    """Cached prompt tokens count at 3% weight toward quota and appear in telemetry."""
    telemetry_path = tmp_path / "collect-telemetry.jsonl"
    writer = JsonlTelemetryWriter(telemetry_path)

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [{"message": {"content": "2"}}],
                "usage": {
                    "prompt_tokens": 1000,
                    "completion_tokens": 100,
                    "prompt_tokens_details": {"cached_tokens": 500},
                    "evren": {"routed_model": "v/m"},
                },
            },
        )

    assert compute_quota_weighted_tokens(1000, 100, cached_tokens_in=500) == pytest.approx(615.0)
    store = ImmutableParquetStore(tmp_path / "store")
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://gw/v1"
    ) as client:
        result = await collect_outputs(
            [_items()[0]],
            {"small": _tiers()["small"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=2,
            telemetry_writer=writer,
            sleep=_no_sleep,
        )

    # 1 probe + 2 work calls = 3 calls, each 615.0 weighted tokens.
    assert result.cached_tokens_in == 500 * 3
    assert result.effective_quota_tokens == pytest.approx(615.0 * 3)
    records = read_records(telemetry_path)
    assert len(records) == 3
    assert all(r.cached_tokens_in == 500 for r in records)


async def test_collect_stops_before_quota_cap_and_resumes_after_tsi_0300_reset(
    tmp_path: Path,
) -> None:
    """Stop when remaining daily quota drops below in-flight buffer; resume after 03:00 TSİ."""
    assert compute_daily_quota_buffer(
        concurrency=2, max_tokens=64, mean_input_tokens=36.0
    ) == pytest.approx(240.0)

    # 02:50 TSİ = 23:50 UTC on previous UTC date -> reset is 10 min later at 03:00 TSİ.
    clock = FakeClock(datetime(2026, 12, 2, 23, 50, 0, tzinfo=UTC))
    expected_reset = next_evren_quota_reset(clock.now_utc)
    assert expected_reset.isoformat() == "2026-12-03T03:00:00+03:00"

    store = ImmutableParquetStore(tmp_path / "store")
    quota_state = tmp_path / "evren-quota.json"
    fake = FakeUpstream()  # each call uses 10 in + 2 out = 12 tokens

    # Effective run cap = 2000 > remaining (130), proving old remaining < run_cap is gone.
    # Buffer = 1 * (64 + 10) * 1.2 = 88.8. Probe(12)+2 work(24)=36 -> used=906 (rem=94>=88.8);
    # 3rd work(12) -> used=918 (rem=82 < 88.8) -> stops cleanly after 3rd work call!
    quota_before = QuotaPolicy(
        daily_token_quota=1000,
        per_item_token_cap=1000,
        initial_mean_input_tokens=10.0,
        used_today_tokens=870.0,
        quota_state_path=quota_state,
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fake.handler), base_url="http://gw/v1"
    ) as client:
        res1 = await collect_outputs(
            _items(),
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=3,
            concurrency=1,
            quota_policy=quota_before,
            sleep=clock.sleep,
            now=clock,
        )

    assert res1.stopped_for_quota is True
    assert res1.quota_stop_reason == "remaining_daily_quota_below_inflight_buffer"
    assert res1.next_quota_reset_at == "2026-12-03T03:00:00+03:00"
    assert res1.written == 3
    assert res1.skipped_for_quota == 3
    assert len(store.iter_all()) == 3

    # Advance fake clock past TSİ 03:00 reset -> 03:05 TSİ (00:05 UTC).
    clock.now_utc = datetime(2026, 12, 3, 0, 5, 0, tzinfo=UTC)
    fake_resume = FakeUpstream()
    quota_after = QuotaPolicy(
        daily_token_quota=1000,
        per_item_token_cap=1000,
        initial_mean_input_tokens=10.0,
        quota_state_path=quota_state,
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fake_resume.handler), base_url="http://gw/v1"
    ) as client:
        res2 = await collect_outputs(
            _items(),
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=3,
            concurrency=1,
            quota_policy=quota_after,
            sleep=clock.sleep,
            now=clock,
        )

    assert res2.stopped_for_quota is False
    assert res2.skipped == 3
    assert res2.written == 3
    assert len(store.iter_all()) == 6


async def test_resolve_run_token_cap_scales_and_stops_mid_run(tmp_path: Path) -> None:
    """`per_item_token_cap * n_items` scales cap and takes min with fixed `per_run_token_cap`."""
    assert resolve_run_token_cap(100, per_item_token_cap=1776) == 177_600
    assert resolve_run_token_cap(100, per_item_token_cap=1776, per_run_token_cap=100_000) == 100_000
    assert resolve_run_token_cap(100, per_item_token_cap=1776, per_run_token_cap=500_000) == 177_600
    assert resolve_run_token_cap(100) is None

    clock = FakeClock(datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC))
    store = ImmutableParquetStore(tmp_path / "store")
    fake = FakeUpstream()  # 12 tokens/call
    # 2 items -> per_item=20 -> effective cap = 40; probe(12)+2 work(24)=36 < 40; 3rd(12)->48 >= 40
    quota = QuotaPolicy(
        daily_token_quota=10_000_000,
        per_item_token_cap=20,
        initial_mean_input_tokens=10.0,
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fake.handler), base_url="http://gw/v1"
    ) as client:
        res = await collect_outputs(
            _items(),
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=3,
            concurrency=1,
            quota_policy=quota,
            sleep=clock.sleep,
            now=clock,
        )

    assert res.stopped_for_quota is True
    assert res.quota_stop_reason == "per_run_token_cap_reached"
    assert res.written == 3
    assert res.skipped_for_quota == 3


async def test_capacity_breaker_trips_immediately_on_long_resets_at_and_resumes(
    tmp_path: Path,
) -> None:
    """Long `resets_at` > `max_total_wait_s` trips breaker after first failing call and resumes."""
    clock = FakeClock(datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC))
    resets_at = (clock.now_utc + timedelta(seconds=1800)).isoformat()
    work_calls = 0

    def handler_trip(request: httpx.Request) -> httpx.Response:
        nonlocal work_calls
        body = json.loads(request.content)
        if body.get("max_tokens") == 1:
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {
                        "prompt_tokens": 1,
                        "completion_tokens": 1,
                        "evren": {"routed_model": "vendor/m-large"},
                    },
                },
            )
        work_calls += 1
        return httpx.Response(503, json={"error": {"message": "busy", "resets_at": resets_at}})

    items_10 = [
        RouteItem(
            item_id=f"i{n}",
            package="numeric",
            prompt=f"{n} + {n}?",
            gold_answer=str(2 * n),
            scorer_type="numeric",
            template_id="t",
            source_group_id=f"g{n}",
        )
        for n in range(10)
    ]
    store = ImmutableParquetStore(tmp_path / "store")
    policy = RetryPolicy(
        max_retries=6, base_delay_s=2.0, max_delay_s=60.0, max_total_wait_s=10.0, jitter_ratio=0.0
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_trip), base_url="http://gw/v1"
    ) as client:
        res1 = await collect_outputs(
            items_10,
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            concurrency=1,
            retry_policy=policy,
            sleep=clock.sleep,
            now=clock,
        )

    assert work_calls == 1
    assert clock.sleeps == []
    assert res1.stopped_for_capacity is True
    assert res1.next_resume_at == resets_at
    assert res1.failed == 1
    assert res1.skipped_for_capacity == 9
    assert store.iter_all() == []

    # Restart against healthy upstream -> completes all 10 items.
    fake_ok = FakeUpstream()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fake_ok.handler), base_url="http://gw/v1"
    ) as client:
        res2 = await collect_outputs(
            items_10,
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            concurrency=1,
            retry_policy=policy,
            sleep=clock.sleep,
            now=clock,
        )

    assert res2.stopped_for_capacity is False
    assert res2.written == 10
    assert len(store.iter_all()) == 10


async def test_capacity_breaker_trips_on_sliding_window_over_20pct_and_resumes(
    tmp_path: Path,
) -> None:
    """Sliding window of 50 logical calls with >20% capacity failures halts remaining calls."""
    clock = FakeClock(datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC))
    items_60 = [
        RouteItem(
            item_id=f"i{n:02d}",
            package="numeric",
            prompt=f"{n} + 1?",
            gold_answer=str(n + 1),
            scorer_type="numeric",
            template_id="t",
            source_group_id=f"g{n}",
        )
        for n in range(60)
    ]
    failing_prompts = {item.prompt for item in items_60[:11]}  # 11 / 50 = 22% > 20%
    work_item_prompts_seen: list[str] = []

    def handler_window(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body.get("max_tokens") == 1:
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {
                        "prompt_tokens": 1,
                        "completion_tokens": 1,
                        "evren": {"routed_model": "vendor/m-large"},
                    },
                },
            )
        prompt = str(body["messages"][0]["content"])
        work_item_prompts_seen.append(prompt)
        if prompt in failing_prompts:
            return httpx.Response(503, json={"error": {"message": "capacity exhausted"}})
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [{"message": {"content": "1"}}],
                "usage": {
                    "prompt_tokens": 5,
                    "completion_tokens": 1,
                    "evren": {"routed_model": "vendor/m-large"},
                },
            },
        )

    store = ImmutableParquetStore(tmp_path / "store")
    policy = RetryPolicy(
        max_retries=1,
        base_delay_s=0.1,
        max_delay_s=45.0,
        max_total_wait_s=60.0,
        jitter_ratio=0.0,
        capacity_window_size=50,
        capacity_failure_rate_threshold=0.20,
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler_window), base_url="http://gw/v1"
    ) as client:
        res1 = await collect_outputs(
            items_60,
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            concurrency=1,
            retry_policy=policy,
            sleep=clock.sleep,
            now=clock,
        )

    assert res1.stopped_for_capacity is True
    assert res1.failed == 11
    assert res1.written == 39
    assert res1.skipped_for_capacity == 10
    assert res1.next_resume_at == (clock.now_utc + timedelta(seconds=45.0)).isoformat()
    assert len(store.iter_all()) == 39

    # Restart against healthy upstream completes the 21 missing items without overwriting the 39.
    fake_ok = FakeUpstream()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fake_ok.handler), base_url="http://gw/v1"
    ) as client:
        res2 = await collect_outputs(
            items_60,
            {"large": _tiers()["large"]},
            store,
            client=client,
            sampling_params=SAMPLING,
            repeats=1,
            concurrency=1,
            retry_policy=policy,
            sleep=clock.sleep,
            now=clock,
        )

    assert res2.stopped_for_capacity is False
    assert res2.skipped == 39
    assert res2.written == 21
    assert len(store.iter_all()) == 60
