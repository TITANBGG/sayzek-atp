"""Async upstream HTTP/SSE client for OpenAI-compatible model servers."""

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any

import httpx

from sayzek.gateway.errors import GatewayError


class UpstreamClient:
    """Forward non-streaming and SSE chat completion requests to an upstream server."""

    def __init__(
        self,
        *,
        base_url: str,
        timeout_s: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Configure the async httpx client pointing at the upstream base URL."""
        normalized = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=normalized,
            timeout=httpx.Timeout(timeout_s),
            transport=transport,
        )

    async def aclose(self) -> None:
        """Close the underlying HTTP connection pool."""
        await self._client.aclose()

    async def chat_completion(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Forward a non-streaming /chat/completions request and validate JSON response."""
        try:
            response = await self._client.post("/chat/completions", json=payload)
        except httpx.TimeoutException as exc:
            raise GatewayError(
                status_code=504,
                message="Upstream model server timed out.",
                error_type="timeout_error",
                code="upstream_timeout",
            ) from exc
        except httpx.HTTPError as exc:
            raise GatewayError(
                status_code=502,
                message=f"Upstream connection error: {exc}",
                error_type="bad_gateway_error",
                code="upstream_connection_error",
            ) from exc

        if response.status_code >= 500:
            raise GatewayError(
                status_code=502,
                message=f"Upstream server returned HTTP {response.status_code}.",
                error_type="bad_gateway_error",
                code="upstream_error",
            )
        if response.status_code >= 400:
            raise GatewayError(
                status_code=400,
                message=f"Upstream rejected request with HTTP {response.status_code}.",
                error_type="invalid_request_error",
                code="upstream_bad_request",
            )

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
                if response.status_code >= 500:
                    raise GatewayError(
                        status_code=502,
                        message=f"Upstream server returned HTTP {response.status_code}.",
                        error_type="bad_gateway_error",
                        code="upstream_error",
                    )
                if response.status_code >= 400:
                    raise GatewayError(
                        status_code=400,
                        message=f"Upstream rejected request with HTTP {response.status_code}.",
                        error_type="invalid_request_error",
                        code="upstream_bad_request",
                    )
                async for chunk in response.aiter_bytes():
                    yield chunk
        except asyncio.CancelledError:
            raise
        except httpx.TimeoutException as exc:
            raise GatewayError(
                status_code=504,
                message="Upstream model server stream timed out.",
                error_type="timeout_error",
                code="upstream_timeout",
            ) from exc
        except httpx.HTTPError as exc:
            raise GatewayError(
                status_code=502,
                message=f"Upstream streaming connection error: {exc}",
                error_type="bad_gateway_error",
                code="upstream_connection_error",
            ) from exc
