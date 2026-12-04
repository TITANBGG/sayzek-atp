"""Async upstream HTTP/SSE client for OpenAI-compatible model servers."""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

import httpx

from sayzek.gateway.errors import GatewayError

logger = logging.getLogger(__name__)


def _extract_retry_hints(response: httpx.Response) -> tuple[str | None, str | None]:
    """Extract optional `Retry-After` header and `resets_at` JSON field on 429/503."""
    retry_after = response.headers.get("retry-after")
    resets_at: str | None = None
    try:
        parsed: Any = response.json()
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        parsed = None
    if isinstance(parsed, dict):
        raw = parsed.get("resets_at")
        if raw is None and isinstance(parsed.get("error"), dict):
            raw = parsed["error"].get("resets_at")
        if raw is not None:
            resets_at = str(raw)
    return retry_after, resets_at


def _raise_for_upstream_status(
    status_code: int,
    *,
    retry_after: str | None = None,
    resets_at: str | None = None,
) -> None:
    """Map an upstream HTTP error status to an OpenAI-shaped GatewayError."""
    if status_code < 400:
        return
    if status_code == 503:
        raise GatewayError(
            status_code=503,
            message="Upstream model is at capacity; retry after a short delay.",
            error_type="service_unavailable_error",
            code="upstream_overloaded",
            retry_after=retry_after,
            resets_at=resets_at,
        )
    if status_code >= 500:
        raise GatewayError(
            status_code=502,
            message=f"Upstream server returned HTTP {status_code}.",
            error_type="bad_gateway_error",
            code="upstream_error",
        )
    if status_code == 429:
        raise GatewayError(
            status_code=429,
            message="Upstream provider rate limit or token quota exceeded.",
            error_type="rate_limit_error",
            code="upstream_rate_limited",
            retry_after=retry_after,
            resets_at=resets_at,
        )
    if status_code in (401, 403):
        raise GatewayError(
            status_code=502,
            message="Gateway is not authorized by the upstream provider.",
            error_type="bad_gateway_error",
            code="upstream_auth_error",
        )
    raise GatewayError(
        status_code=400,
        message=f"Upstream rejected request with HTTP {status_code}.",
        error_type="invalid_request_error",
        code="upstream_bad_request",
    )


def _pool_exhausted_error() -> GatewayError:
    """The gateway's own connection pool stayed full: not an upstream timeout (audit Y6)."""
    return GatewayError(
        status_code=503,
        message="Gateway upstream connection pool is exhausted; retry after a short delay.",
        error_type="service_unavailable_error",
        code="gateway_pool_exhausted",
    )


class UpstreamClient:
    """Forward non-streaming and SSE chat completion requests to an upstream server."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout_s: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
        max_connections: int = 100,
        pool_timeout_s: float | None = None,
    ) -> None:
        """Configure the async httpx client pointing at the upstream base URL.

        `api_key` is sent as a Bearer token for remote providers (e.g. EVREN, ADR-004).
        `max_connections` caps the connection pool; a request waits at most `pool_timeout_s`
        (default `timeout_s`) for a free connection and then fails as `gateway_pool_exhausted`.
        """
        if max_connections < 1:
            msg = f"max_connections must be >= 1, got {max_connections}"
            raise ValueError(msg)
        if pool_timeout_s is not None and pool_timeout_s <= 0.0:
            msg = f"pool_timeout_s must be > 0, got {pool_timeout_s}"
            raise ValueError(msg)
        normalized = base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else None
        self._client = httpx.AsyncClient(
            base_url=normalized,
            headers=headers,
            timeout=httpx.Timeout(
                timeout_s, pool=pool_timeout_s if pool_timeout_s is not None else timeout_s
            ),
            limits=httpx.Limits(
                max_connections=max_connections,
                max_keepalive_connections=min(20, max_connections),
            ),
            transport=transport,
        )

    async def aclose(self) -> None:
        """Close the underlying HTTP connection pool."""
        await self._client.aclose()

    async def chat_completion(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Forward a non-streaming /chat/completions request and validate JSON response."""
        return await self._post_json("/chat/completions", payload)

    async def embeddings(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Forward an /embeddings request over the same persistent connection (ADR-003)."""
        return await self._post_json("/embeddings", payload)

    async def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        """POST `payload` to `path`, map HTTP/transport errors and return the JSON object."""
        try:
            response = await self._client.post(path, json=payload)
        except httpx.PoolTimeout as exc:
            raise _pool_exhausted_error() from exc
        except httpx.TimeoutException as exc:
            raise GatewayError(
                status_code=504,
                message="Upstream model server timed out.",
                error_type="timeout_error",
                code="upstream_timeout",
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("Upstream connection error: %s", type(exc).__name__)
            raise GatewayError(
                status_code=502,
                message="Upstream connection error.",
                error_type="bad_gateway_error",
                code="upstream_connection_error",
            ) from exc

        if response.status_code in (429, 503):
            retry_after, resets_at = _extract_retry_hints(response)
            _raise_for_upstream_status(
                response.status_code, retry_after=retry_after, resets_at=resets_at
            )
        _raise_for_upstream_status(response.status_code)

        try:
            parsed: Any = response.json()
        except json.JSONDecodeError as exc:
            raise GatewayError(
                status_code=502,
                message="Upstream returned malformed JSON.",
                error_type="bad_gateway_error",
                code="upstream_invalid_json",
            ) from exc

        if not isinstance(parsed, dict):
            raise GatewayError(
                status_code=502,
                message="Upstream returned unexpected JSON structure.",
                error_type="bad_gateway_error",
                code="upstream_invalid_json",
            )
        return {str(k): v for k, v in parsed.items()}

    async def stream_chat_completion(self, payload: dict[str, Any]) -> AsyncGenerator[bytes, None]:
        """Stream raw SSE byte chunks from upstream and close immediately on cancel."""
        try:
            async with self._client.stream("POST", "/chat/completions", json=payload) as response:
                if response.status_code in (429, 503):
                    await response.aread()
                    retry_after, resets_at = _extract_retry_hints(response)
                    _raise_for_upstream_status(
                        response.status_code, retry_after=retry_after, resets_at=resets_at
                    )
                _raise_for_upstream_status(response.status_code)
                async for chunk in response.aiter_bytes():
                    yield chunk
        except asyncio.CancelledError:
            raise
        except httpx.PoolTimeout as exc:
            raise _pool_exhausted_error() from exc
        except httpx.TimeoutException as exc:
            raise GatewayError(
                status_code=504,
                message="Upstream model server stream timed out.",
                error_type="timeout_error",
                code="upstream_timeout",
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("Upstream streaming connection error: %s", type(exc).__name__)
            raise GatewayError(
                status_code=502,
                message="Upstream streaming connection error.",
                error_type="bad_gateway_error",
                code="upstream_connection_error",
            ) from exc
