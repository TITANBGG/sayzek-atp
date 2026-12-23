"""Post JSON to EVREN for measurement scripts, with retries, latency and usage per call."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Self

import httpx

from sayzek.cache.embedder import extract_embedding_usage

_RETRYABLE = frozenset({408, 429, 500, 502, 503, 504})


@dataclass(frozen=True)
class Reply:
    """A successful answer; `latency_ms` covers only the attempt that succeeded."""

    body: dict[str, Any]
    latency_ms: float
    retries: int


class EvrenCaller:
    """Persistent client with a cap on requests in flight (EVREN allows two per key)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        concurrency: int = 2,
        timeout_s: float = 60.0,
        max_retries: int = 6,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_s,
            transport=transport,
        )
        self._slots = asyncio.Semaphore(concurrency)
        self._max_retries = max_retries
        self._sleep = sleep

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self._client.aclose()

    async def post(self, path: str, payload: Mapping[str, Any]) -> Reply:
        """Return the JSON answer, retrying a busy server and lost connections."""
        async with self._slots:
            for attempt in range(self._max_retries + 1):
                started = time.perf_counter()
                wait = min(30.0, 2.0**attempt)
                try:
                    response = await self._client.post(path, json=dict(payload))
                except httpx.TransportError as exc:
                    problem = type(exc).__name__
                else:
                    if response.status_code == 200:
                        latency_ms = (time.perf_counter() - started) * 1000.0
                        return Reply(response.json(), latency_ms, attempt)
                    problem = f"HTTP {response.status_code}: {response.text[:200]}"
                    if response.status_code not in _RETRYABLE:
                        raise RuntimeError(f"{path} rejected: {problem}")
                    hint = response.headers.get("retry-after", "")
                    wait = float(hint) if hint.isdigit() else wait
                if attempt < self._max_retries:
                    await self._sleep(wait)
            raise RuntimeError(f"{path} failed after {self._max_retries} retries: {problem}")


def usage_of(body: Mapping[str, Any]) -> tuple[int, int, float]:
    """Return `(tokens_in, tokens_out, credits_cr)` of any EVREN answer."""
    tokens_in, total, credits_cr = extract_embedding_usage(body)
    return tokens_in, max(0, total - tokens_in), credits_cr


def revision_of(body: Mapping[str, Any], model: str) -> str:
    """Return `model@routed_model`, the revision recorded for Hard Gate 8."""
    usage = body.get("usage")
    evren = usage.get("evren") if isinstance(usage, Mapping) else None
    routed = evren.get("routed_model") if isinstance(evren, Mapping) else None
    return f"{model}@{routed or body.get('model', 'unknown')}"
