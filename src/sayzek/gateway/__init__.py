"""OpenAI-compatible pass-through gateway module (Phase 0)."""

from sayzek.gateway.app import (
    GatewayRuntimeConfig,
    ModelInfo,
    app,
    create_app,
    load_runtime_config,
)
from sayzek.gateway.auth import ApiKeyPolicy, AuthAndQuotaGuard
from sayzek.gateway.errors import GatewayError, openai_error_response
from sayzek.gateway.upstream import UpstreamClient

__all__ = [
    "ApiKeyPolicy",
    "AuthAndQuotaGuard",
    "GatewayError",
    "GatewayRuntimeConfig",
    "ModelInfo",
    "UpstreamClient",
    "app",
    "create_app",
    "load_runtime_config",
    "openai_error_response",
]
