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


def test_load_runtime_config_reads_repo_yamls() -> None:
    """load_runtime_config builds a localhost-safe config from repo YAML files."""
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
