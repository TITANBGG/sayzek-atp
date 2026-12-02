"""Unit tests for the oracle output collector (EVREN pilot runs)."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from sayzek.config import load_env_file
from sayzek.sim import (
    CollectError,
    RevisionDriftError,
    RouteItem,
    TierPricing,
    collect_outputs,
    simulate_b0_b1,
)
from sayzek.store import ImmutableParquetStore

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
    summaries, _ = simulate_b0_b1(_items(), store, resolved, sampling_params=SAMPLING)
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


def test_load_env_file_parses_and_keeps_existing(tmp_path: Path) -> None:
    """`.env` lines become a mapping; comments, blanks and quotes are handled."""
    env = tmp_path / ".env"
    env.write_text('# comment\n\nA=1\nB = "two"\nC=x=y\n', encoding="utf-8")
    assert load_env_file(env) == {"A": "1", "B": "two", "C": "x=y"}
    assert load_env_file(tmp_path / "missing") == {}


def test_run_collection_from_config_goes_through_gateway(tmp_path: Path) -> None:
    """End-to-end: config → in-process gateway → upstream; manifest, telemetry, store written."""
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
