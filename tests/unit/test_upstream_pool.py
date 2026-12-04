"""Y6: upstream connection pool is configurable and its exhaustion is reported distinctly.

`httpx.MockTransport` bypasses the connection pool, so these tests use a real local TCP server
that accepts requests and never answers, holding the only pooled connection busy.
"""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from sayzek.gateway.app import load_runtime_config
from sayzek.gateway.errors import GatewayError
from sayzek.gateway.upstream import UpstreamClient


@asynccontextmanager
async def _silent_server() -> AsyncIterator[int]:
    release = asyncio.Event()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(65536)
        await release.wait()  # never answer while the test runs
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        yield port
    finally:
        release.set()
        server.close()
        await server.wait_closed()


async def _assert_pool_exhausted(stream: bool) -> None:
    async with _silent_server() as port:
        client = UpstreamClient(
            base_url=f"http://127.0.0.1:{port}/v1",
            timeout_s=5.0,
            max_connections=1,
            pool_timeout_s=0.2,
        )
        busy = asyncio.create_task(client.chat_completion({"messages": []}))
        await asyncio.sleep(0.2)  # first request now holds the only connection
        start = time.perf_counter()
        with pytest.raises(GatewayError) as info:
            if stream:
                async for _ in client.stream_chat_completion({"messages": []}):
                    pass
            else:
                await client.chat_completion({"messages": []})
        elapsed = time.perf_counter() - start
        busy.cancel()
        await asyncio.gather(busy, return_exceptions=True)
        await client.aclose()

    assert info.value.code == "gateway_pool_exhausted"
    assert info.value.status_code == 503
    assert elapsed < 2.0  # pool timeout, not the 5 s upstream timeout


async def test_pool_exhaustion_is_not_reported_as_upstream_timeout() -> None:
    await _assert_pool_exhausted(stream=False)


async def test_stream_pool_exhaustion_is_not_reported_as_upstream_timeout() -> None:
    await _assert_pool_exhausted(stream=True)


def test_pool_settings_are_validated() -> None:
    with pytest.raises(ValueError, match="max_connections"):
        UpstreamClient(base_url="http://x/v1", max_connections=0)
    with pytest.raises(ValueError, match="pool_timeout_s"):
        UpstreamClient(base_url="http://x/v1", pool_timeout_s=0.0)


def test_runtime_config_reads_pool_settings(tmp_path: Path) -> None:
    gateway_yaml = tmp_path / "gateway.yaml"
    gateway_yaml.write_text(
        "upstream_max_connections: 8\nupstream_pool_timeout_s: 2.5\n", encoding="utf-8"
    )
    cfg = load_runtime_config(gateway_yaml, tmp_path / "missing-models.yaml")
    assert cfg.upstream_max_connections == 8
    assert cfg.upstream_pool_timeout_s == 2.5

    default = load_runtime_config(tmp_path / "none.yaml", tmp_path / "none-models.yaml")
    assert default.upstream_max_connections == 100
    assert default.upstream_pool_timeout_s is None  # falls back to upstream_timeout_s
