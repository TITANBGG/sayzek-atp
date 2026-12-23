"""Independent judge HTTP adapters. Provider bodies and credentials stay out of errors."""

import asyncio
import math
import os
import time
from abc import ABC, abstractmethod
from email.utils import parsedate_to_datetime
from types import TracebackType
from typing import Any, Self

import httpx
from pydantic import SecretStr

from sayzek.scoring.judge import JudgeRawResponse


class JudgeHTTPError(RuntimeError):
    """Provider refusal, exhausted retries or unusable response envelope."""


class ModelRevisionDriftError(RuntimeError):
    """Stop the entire run on missing or changed model identity."""

    def __init__(self, message: str, *, usage: JudgeRawResponse | None = None) -> None:
        super().__init__(message)
        self.usage = usage


def _delay(header: str | None, attempt: int) -> float:
    seconds = float(2**attempt)
    if not header:
        return seconds
    try:
        delay = float(header)
    except ValueError:
        try:
            delay = parsedate_to_datetime(header).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError, OSError):
            return seconds
    return max(seconds, delay) if math.isfinite(delay) else seconds


class _HTTPJudge(ABC):
    def __init__(
        self,
        *,
        base_url: str,
        pinned_model_revision: str,
        max_tokens: int,
        seed: int | None = None,
        json_mode: bool = False,
        reasoning_effort: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        secret = os.environ.get("SAYZEK_JUDGE_API_KEY", "").strip()
        if not secret or not secret.isascii() or not secret.isprintable():
            raise ValueError("Missing or invalid SAYZEK_JUDGE_API_KEY")
        self._secret = SecretStr(secret)
        self.revision = pinned_model_revision
        self.max_tokens = max_tokens
        self.seed = seed
        self.json_mode = json_mode
        self.reasoning_effort = reasoning_effort
        self.client = httpx.AsyncClient(
            base_url=base_url,
            transport=transport,
            timeout=60,
            trust_env=False,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, typ: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        await self.client.aclose()

    @abstractmethod
    async def _post(self, system: str, body: dict[str, Any]) -> httpx.Response: ...

    @abstractmethod
    def _extract(self, data: dict[str, Any]) -> tuple[str, int, int]: ...

    async def complete(
        self, system_prompt: str, user_prompt: str, *, model_id: str
    ) -> JudgeRawResponse:
        for attempt in range(3):
            body = {
                "model": model_id,
                "temperature": 0,
                "max_tokens": self.max_tokens,
                "messages": [{"role": "user", "content": user_prompt}],
            }
            retry_after = None
            try:
                response = await self._post(system_prompt, body)
            except httpx.TransportError:
                error = "Judge transport failure"
            else:
                status = response.status_code
                if response.is_success:
                    return self._decode(response)
                error = f"Judge HTTP {status}"
                if status != 429 and not 500 <= status < 600:
                    raise JudgeHTTPError(error)
                retry_after = response.headers.get("Retry-After")
            if attempt < 2:
                await asyncio.sleep(_delay(retry_after, attempt))
        raise JudgeHTTPError(error)

    def _drift_usage(self, data: object) -> JudgeRawResponse:
        # Preserve reported billing without retaining content from a different model.
        envelope = data if isinstance(data, dict) else {}
        model = envelope.get("model")
        if not isinstance(model, str) or self._secret.get_secret_value() in model:
            model = None
        usage = envelope.get("usage")
        if not isinstance(usage, dict):
            usage = {}
        incoming = usage.get("prompt_tokens", usage.get("input_tokens"))
        outgoing = usage.get("completion_tokens", usage.get("output_tokens"))
        return JudgeRawResponse(
            text="",
            returned_model=model,
            tokens_in=incoming if type(incoming) is int and incoming >= 0 else 0,
            tokens_out=outgoing if type(outgoing) is int and outgoing >= 0 else 0,
        )

    def _decode(self, response: httpx.Response) -> JudgeRawResponse:
        try:
            data = response.json()
            if not isinstance(data, dict) or data.get("model") != self.revision:
                raise ModelRevisionDriftError(
                    "Judge model revision missing or changed", usage=self._drift_usage(data)
                )
            text, incoming, outgoing = self._extract(data)
            if (
                not isinstance(text, str)
                or self._secret.get_secret_value() in text
                or any(type(n) is not int or n < 0 for n in (incoming, outgoing))
            ):
                raise JudgeHTTPError("Invalid judge response or usage")
            return JudgeRawResponse(
                text=text, tokens_in=incoming, tokens_out=outgoing, returned_model=self.revision
            )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise JudgeHTTPError("Malformed judge response envelope") from None


class OpenAICompatibleJudgeBackend(_HTTPJudge):
    """Chat Completions with optional seed, JSON response mode and reasoning effort."""

    async def _post(self, system: str, body: dict[str, Any]) -> httpx.Response:
        body["messages"].insert(0, {"role": "system", "content": system})
        if self.seed is not None:
            body["seed"] = self.seed
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}
        if self.reasoning_effort is not None:
            body["reasoning_effort"] = self.reasoning_effort
        return await self.client.post(
            "chat/completions",
            json=body,
            headers={"Authorization": f"Bearer {self._secret.get_secret_value()}"},
        )

    def _extract(self, data: dict[str, Any]) -> tuple[str, int, int]:
        usage = data["usage"]
        return (
            data["choices"][0]["message"]["content"],
            usage["prompt_tokens"],
            usage["completion_tokens"],
        )


class AnthropicMessagesJudgeBackend(_HTTPJudge):
    """Messages API with a top-level system prompt."""

    async def _post(self, system: str, body: dict[str, Any]) -> httpx.Response:
        body["system"] = system
        return await self.client.post(
            self.client.base_url.copy_with(path="/v1/messages"),
            headers={
                "x-api-key": self._secret.get_secret_value(),
                "anthropic-version": "2023-06-01",
            },
            json=body,
        )

    def _extract(self, data: dict[str, Any]) -> tuple[str, int, int]:
        usage = data["usage"]
        text = "".join(block["text"] for block in data["content"] if block["type"] == "text")
        return text, usage["input_tokens"], usage["output_tokens"]
