"""Smoke tests for package metadata, settings defaults, and YAML configs."""

from pathlib import Path

from sayzek import __version__
from sayzek.config import GatewaySettings, load_yaml_config

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_package_version_is_defined() -> None:
    """Package exposes a semantic version string."""
    assert __version__ == "0.0.1"


def test_gateway_settings_secure_defaults() -> None:
    """Gateway binds to localhost and enables payload redaction by default."""
    settings = GatewaySettings()
    assert settings.gateway_host == "127.0.0.1"
    assert settings.redact_payloads is True


def test_configs_load_as_mappings() -> None:
    """All Phase 0 YAML config files parse cleanly."""
    config_paths = [
        REPO_ROOT / "configs" / "models.yaml",
        REPO_ROOT / "configs" / "gateway.yaml",
        REPO_ROOT / "configs" / "experiments" / "pilot-b0-b1.yaml",
    ]
    for path in config_paths:
        parsed = load_yaml_config(path)
        assert isinstance(parsed, dict)
        assert parsed["schema_version"] == 1
