"""Edge-case tests for YAML config loading, runtime gateway config, and CLI."""

from pathlib import Path

import pytest
import yaml

from sayzek.cli import main as cli_main
from sayzek.config import load_yaml_config
from sayzek.gateway import load_runtime_config

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_load_yaml_config_edge_cases(tmp_path: Path) -> None:
    """load_yaml_config handles empty files, rejects non-mappings, and errors on missing."""
    empty_file = tmp_path / "empty.yaml"
    empty_file.write_text("", encoding="utf-8")
    assert load_yaml_config(empty_file) == {}

    list_file = tmp_path / "list.yaml"
    list_file.write_text("- item1\n- item2\n", encoding="utf-8")
    with pytest.raises(TypeError, match="Expected mapping"):
        load_yaml_config(list_file)

    with pytest.raises(FileNotFoundError):
        load_yaml_config(tmp_path / "does-not-exist.yaml")


def test_load_runtime_config_reads_repo_yamls(monkeypatch: pytest.MonkeyPatch) -> None:
    """load_runtime_config builds a localhost-safe config from repo YAML files."""
    monkeypatch.setenv("SAYZEK_DEMO_API_KEY", "sk-test-demo")
    runtime = load_runtime_config(
        gateway_yaml=REPO_ROOT / "configs" / "gateway.yaml",
        models_yaml=REPO_ROOT / "configs" / "models.yaml",
    )
    assert runtime.host == "127.0.0.1"
    assert runtime.redact_payloads is True
    assert len(runtime.api_keys) == 1
    assert runtime.api_keys[0].tenant == "dev-tenant"
    assert {m.tier for m in runtime.models} == {"small", "medium", "large"}


def test_cli_main_help_and_missing_data_exit(tmp_path: Path) -> None:
    """CLI entrypoint prints help on empty args and exits 1 when store entries are missing."""
    assert cli_main([]) == 0
    missing_cfg = tmp_path / "missing_store.yaml"
    missing_cfg.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "experiment_id": "missing-store-test",
                "data_path": str(REPO_ROOT / "data" / "pilot" / "route_pilot.jsonl"),
                "models_config": str(REPO_ROOT / "configs" / "models.yaml"),
                "output_store_dir": str(tmp_path / "empty_store"),
                "runs_dir": str(tmp_path / "runs"),
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    assert cli_main(["eval", "run", str(missing_cfg)]) == 1


def test_cli_collect_quota_used_today_takes_max_with_local_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--quota-used-today` forwards to collector and uses max(cli, local_state)."""
    import json
    from datetime import UTC, datetime

    import httpx

    from sayzek.sim.collect import evren_quota_window_start

    now_utc = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)
    window_start = evren_quota_window_start(now_utc).isoformat()

    data = tmp_path / "pilot.jsonl"
    data.write_text(
        json.dumps(
            {
                "item_id": "i1",
                "package": "numeric",
                "prompt": "2 + 2?",
                "gold_answer": "4",
                "scorer_type": "numeric",
                "template_id": "t",
                "source_group_id": "g1",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    models = tmp_path / "models.yaml"
    models.write_text(
        yaml.safe_dump({"tiers": {"small": {"name": "m-s", "revision": "x"}}}),
        encoding="utf-8",
    )
    quota_state = tmp_path / "evren-quota.json"
    quota_state.write_text(
        json.dumps({"window_start": window_start, "used_today_tokens": 500.0}),
        encoding="utf-8",
    )
    cfg = tmp_path / "exp.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "experiment_id": "cli-quota-test",
                "seed": 42,
                "data_path": str(data),
                "models_config": str(models),
                "output_store_dir": str(tmp_path / "store"),
                "runs_dir": str(tmp_path / "runs"),
                "sampling_params": {"temperature": 0.7, "top_p": 0.95, "max_tokens": 16},
                "collect": {
                    "repeats": 1,
                    "concurrency": 1,
                    "daily_token_quota": 10000,
                    "quota_state_path": str(quota_state),
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "SAYZEK_UPSTREAM_BASE_URL=https://remote/v1\nSAYZEK_UPSTREAM_API_KEY=sk-test\n",
        encoding="utf-8",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        req = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": req["model"],
                "choices": [{"message": {"role": "assistant", "content": "4"}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 2,
                    "evren": {"routed_model": "v/m"},
                },
            },
        )

    from sayzek.sim import collect as collect_mod

    orig_run = collect_mod.run_collection_from_config

    def patched_run(
        config_path: Path,
        *,
        env_file: Path = Path(".env"),
        quota_used_today: int | None = None,
    ) -> Path:
        return orig_run(
            config_path,
            env_file=env_file,
            transport=httpx.MockTransport(handler),
            now=lambda: now_utc,
            quota_used_today=quota_used_today,
        )

    monkeypatch.setattr("sayzek.cli.run_collection_from_config", patched_run)

    # Case 1: CLI value (1200) > local state (500) -> 1200 + 24 = 1224
    rc1 = cli_main(
        ["eval", "collect", str(cfg), "--env-file", str(env), "--quota-used-today", "1200"]
    )
    assert rc1 == 0
    saved1 = json.loads(quota_state.read_text(encoding="utf-8"))
    assert saved1["used_today_tokens"] == pytest.approx(1224.0)

    # Case 2: CLI (300) < local state (1224) -> keeps 1224 (existing item skipped, probe uses 12).
    rc2 = cli_main(
        ["eval", "collect", str(cfg), "--env-file", str(env), "--quota-used-today", "300"]
    )
    assert rc2 == 0
    saved2 = json.loads(quota_state.read_text(encoding="utf-8"))
    assert saved2["used_today_tokens"] == pytest.approx(1236.0)

    assert cli_main(["eval", "collect", str(cfg), "--quota-used-today", "-1"]) == 1
