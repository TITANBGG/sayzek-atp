"""Cache embedding client (ADR-003: EVREN `qwen3-embedding-8b` over the upstream connection)."""

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Embedding:
    """An embedding vector and the provider revision that produced it (Hard Gate 8)."""

    vector: list[float]
    revision: str


class Embedder(Protocol):
    """Anything that can embed one question text."""

    async def embed(self, text: str) -> Embedding:
        """Return the embedding of `text`."""
        ...


class EmbeddingsBackend(Protocol):
    """The part of `UpstreamClient` the embedder needs (kept abstract to avoid an import cycle)."""

    async def embeddings(self, payload: dict[str, Any]) -> dict[str, Any]:
        """POST an OpenAI `/embeddings` request and return the JSON object."""
        ...


def _routed_model(response: Mapping[str, Any]) -> str:
    usage = response.get("usage")
    if isinstance(usage, Mapping) and isinstance(usage.get("evren"), Mapping):
        routed = usage["evren"].get("routed_model")
        if routed:
            return str(routed)
    return str(response.get("model", "unknown"))


def extract_embedding_usage(response: Mapping[str, Any]) -> tuple[int, int, float]:
    """Return `(prompt_tokens, total_tokens, credits_cr)` safely from an `/embeddings` JSON body."""
    usage = response.get("usage")
    if not isinstance(usage, Mapping):
        return 0, 0, 0.0
    raw_prompt = usage.get("prompt_tokens")
    prompt_tokens = (
        int(raw_prompt)
        if isinstance(raw_prompt, int | float) and not isinstance(raw_prompt, bool)
        else 0
    )
    raw_total = usage.get("total_tokens")
    total_tokens = (
        int(raw_total)
        if isinstance(raw_total, int | float) and not isinstance(raw_total, bool)
        else prompt_tokens
    )
    evren = usage.get("evren")
    raw_credits = evren.get("credits_charged_cr") if isinstance(evren, Mapping) else None
    credits_cr = 0.0
    if isinstance(raw_credits, int | float | str) and not isinstance(raw_credits, bool):
        try:
            credits_cr = float(raw_credits)  # EVREN sends the charge as text
        except ValueError:
            credits_cr = 0.0
    if not math.isfinite(credits_cr):
        credits_cr = 0.0
    return max(0, prompt_tokens), max(0, total_tokens), max(0.0, credits_cr)


class UpstreamEmbedder:
    """Embed through the gateway's persistent upstream client (`/embeddings`)."""

    def __init__(self, upstream: EmbeddingsBackend, *, model: str) -> None:
        """Bind the embedder to an upstream client and an embedding model id."""
        self._upstream = upstream
        self._model = model

    async def embed(self, text: str) -> Embedding:
        """Return the first embedding; malformed payloads raise ValueError (fail-open upstream)."""
        response = await self._upstream.embeddings({"model": self._model, "input": text})
        data = response.get("data")
        if not isinstance(data, list) or not data or not isinstance(data[0], dict):
            msg = "Upstream embedding response has no data"
            raise ValueError(msg)
        raw = data[0].get("embedding")
        if not isinstance(raw, list) or not all(
            isinstance(x, int | float) and not isinstance(x, bool) for x in raw
        ):
            msg = "Upstream embedding is not a list of numbers"
            raise ValueError(msg)
        vector = [float(x) for x in raw]
        if not all(math.isfinite(x) for x in vector):
            msg = "Upstream embedding contains non-finite values"
            raise ValueError(msg)
        revision = f"{self._model}@{_routed_model(response)}"
        prompt_tokens, total_tokens, credits_cr = extract_embedding_usage(response)
        logger.info(
            "embedding_usage model=%s revision=%s prompt_tokens=%d total_tokens=%d credits_cr=%.6f",
            self._model,
            revision,
            prompt_tokens,
            total_tokens,
            credits_cr,
        )
        return Embedding(vector=vector, revision=revision)
