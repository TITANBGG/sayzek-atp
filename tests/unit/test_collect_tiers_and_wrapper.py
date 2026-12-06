"""TDD tests for Kart A: `--tiers` filter in collector/CLI and resilient wrapper."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from sayzek.cli import main as cli_main
from sayzek.gateway.app import load_runtime_config
from sayzek.manifest import RunManifest
from sayzek.sim import (
    CollectError,
    CollectResult,
    RevisionDriftError,
    RouteItem,
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
    resolve_output_key,
)
from sayzek.store import ImmutableParquetStore

FIXED_NOW = datetime(2026, 12, 6, 21, 0, 0, tzinfo=UTC)


def _write_test_fixture(
    tmp_path: Path,
    *,
    n_items: int = 2,
    repeats: int = 1,
    wrapper_max_attempts: int = 4,
    wrapper_wait_s: float = 12.5,
    max_total_wait_s: float = 1.0,
) -> tuple[Path, Path, Path, Path, Path]:
    items = [
        RouteItem(
            item_id=f"it-{i}",
            package="numeric",
            prompt=f"{i}+1 kaç?",
            gold_answer=str(i + 1),
            scorer_type="numeric",
            template_id=f"tpl-{i}",
            source_group_id=f"grp-{i}",
        )
        for i in range(n_items)
    ]
    data_path = tmp_path / "items.jsonl"
    data_path.write_text("".join(it.model_dump_json() + "\n" for it in items), encoding="utf-8")

    models_path = tmp_path / "models.yaml"
    models_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "defaults": {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
                "tiers": {
                    "small": {
                        "name": "m-small",
                        "revision": "m-small@vendor/small",
                        "context_window": 32768,
                        "price_per_1m_in_usd": 0.4,
                        "price_per_1m_out_usd": 1.2,
                    },
                    "medium": {
                        "name": "m-medium",
                        "revision": "m-medium@vendor/medium",
                        "context_window": 32768,
                        "price_per_1m_in_usd": 0.6,
                        "price_per_1m_out_usd": 1.8,
                    },
                    "large": {
                        "name": "m-large",
                        "revision": "m-large@vendor/large",
                        "context_window": 65536,
                        "price_per_1m_in_usd": 5.0,
                        "price_per_1m_out_usd": 16.0,
                        "extra_body": {"chat_template_kwargs": {"enable_thinking": True}},
                    },
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    store_dir = tmp_path / "store-v1"
    runs_dir = tmp_path / "runs"
    cfg_path = tmp_path / "exp.yaml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "experiment_id": "kart-a-test",
                "seed": 42,
                "key_version": "v1",
                "data_path": str(data_path),
                "models_config": str(models_path),
                "output_store_dir": str(store_dir),
                "runs_dir": str(runs_dir),
                "sampling_params": {"temperature": 0.7, "top_p": 0.95, "max_tokens": 64},
                "tier_sampling_params": {
                    "large": {
                        "max_tokens": 4096,
                        "chat_template_kwargs": {"enable_thinking": True},
                    }
                },
                "collect": {
                    "repeats": repeats,
                    "concurrency": 1,
                    "max_retries": 2,
                    "retry_base_delay_s": 0.01,
                    "retry_max_delay_s": 0.05,
                    "max_total_wait_s": max_total_wait_s,
                    "retry_jitter_ratio": 0.0,
                    "daily_token_quota": 1_000_000,
                    "wrapper_max_attempts": wrapper_max_attempts,
                    "wrapper_wait_s": wrapper_wait_s,
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    env_path = tmp_path / ".env"
    env_path.write_text(
        "SAYZEK_UPSTREAM_BASE_URL=https://remote/v1\nSAYZEK_UPSTREAM_API_KEY=sk-test\n",
        encoding="utf-8",
    )
    return cfg_path, env_path, models_path, data_path, store_dir


def _evren_ok(model: str, content: str = "2") -> httpx.Response:
    routed = {
        "m-small": "vendor/small",
        "m-medium": "vendor/medium",
        "m-large": "vendor/large",
    }[model]
    return httpx.Response(
        200,
        json={
            "model": model,
            "system_fingerprint": "fp-1",
            "choices": [
                {"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
            ],
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 2,
                "evren": {"routed_model": routed},
            },
        },
    )


async def _no_sleep(_seconds: float) -> None:
    return None


def test_tiers_filter_pins_only_selected_and_preserves_store_keys(tmp_path: Path) -> None:
    """`tiers_filter` probes only selected tiers, preserves v1 keys, and resumes seamlessly."""
    from sayzek.sim.collect import run_collection_from_config

    cfg_path, env_path, models_path, data_path, store_dir = _write_test_fixture(
        tmp_path, n_items=2, repeats=2
    )
    seen_models_1: list[str] = []

    def handler_no_large(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        model = str(body["model"])
        seen_models_1.append(model)
        if model == "m-large":
            return httpx.Response(503, json={"error": {"message": "overloaded"}})
        return _evren_ok(model)

    run_dir_1 = run_collection_from_config(
        cfg_path,
        env_file=env_path,
        transport=httpx.MockTransport(handler_no_large),
        sleep=_no_sleep,
        now=lambda: FIXED_NOW,
        tiers_filter=("small", "medium"),
    )
    assert "m-large" not in seen_models_1
    assert set(seen_models_1) == {"m-small", "m-medium"}

    res1 = CollectResult.model_validate_json((run_dir_1 / "collect_result.json").read_text("utf-8"))
    assert set(res1.revisions) == {"small", "medium"}
    assert res1.written == 8  # 2 items * 2 repeats * 2 tiers
    assert res1.skipped == 0
    assert res1.failed == 0

    manifest1 = RunManifest.model_validate_json((run_dir_1 / "manifest.json").read_text("utf-8"))
    assert manifest1.server_settings["selected_tiers"] == ["small", "medium"]

    # Verify stored keys match canonical `resolve_output_key` from full 3-tier metadata.
    store = ImmutableParquetStore(store_dir)
    all_tiers = load_tier_pricing(models_path)
    items = load_route_items(data_path)
    sampling, tier_sampling = load_sampling_config(
        yaml.safe_load(cfg_path.read_text("utf-8")), cfg_path
    )
    runtime = load_runtime_config(gateway_yaml=tmp_path / "none.yaml", models_yaml=models_path)

    expected_keys: set[str] = set()
    for tier_name in ("small", "medium"):
        for item in items:
            for rep in range(2):
                k = resolve_output_key(
                    key_version="v1",
                    item=item,
                    tier=all_tiers[tier_name],
                    model_revision=all_tiers[tier_name].revision,
                    sampling_params=sampling,
                    tier_sampling_params=tier_sampling.get(tier_name),
                    default_body=runtime.default_body,
                    repeat_idx=rep,
                    base_seed=42,
                    request_logprobs=True,
                    top_logprobs=5,
                )
                expected_keys.add(k)
                assert store.get(k) is not None

    actual_keys = {rec.content_hash for rec in store.iter_all()}
    assert actual_keys == expected_keys

    # Also compare directly against an unfiltered 3-tier run into a separate store.
    unfiltered_cfg = tmp_path / "exp_unfiltered.yaml"
    raw_cfg = yaml.safe_load(cfg_path.read_text("utf-8"))
    raw_cfg["output_store_dir"] = str(tmp_path / "store-unfiltered")
    unfiltered_cfg.write_text(yaml.safe_dump(raw_cfg, sort_keys=False), encoding="utf-8")
    run_collection_from_config(
        unfiltered_cfg,
        env_file=env_path,
        transport=httpx.MockTransport(lambda req: _evren_ok(str(json.loads(req.content)["model"]))),
        sleep=_no_sleep,
        now=lambda: FIXED_NOW,
    )
    unfiltered_keys_sm = {
        rec.content_hash
        for rec in ImmutableParquetStore(tmp_path / "store-unfiltered").iter_all()
        if rec.tier in ("small", "medium")
    }
    assert actual_keys == unfiltered_keys_sm

    # Re-running unfiltered on the partial store must skip all 8 small/medium
    # records and fetch only large.
    seen_models_2: list[str] = []

    def handler_all_ok(request: httpx.Request) -> httpx.Response:
        model = str(json.loads(request.content)["model"])
        seen_models_2.append(model)
        return _evren_ok(model)

    run_dir_2 = run_collection_from_config(
        cfg_path,
        env_file=env_path,
        transport=httpx.MockTransport(handler_all_ok),
        sleep=_no_sleep,
        now=lambda: FIXED_NOW,
    )
    res2 = CollectResult.model_validate_json((run_dir_2 / "collect_result.json").read_text("utf-8"))
    assert res2.skipped == 8
    assert res2.written == 4
    # small and medium were only probed once each; only large ran the 4 item calls.
    assert seen_models_2.count("m-small") == 1
    assert seen_models_2.count("m-medium") == 1
    assert seen_models_2.count("m-large") == 5


def test_cli_collect_tiers_flag_and_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`sayzek eval collect --tiers` validates tier strings and forwards parsed tuple."""
    cfg_path, env_path, _, _, _ = _write_test_fixture(tmp_path)
    captured: list[tuple[str, ...] | None] = []

    def fake_run(
        config_path: Path,
        *,
        env_file: Path = Path(".env"),
        quota_used_today: int | None = None,
        tiers_filter: tuple[str, ...] | None = None,
    ) -> Path:
        _ = (config_path, env_file, quota_used_today)
        captured.append(tiers_filter)
        return tmp_path / "run"

    monkeypatch.setattr("sayzek.cli.run_collection_from_config", fake_run)

    assert (
        cli_main(
            [
                "eval",
                "collect",
                str(cfg_path),
                "--env-file",
                str(env_path),
                "--tiers",
                "small, medium,small",
            ]
        )
        == 0
    )
    assert captured == [("small", "medium")]

    for bad in ("", "   ", "small,,medium"):
        assert (
            cli_main(
                ["eval", "collect", str(cfg_path), "--env-file", str(env_path), "--tiers", bad]
            )
            == 1
        )

    from sayzek.sim.collect import run_collection_from_config

    with pytest.raises(ValueError, match="Unknown tier"):
        run_collection_from_config(cfg_path, env_file=env_path, tiers_filter=("nonexistent",))


def test_resilient_wrapper_restarts_on_capacity_and_skips_existing(tmp_path: Path) -> None:
    """Wrapper sleeps `wrapper_wait_s` on capacity stop, restarts, and skips stored items."""
    from scripts.collect_resilient import run_resilient_collection

    from sayzek.sim.collect import run_collection_from_config

    cfg_path, env_path, _, _, store_dir = _write_test_fixture(
        tmp_path, n_items=2, repeats=1, wrapper_max_attempts=3, wrapper_wait_s=42.0
    )
    attempt_counter = 0
    seen_prompts_per_attempt: dict[int, list[str]] = {}

    def make_transport(attempt: int) -> httpx.MockTransport:
        item_calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal item_calls
            body = json.loads(request.content)
            model = str(body["model"])
            prompt = str(body["messages"][-1]["content"])
            seen_prompts_per_attempt.setdefault(attempt, []).append(f"{model}:{prompt}")
            if prompt == "Merhaba":
                return _evren_ok(model)
            item_calls += 1
            # Attempt 1 completes 1st item, then trips capacity circuit breaker on 2nd call.
            if attempt == 1 and item_calls == 2:
                return httpx.Response(
                    503,
                    headers={"Retry-After": "600"},
                    json={"error": {"message": "model_capacity_exhausted"}},
                )
            return _evren_ok(model)

        return httpx.MockTransport(handler)

    def runner(
        c_path: Path,
        *,
        env_file: Path = Path(".env"),
        quota_used_today: int | None = None,
        tiers_filter: tuple[str, ...] | None = None,
    ) -> Path:
        nonlocal attempt_counter
        attempt_counter += 1
        return run_collection_from_config(
            c_path,
            env_file=env_file,
            transport=make_transport(attempt_counter),
            sleep=_no_sleep,
            now=lambda: FIXED_NOW + timedelta(seconds=attempt_counter * 42),
            quota_used_today=quota_used_today,
            tiers_filter=tiers_filter,
        )

    sleeps: list[float] = []
    summary = run_resilient_collection(
        cfg_path,
        env_file=env_path,
        tiers_filter=("small",),
        runner=runner,
        sleep=sleeps.append,
    )
    assert summary.exit_code == 0
    assert summary.stop_reason == "complete"
    assert summary.attempts == 2
    assert sleeps == [42.0]
    assert len(summary.run_dirs) == 2

    res1 = CollectResult.model_validate_json(
        (summary.run_dirs[0] / "collect_result.json").read_text("utf-8")
    )
    assert res1.stopped_for_capacity is True
    assert res1.capacity_stop_reason == "capacity_wait_exceeded_max_total_wait"
    assert res1.written == 1

    res2 = CollectResult.model_validate_json(
        (summary.run_dirs[1] / "collect_result.json").read_text("utf-8")
    )
    assert res2.skipped == 1
    assert res2.written == 1
    assert res2.stopped_for_capacity is False
    # Attempt 2 never re-requested the already-stored item ("0+1 kaç?").
    assert "m-small:0+1 kaç?" not in seen_prompts_per_attempt[2]
    assert len(ImmutableParquetStore(store_dir).iter_all()) == 2


def test_resilient_wrapper_restarts_on_probe_503_collect_error(tmp_path: Path) -> None:
    """Wrapper treats probe-level HTTP 503 CollectError as capacity and retries cleanly."""
    from scripts.collect_resilient import run_resilient_collection

    from sayzek.sim.collect import run_collection_from_config

    cfg_path, env_path, _, _, store_dir = _write_test_fixture(
        tmp_path, n_items=1, repeats=1, wrapper_max_attempts=3, wrapper_wait_s=15.0
    )
    attempt = 0

    def runner(
        c_path: Path,
        *,
        env_file: Path = Path(".env"),
        quota_used_today: int | None = None,
        tiers_filter: tuple[str, ...] | None = None,
    ) -> Path:
        nonlocal attempt
        attempt += 1

        def handler(request: httpx.Request) -> httpx.Response:
            model = str(json.loads(request.content)["model"])
            if attempt == 1 and model == "m-large":
                return httpx.Response(
                    503,
                    headers={"Retry-After": "900"},
                    json={"error": {"code": "upstream_overloaded"}},
                )
            return _evren_ok(model)

        return run_collection_from_config(
            c_path,
            env_file=env_file,
            transport=httpx.MockTransport(handler),
            sleep=_no_sleep,
            now=lambda: FIXED_NOW + timedelta(seconds=attempt * 15),
            quota_used_today=quota_used_today,
            tiers_filter=tiers_filter,
        )

    sleeps: list[float] = []
    summary = run_resilient_collection(
        cfg_path, env_file=env_path, runner=runner, sleep=sleeps.append
    )
    assert summary.exit_code == 0
    assert summary.stop_reason == "complete"
    assert summary.attempts == 2
    assert sleeps == [15.0]
    assert len(ImmutableParquetStore(store_dir).iter_all()) == 3


def test_resilient_wrapper_stops_immediately_on_revision_drift(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Wrapper MUST stop immediately on RevisionDriftError and log clear reason."""
    from scripts.collect_resilient import run_resilient_collection

    cfg_path, env_path, _, _, _ = _write_test_fixture(
        tmp_path, wrapper_max_attempts=5, wrapper_wait_s=10.0
    )
    calls = 0

    def runner(
        _c_path: Path,
        *,
        env_file: Path = Path(".env"),
        quota_used_today: int | None = None,
        tiers_filter: tuple[str, ...] | None = None,
    ) -> Path:
        nonlocal calls
        _ = (env_file, quota_used_today, tiers_filter)
        calls += 1
        if calls == 1:
            raise CollectError("HTTP 503 after 7 retries", status_code=503)
        raise RevisionDriftError(
            "Probe revision for large is glm-5.3@zai/new-rev, registered glm-5.3@zai/glm-5.3-fp8"
        )

    sleeps: list[float] = []
    with caplog.at_level(logging.ERROR):
        summary = run_resilient_collection(
            cfg_path, env_file=env_path, runner=runner, sleep=sleeps.append
        )

    assert summary.exit_code != 0
    assert summary.stop_reason == "revision_drift"
    assert summary.attempts == 2
    assert calls == 2
    assert sleeps == [10.0]
    assert "glm-5.3@zai/new-rev" in (summary.detail or "")
    assert any("drift" in rec.message.lower() for rec in caplog.records)


def test_resilient_wrapper_handles_non_capacity_quota_exhaustion_and_cli(tmp_path: Path) -> None:
    """Wrapper stops on non-capacity/quota errors, honors max_attempts, and validates config."""
    from scripts.collect_resilient import main as wrapper_main
    from scripts.collect_resilient import run_resilient_collection

    cfg_path, env_path, _, _, _ = _write_test_fixture(
        tmp_path, wrapper_max_attempts=3, wrapper_wait_s=5.0
    )

    # Non-capacity CollectError (e.g. HTTP 400) -> no retry.
    def err_runner(*_a: Any, **_kw: Any) -> Path:
        raise CollectError("HTTP 400 bad request", status_code=400)

    sleeps_1: list[float] = []
    s_err = run_resilient_collection(
        cfg_path, env_file=env_path, runner=err_runner, sleep=sleeps_1.append
    )
    assert s_err.exit_code == 1
    assert s_err.stop_reason == "error"
    assert s_err.attempts == 1
    assert sleeps_1 == []

    # Quota stop -> no retry, distinct stop_reason.
    quota_dir = tmp_path / "q_run"
    quota_dir.mkdir()
    (quota_dir / "collect_result.json").write_text(
        CollectResult(
            revisions={"small": "x"},
            stopped_for_quota=True,
            quota_stop_reason="daily_quota_reached",
            next_quota_reset_at="2026-12-07T00:00:00+00:00",
        ).model_dump_json(),
        encoding="utf-8",
    )
    s_quota = run_resilient_collection(
        cfg_path, env_file=env_path, runner=lambda *_a, **_kw: quota_dir, sleep=[].append
    )
    assert s_quota.exit_code != 0
    assert s_quota.stop_reason == "quota"
    assert s_quota.attempts == 1

    # Persistent capacity 503 -> exponential backoff capped cleanly, exits 2 when stall budget hit.
    stall_cfg = tmp_path / "stall.yaml"
    stall_raw = yaml.safe_load(cfg_path.read_text("utf-8"))
    stall_raw["collect"].pop("wrapper_max_attempts", None)
    stall_raw["collect"]["wrapper_wait_s"] = 5.0
    stall_raw["collect"]["wrapper_max_wait_s"] = 20.0
    stall_raw["collect"]["wrapper_max_stall_s"] = 20.0
    stall_cfg.write_text(yaml.safe_dump(stall_raw, sort_keys=False), encoding="utf-8")

    sleeps_2: list[float] = []
    clock = [0.0]

    def fake_sleep_2(sec: float) -> None:
        sleeps_2.append(sec)
        clock[0] += sec

    def cap_runner(*_a: Any, **_kw: Any) -> Path:
        raise CollectError("HTTP 503 capacity", status_code=503, capacity_trip=True)

    s_cap = run_resilient_collection(
        stall_cfg,
        env_file=env_path,
        runner=cap_runner,
        sleep=fake_sleep_2,
        monotonic=lambda: clock[0],
    )
    assert s_cap.exit_code == 2
    assert s_cap.stop_reason == "capacity_stall_exceeded"
    assert s_cap.attempts == 3
    assert sleeps_2 == [5.0, 10.0]

    # Invalid wrapper parameters in config -> exit code 1 via CLI.
    bad_cfg = tmp_path / "bad.yaml"
    bad_raw = yaml.safe_load(cfg_path.read_text("utf-8"))
    bad_raw["collect"]["wrapper_max_stall_s"] = -1.0
    bad_cfg.write_text(yaml.safe_dump(bad_raw, sort_keys=False), encoding="utf-8")
    assert wrapper_main([str(bad_cfg)]) == 1
    assert wrapper_main([str(cfg_path), "--tiers", "small,,large"]) == 1
