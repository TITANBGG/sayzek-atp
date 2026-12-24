"""Typed configuration loading for SAYZEK-ATP."""

import copy
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ALLOWED_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "::1", "localhost"})


def validate_loopback_host(value: str) -> str:
    """Validate that a gateway bind address stays strictly on loopback."""
    normalized = value.strip()
    if normalized.lower() not in ALLOWED_LOOPBACK_HOSTS:
        msg = f"Gateway host must be a loopback address (127.0.0.1, ::1, localhost); got {value!r}."
        raise ValueError(msg)
    return normalized.lower() if normalized.lower() == "localhost" else normalized


class GatewaySettings(BaseSettings):
    """Runtime settings for the OpenAI-compatible gateway."""

    model_config = SettingsConfigDict(env_prefix="SAYZEK_", extra="ignore")

    env: str = "dev"
    gateway_host: str = Field(default="127.0.0.1")
    gateway_port: int = Field(default=8000, ge=1, le=65535)
    # Tier registry; `configs/models.yaml` holds the middle tier of the runs before 2026-12-24.
    gateway_models: Path = Path("configs/models-thinking-middle.yaml")
    upstream_base_url: str = "http://127.0.0.1:11434/v1"
    upstream_api_key: SecretStr | None = None
    redact_payloads: bool = True
    retention_days: int = Field(default=30, ge=1)
    upstream_timeout_s: float = Field(default=60.0, gt=0.0)

    @field_validator("gateway_host")
    @classmethod
    def _validate_gateway_host(cls, value: str) -> str:
        return validate_loopback_host(value)


def load_env_file(path: Path) -> dict[str, str]:
    """Parse a simple `KEY=VALUE` dotenv file; missing files yield an empty mapping."""
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def load_yaml_config(path: Path) -> dict[str, Any]:
    """Load a YAML configuration file and return a top-level mapping."""
    with path.open("r", encoding="utf-8") as handle:
        loaded: Any = yaml.safe_load(handle)
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        msg = f"Expected mapping in YAML config: {path}"
        raise TypeError(msg)
    return {str(key): value for key, value in loaded.items()}


def deep_merge_dicts(
    base: Mapping[str, Any],
    override: Mapping[str, Any],
) -> dict[str, Any]:
    """Recursively merge two mappings where `override` wins cleanly without aliasing inputs."""
    merged: dict[str, Any] = {str(k): copy.deepcopy(v) for k, v in base.items()}
    for raw_key, override_val in override.items():
        key = str(raw_key)
        base_val = merged.get(key)
        if isinstance(base_val, Mapping) and isinstance(override_val, Mapping):
            merged[key] = deep_merge_dicts(base_val, override_val)
        else:
            merged[key] = copy.deepcopy(override_val)
    return merged
