"""Cache embedding client (ADR-003: EVREN `qwen3-embedding-8b` over the upstream connection)."""

import math
from dataclasses import dataclass
from typing import Any, Protocol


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


def _routed_model(response: dict[str, Any]) -> str:
    usage = response.get("usage")
    if isinstance(usage, dict) and isinstance(usage.get("evren"), dict):
        routed = usage["evren"].get("routed_model")
        if routed:
            return str(routed)
    return str(response.get("model", "unknown"))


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
        return Embedding(vector=vector, revision=f"{self._model}@{_routed_model(response)}")
