"""Deterministic OpenAI-compatible mock upstream provider for tests."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx


@dataclass
class MockProviderState:
    """Observable call history and cancellation signals from mock upstream."""

    requests: list[dict[str, Any]] = field(default_factory=list)
    stream_cancelled: asyncio.Event = field(default_factory=asyncio.Event)
    mode: str = "ok"
    stream_chunk_delay_s: float = 0.0
    on_stream_chunk: Callable[[], None] | None = None


class _SseStream(httpx.AsyncByteStream):
    """Async byte stream yielding SSE chunks with optional slow/cancel behavior."""

    def __init__(
        self,
        chunks: list[bytes],
        state: MockProviderState,
        *,
        infinite_after: bool = False,
        chunk_delay_s: float = 0.0,
        on_chunk: Callable[[], None] | None = None,
    ) -> None:
        self._chunks = chunks
        self._state = state
        self._infinite_after = infinite_after
        self._chunk_delay_s = chunk_delay_s
        self._on_chunk = on_chunk
        self._closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            for chunk in self._chunks:
                if self._closed:
                    return
                if self._chunk_delay_s > 0:
                    await asyncio.sleep(self._chunk_delay_s)
                if self._on_chunk is not None:
                    self._on_chunk()
                yield chunk
            idx = 0
            while self._infinite_after and not self._closed:
                await asyncio.sleep(0.05)
                payload = {
                    "id": "chatcmpl-slow",
                    "object": "chat.completion.chunk",
                    "created": 1733140000,
                    "model": "mock-small",
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"content": f" parça-{idx}"},
                            "finish_reason": None,
                        }
                    ],
                }
                idx += 1
                yield f"data: {json.dumps(payload)}\n\n".encode()
        except asyncio.CancelledError:
            self._state.stream_cancelled.set()
            raise

    async def aclose(self) -> None:
        self._closed = True
        self._state.stream_cancelled.set()


def _sse_event(payload: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode()


def build_mock_transport(state: MockProviderState) -> httpx.MockTransport:
    """Build an httpx.MockTransport emulating an OpenAI-compatible upstream."""

    async def handler(request: httpx.Request) -> httpx.Response:
        if state.mode == "timeout":
            raise httpx.ReadTimeout("Simulated upstream timeout", request=request)
        if state.mode == "error_500":
            return httpx.Response(
                500,
                json={"error": {"message": "Upstream crash", "type": "server_error"}},
            )
        if state.mode == "malformed_json":
            return httpx.Response(
                200,
                content=b"{not-valid-json",
                headers={"content-type": "application/json"},
            )

        body = json.loads(request.content.decode("utf-8"))
        state.requests.append(body)
        model = str(body.get("model", "mock-small"))

        if state.mode == "agent_loop":
            messages = body.get("messages", [])
            last_msg = messages[-1] if messages and isinstance(messages[-1], dict) else {}
            last_role = str(last_msg.get("role", ""))
            if last_role == "tool":
                return httpx.Response(
                    200,
                    json={
                        "id": "chatcmpl-agent-final",
                        "object": "chat.completion",
                        "created": 1733140000,
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "message": {
                                    "role": "assistant",
                                    "content": "Ankara'da hava 14°C ve parçalı bulutludur.",
                                },
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 32, "completion_tokens": 11, "total_tokens": 43},
                    },
                )
            if body.get("tools"):
                return httpx.Response(
                    200,
                    json={
                        "id": "chatcmpl-agent-tool",
                        "object": "chat.completion",
                        "created": 1733140000,
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "message": {
                                    "role": "assistant",
                                    "content": None,
                                    "tool_calls": [
                                        {
                                            "id": "call_tr_agent_1",
                                            "type": "function",
                                            "function": {
                                                "name": "get_weather",
                                                "arguments": '{"city": "Ankara"}',
                                            },
                                        }
                                    ],
                                },
                                "finish_reason": "tool_calls",
                            }
                        ],
                        "usage": {"prompt_tokens": 24, "completion_tokens": 9, "total_tokens": 33},
                    },
                )
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-agent-plan",
                    "object": "chat.completion",
                    "created": 1733140000,
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": (
                                    "Adım 1: Ankara hava durumunu get_weather aracıyla sorgula."
                                ),
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 18, "completion_tokens": 10, "total_tokens": 28},
                },
            )

        if state.mode == "tool_stream" or (body.get("stream") and body.get("tools")):
            chunks = [
                _sse_event(
                    {
                        "id": "chatcmpl-tool-1",
                        "object": "chat.completion.chunk",
                        "created": 1733140000,
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {
                                    "role": "assistant",
                                    "tool_calls": [
                                        {
                                            "index": 0,
                                            "id": "call_tr_01",
                                            "type": "function",
                                            "function": {"name": "get_weather", "arguments": ""},
                                        }
                                    ],
                                },
                                "finish_reason": None,
                            }
                        ],
                    }
                ),
                _sse_event(
                    {
                        "id": "chatcmpl-tool-1",
                        "object": "chat.completion.chunk",
                        "created": 1733140000,
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": 0,
                                            "function": {"arguments": '{"city": "Ank'},
                                        }
                                    ]
                                },
                                "finish_reason": None,
                            }
                        ],
                    }
                ),
                _sse_event(
                    {
                        "id": "chatcmpl-tool-1",
                        "object": "chat.completion.chunk",
                        "created": 1733140000,
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": 0,
                                            "function": {"arguments": 'ara"}'},
                                        }
                                    ]
                                },
                                "finish_reason": "tool_calls",
                            }
                        ],
                    }
                ),
                b"data: [DONE]\n\n",
            ]
            return httpx.Response(
                200,
                stream=_SseStream(chunks, state),
                headers={"content-type": "text/event-stream"},
            )

        if state.mode == "slow_stream":
            first_chunk = _sse_event(
                {
                    "id": "chatcmpl-slow",
                    "object": "chat.completion.chunk",
                    "created": 1733140000,
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "content": "Başlangıç"},
                            "finish_reason": None,
                        }
                    ],
                }
            )
            return httpx.Response(
                200,
                stream=_SseStream([first_chunk], state, infinite_after=True),
                headers={"content-type": "text/event-stream"},
            )

        if body.get("stream"):
            role_only = _sse_event(
                {
                    "id": "chatcmpl-stream-1",
                    "object": "chat.completion.chunk",
                    "created": 1733140000,
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "content": ""},
                            "finish_reason": None,
                        }
                    ],
                }
            )
            chunks = [role_only] if state.mode == "role_first_stream" else []
            chunks += [
                _sse_event(
                    {
                        "id": "chatcmpl-stream-1",
                        "object": "chat.completion.chunk",
                        "created": 1733140000,
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"role": "assistant", "content": "Merhaba "},
                                "finish_reason": None,
                            }
                        ],
                    }
                ),
                _sse_event(
                    {
                        "id": "chatcmpl-stream-1",
                        "object": "chat.completion.chunk",
                        "created": 1733140000,
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": "dünya!"},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16},
                    }
                ),
                b"data: [DONE]\n\n",
            ]
            return httpx.Response(
                200,
                stream=_SseStream(
                    chunks,
                    state,
                    chunk_delay_s=state.stream_chunk_delay_s,
                    on_chunk=state.on_stream_chunk,
                ),
                headers={"content-type": "text/event-stream"},
            )

        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-ok-1",
                "object": "chat.completion",
                "created": 1733140000,
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "Ankara Türkiye'nin başkentidir.",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23},
            },
        )

    return httpx.MockTransport(handler)
