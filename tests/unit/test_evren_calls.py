"""Tests for the measurement client in `scripts/evren_calls.py`."""

from __future__ import annotations

import json

import httpx
import pytest
from scripts.evren_calls import EvrenCaller, revision_of, usage_of

BODY = {
    "model": "vendor/m",
    "usage": {
        "prompt_tokens": 10,
        "total_tokens": 13,
        "evren": {"credits_charged_cr": "0.0002", "routed_model": "vendor/m-8b"},
    },
}


def _caller(replies: list[httpx.Response], waits: list[float], **kwargs: int) -> EvrenCaller:
    queue = iter(replies)

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    return EvrenCaller(
        "http://evren.test/v1",
        "secret-key",
        transport=httpx.MockTransport(lambda _request: next(queue)),
        sleep=sleep,
        **kwargs,
    )


async def test_retries_a_busy_server_and_waits_as_told() -> None:
    waits: list[float] = []
    busy = httpx.Response(429, headers={"retry-after": "7"}, json={})
    async with _caller([busy, httpx.Response(200, json=BODY)], waits) as caller:
        reply = await caller.post("rerank", {"model": "m"})
    assert (reply.body, reply.retries, waits) == (BODY, 1, [7.0])


async def test_gives_up_with_the_status_but_without_the_key() -> None:
    waits: list[float] = []
    replies = [httpx.Response(503, json={}) for _ in range(3)]
    async with _caller(replies, waits, max_retries=2) as caller:
        with pytest.raises(RuntimeError, match="503") as error:
            await caller.post("rerank", {"model": "m"})
    assert len(waits) == 2
    assert "secret-key" not in str(error.value)


async def test_does_not_repeat_a_rejected_request() -> None:
    waits: list[float] = []
    rejected = httpx.Response(400, json={"error": {"message": "bad field"}})
    async with _caller([rejected], waits) as caller:
        with pytest.raises(RuntimeError, match="400.*bad field"):
            await caller.post("rerank", {"model": "m"})
    assert waits == []


async def test_sends_the_payload_to_the_versioned_path() -> None:
    seen: list[tuple[str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json=BODY)

    async with EvrenCaller(
        "http://evren.test/v1/", "k", transport=httpx.MockTransport(handler)
    ) as caller:
        await caller.post("rerank", {"model": "m"})
    assert seen == [("http://evren.test/v1/rerank", {"model": "m"})]


def test_reads_usage_and_revision() -> None:
    assert usage_of(BODY) == (10, 3, 0.0002)
    assert revision_of(BODY, "m") == "m@vendor/m-8b"
    assert usage_of({}) == (0, 0, 0.0)
