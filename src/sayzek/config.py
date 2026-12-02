"""Typed configuration loading for SAYZEK-ATP."""

from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class GatewaySettings(BaseSettings):
    """Runtime settings for the OpenAI-compatible gateway."""

    model_config = SettingsConfigDict(env_prefix="SAYZEK_", extra="ignore")

    env: str = "dev"
    gateway_host: str = Field(default="127.0.0.1")
    gateway_port: int = Field(default=8000, ge=1, le=65535)
    upstream_base_url: str = "http://127.0.0.1:11434/v1"
    redact_payloads: bool = True
    retention_days: int = Field(default=30, ge=1)
    upstream_timeout_s: float = Field(default=60.0, gt=0.0)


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
