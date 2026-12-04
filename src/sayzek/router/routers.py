"""Rule, embedding logistic regression, and kNN-embedding routers (Faz 1.4)."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from sayzek.normalize.turkish import normalize_turkish
from sayzek.router.types import (
    DEFAULT_TIER_ORDER,
    BaseRouter,
    CapabilityFilter,
    RoutingContext,
    TierCapabilities,
    estimate_tokens,
)

EmbedFn = Callable[[str], Sequence[float]]

# Cue patterns run on an ASCII-folded copy of the normalized query (AUD-ENG-01):
# `normalize_turkish` keeps Turkish letters and the casing of protected currency spans.
_ASCII_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiuCGIOSUAIU")
_SOURCE_MARKER_RE = re.compile(r"\[?\bkaynak\s+\d+\b")
_NUMERIC_TOKEN_RE = re.compile(r"\b\d+(?:[.,]\d+)?\b")
_PERCENT_CURRENCY_RE = re.compile(
    r"%|\b(?:yuzde|tl|usd|eur|cr|kar|fire)\b|\b(?:kdv|faiz|indirim|maliyet|fatura|zarar)\w*",
    re.IGNORECASE,
)
_REASONING_CUE_RE = re.compile(
    r"\b(?:karsilastir|kiyasla|celiski|gerekce|neden|adim|varsayim|analiz|farklilik|ozetle|"
    r"hangi|nasil|acikla|degerlendir)\w*"
)
_NEGATION_CONTRAST_RE = re.compile(
    r"\b(?:degil|ancak|fakat|ragmen|karsin|haric|aksine|oysa|yalnizca|sadece|ama)\b"
)
_SENTENCE_SPLIT_RE = re.compile(r"[.!?]+")


def _softmax(logits: Sequence[float]) -> list[float]:
    if not logits:
        return []
    peak = max(logits)
    exps = [math.exp(val - peak) for val in logits]
    denom = sum(exps)
    if denom <= 0.0:
        return [1.0 / len(logits)] * len(logits)
    return [val / denom for val in exps]


def _l2_normalize(vec: Sequence[float]) -> list[float]:
    sq = sum(float(v) * float(v) for v in vec)
    norm = math.sqrt(sq)
    if norm <= 0.0:
        msg = "Cannot normalize zero-norm embedding vector"
        raise ValueError(msg)
    return [float(v) / norm for v in vec]


def _ascii_fold(text: str) -> str:
    """Map Turkish letters to ASCII (`ç→c`, `ı→i`, `â→a`, ...) and lowercase the result."""
    return text.translate(_ASCII_FOLD).lower()


def extract_rule_features(query: str, context: RoutingContext) -> dict[str, float]:
    """Extract deterministic Turkish linguistic and constraint cues for rule-based routing."""
    norm = _ascii_fold(normalize_turkish(query))
    words = norm.split()
    tokens = float(context.estimated_input_tokens or estimate_tokens(query))
    sentences = [s for s in _SENTENCE_SPLIT_RE.split(query) if s.strip()]
    step_norm = _ascii_fold(normalize_turkish(context.agent_step or ""))
    step_code = 0.0
    if "plan" in step_norm:
        step_code = 1.0
    elif "tool" in step_norm or "arac" in step_norm:
        step_code = 0.5
    elif "summar" in step_norm or "ozet" in step_norm:
        step_code = 0.1

    return {
        "word_count": float(len(words)),
        "char_count": float(len(query)),
        "estimated_tokens": tokens,
        "sentence_count": float(len(sentences)),
        "source_marker_count": float(len(_SOURCE_MARKER_RE.findall(norm))),
        "numeric_token_count": float(len(_NUMERIC_TOKEN_RE.findall(norm))),
        "percent_currency_hits": float(len(_PERCENT_CURRENCY_RE.findall(norm))),
        "reasoning_cue_count": float(len(_REASONING_CUE_RE.findall(norm))),
        "negation_contrast_count": float(len(_NEGATION_CONTRAST_RE.findall(norm))),
        "requires_tools": 1.0 if context.requires_tools else 0.0,
        "agent_step_code": step_code,
    }


class RuleRouter(BaseRouter):
    """Heuristic Turkish difficulty router respecting capabilities and `X-Agent-Step` hints."""

    def __init__(
        self,
        tiers: Mapping[str, TierCapabilities],
        *,
        small_threshold: float = 0.35,
        medium_threshold: float = 0.68,
        temperature: float = 0.15,
        tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
        capability_filter: CapabilityFilter | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(
            tiers,
            tier_order=tier_order,
            capability_filter=capability_filter,
            name=name or "rule",
        )
        if not (0.0 < small_threshold < medium_threshold < 1.0):
            msg = (
                "Expected 0 < small_threshold < medium_threshold < 1, "
                f"got ({small_threshold}, {medium_threshold})"
            )
            raise ValueError(msg)
        if temperature <= 0.0:
            msg = f"temperature must be > 0, got {temperature}"
            raise ValueError(msg)
        self.small_threshold = small_threshold
        self.medium_threshold = medium_threshold
        self.temperature = temperature

    def _difficulty_score(self, features: Mapping[str, float]) -> float:
        tok_term = min(1.0, features["estimated_tokens"] / 280.0) * 0.25
        source_term = min(1.0, features["source_marker_count"] / 2.0) * 0.20
        num_term = (
            min(
                1.0,
                (features["numeric_token_count"] + features["percent_currency_hits"]) / 6.0,
            )
            * 0.20
        )
        reason_term = min(1.0, features["reasoning_cue_count"] / 3.0) * 0.18
        contrast_term = min(1.0, features["negation_contrast_count"] / 2.0) * 0.12
        tool_term = features["requires_tools"] * 0.25
        raw = tok_term + source_term + num_term + reason_term + contrast_term + tool_term

        # Step hints clamp difficulty into the hinted tier's interval for any threshold pair
        # (AUD-ENG-06); with the default thresholds the clamps equal the previous constants.
        s_t, m_t = self.small_threshold, self.medium_threshold
        step_code = features["agent_step_code"]
        if step_code >= 0.9:
            plan_floor = 0.82 if m_t < 0.82 else 0.5 * (m_t + 1.0)
            raw = max(raw, plan_floor)
        elif step_code >= 0.4:
            lo, hi = s_t + 0.08, m_t - 0.05
            if lo > hi:
                lo = hi = 0.5 * (s_t + m_t)
            raw = max(min(raw, hi), lo)
        elif step_code > 0.0:
            raw = min(raw, s_t, max(0.05, s_t * 0.6))
        return max(0.0, min(1.0, raw))

    def _raw_scores(
        self, query: str, context: RoutingContext
    ) -> tuple[dict[str, float], float, dict[str, float]]:
        features = extract_rule_features(query, context)
        difficulty = self._difficulty_score(features)
        features["difficulty"] = difficulty

        # Each tier owns a difficulty interval bounded by the configured thresholds and is scored
        # by its distance to that interval, so the argmax switches exactly at the thresholds
        # (AUD-ENG-06). A difficulty equal to a threshold ties and resolves to the lower tier.
        intervals = {
            "small": (0.0, self.small_threshold),
            "medium": (self.small_threshold, self.medium_threshold),
            "large": (self.medium_threshold, 1.0),
        }
        logits: list[float] = []
        for idx, tier_name in enumerate(self.tier_order):
            default_center = idx / max(1, len(self.tier_order) - 1)
            lo, hi = intervals.get(tier_name, (default_center, default_center))
            distance = max(0.0, lo - difficulty, difficulty - hi)
            logits.append(-distance / self.temperature)

        probs = _softmax(logits)
        raw_scores = dict(zip(self.tier_order, probs, strict=True))
        small_sufficiency = max(0.0, min(1.0, 1.0 - difficulty))
        return raw_scores, small_sufficiency, features


class EmbeddingLogisticRouter(BaseRouter):
    """L2-regularized multinomial softmax logistic regression over query embeddings."""

    def __init__(
        self,
        tiers: Mapping[str, TierCapabilities],
        *,
        embed_fn: EmbedFn | None = None,
        tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
        capability_filter: CapabilityFilter | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(
            tiers,
            tier_order=tier_order,
            capability_filter=capability_filter,
            name=name or "embedding_lr",
        )
        self.embed_fn = embed_fn
        self._dim: int | None = None
        self._weights: list[list[float]] = []
        self._bias: list[float] = []

    @property
    def is_fitted(self) -> bool:
        """Return True once model weights have been trained or loaded."""
        return self._dim is not None and len(self._weights) == len(self.tier_order)

    def fit(
        self,
        embeddings: Sequence[Sequence[float]],
        labels: Sequence[str],
        *,
        l2: float = 1.0,
        lr: float = 0.2,
        epochs: int = 250,
    ) -> EmbeddingLogisticRouter:
        """Train multinomial logistic regression via deterministic batch gradient descent."""
        if not embeddings or len(embeddings) != len(labels):
            msg = (
                "Expected non-empty aligned embeddings and labels "
                f"({len(embeddings)} != {len(labels)})"
            )
            raise ValueError(msg)
        if l2 < 0.0 or lr <= 0.0 or epochs <= 0:
            msg = f"Invalid training hyperparameters: l2={l2}, lr={lr}, epochs={epochs}"
            raise ValueError(msg)

        dim = len(embeddings[0])
        if dim == 0:
            msg = "Embedding vectors must be non-empty"
            raise ValueError(msg)
        vectors: list[list[float]] = []
        for idx, vec in enumerate(embeddings):
            if len(vec) != dim:
                msg = f"Embedding dimension mismatch at index {idx}: {len(vec)} != {dim}"
                raise ValueError(msg)
            vectors.append([float(x) for x in vec])

        tier_to_idx = {t: i for i, t in enumerate(self.tier_order)}
        targets: list[int] = []
        for lbl in labels:
            if lbl not in tier_to_idx:
                msg = f"Label {lbl!r} not in router tier_order {self.tier_order}"
                raise ValueError(msg)
            targets.append(tier_to_idx[lbl])

        n_classes = len(self.tier_order)
        n_samples = len(vectors)
        weights = [[0.0] * dim for _ in range(n_classes)]
        bias = [0.0] * n_classes

        for _ in range(epochs):
            grad_w = [[0.0] * dim for _ in range(n_classes)]
            grad_b = [0.0] * n_classes
            for vec, y_idx in zip(vectors, targets, strict=True):
                logits = [bias[c] + float(math.sumprod(weights[c], vec)) for c in range(n_classes)]
                probs = _softmax(logits)
                for c in range(n_classes):
                    err = probs[c] - (1.0 if c == y_idx else 0.0)
                    grad_b[c] += err
                    for j in range(dim):
                        grad_w[c][j] += err * vec[j]

            inv_n = 1.0 / n_samples
            for c in range(n_classes):
                bias[c] -= lr * (grad_b[c] * inv_n)
                for j in range(dim):
                    reg = l2 * weights[c][j] * inv_n
                    weights[c][j] -= lr * (grad_w[c][j] * inv_n + reg)

        self._dim = dim
        self._weights = weights
        self._bias = bias
        return self

    def _resolve_embedding(self, query: str, context: RoutingContext) -> list[float]:
        raw = (
            context.embedding
            if context.embedding is not None
            else (self.embed_fn(query) if self.embed_fn is not None else None)
        )
        if raw is None:
            msg = "EmbeddingLogisticRouter requires `context.embedding` or `embed_fn`"
            raise ValueError(msg)
        vec = [float(x) for x in raw]
        if self._dim is not None and len(vec) != self._dim:
            msg = f"Embedding dimension mismatch: expected {self._dim}, got {len(vec)}"
            raise ValueError(msg)
        return vec

    def _raw_scores(
        self, query: str, context: RoutingContext
    ) -> tuple[dict[str, float], float, dict[str, float]]:
        if not self.is_fitted:
            msg = "EmbeddingLogisticRouter must be fitted before calling score()"
            raise RuntimeError(msg)
        vec = self._resolve_embedding(query, context)
        logits = [
            self._bias[c] + float(math.sumprod(self._weights[c], vec))
            for c in range(len(self.tier_order))
        ]
        probs = _softmax(logits)
        raw_scores = dict(zip(self.tier_order, probs, strict=True))
        small_key = self.tier_order[0]
        return raw_scores, raw_scores[small_key], {"embedding_dim": float(len(vec))}

    def to_dict(self) -> dict[str, Any]:
        """Serialize fitted weights and metadata to a JSON-compatible dict."""
        if not self.is_fitted or self._dim is None:
            msg = "Cannot serialize unfitted EmbeddingLogisticRouter"
            raise RuntimeError(msg)
        return {
            "name": self.name,
            "tier_order": list(self.tier_order),
            "dim": self._dim,
            "weights": [list(row) for row in self._weights],
            "bias": list(self._bias),
        }

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        tiers: Mapping[str, TierCapabilities],
        *,
        embed_fn: EmbedFn | None = None,
        capability_filter: CapabilityFilter | None = None,
    ) -> EmbeddingLogisticRouter:
        """Restore a serialized `EmbeddingLogisticRouter`."""
        tier_order = tuple(str(t) for t in data["tier_order"])
        router = cls(
            tiers,
            embed_fn=embed_fn,
            tier_order=tier_order,
            capability_filter=capability_filter,
            name=str(data.get("name", "embedding_lr")),
        )
        dim = int(data["dim"])
        weights = [[float(x) for x in row] for row in data["weights"]]
        bias = [float(x) for x in data["bias"]]
        if (
            dim <= 0
            or len(weights) != len(router.tier_order)
            or len(bias) != len(router.tier_order)
        ):
            msg = "Invalid serialized weights shape for EmbeddingLogisticRouter"
            raise ValueError(msg)
        if any(len(row) != dim for row in weights):
            msg = "Serialized weight row dimension mismatch"
            raise ValueError(msg)
        router._dim = dim
        router._weights = weights
        router._bias = bias
        return router


class KnnEmbeddingRouter(BaseRouter):
    """Cosine similarity top-k weighted neighbor voting over labeled embeddings (B3b)."""

    def __init__(
        self,
        tiers: Mapping[str, TierCapabilities],
        *,
        embed_fn: EmbedFn | None = None,
        k: int = 7,
        temperature: float = 0.15,
        tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
        capability_filter: CapabilityFilter | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(
            tiers,
            tier_order=tier_order,
            capability_filter=capability_filter,
            name=name or "knn_embedding",
        )
        if k <= 0 or temperature <= 0.0:
            msg = f"k must be > 0 and temperature > 0, got k={k}, temperature={temperature}"
            raise ValueError(msg)
        self.embed_fn = embed_fn
        self.k = k
        self.temperature = temperature
        self._dim: int | None = None
        self._refs: list[list[float]] = []
        self._labels: list[str] = []

    @property
    def is_fitted(self) -> bool:
        """Return True once reference embeddings and labels are loaded."""
        return self._dim is not None and bool(self._refs)

    def fit(
        self,
        embeddings: Sequence[Sequence[float]],
        labels: Sequence[str],
        *,
        k: int | None = None,
        temperature: float | None = None,
    ) -> KnnEmbeddingRouter:
        """Store L2-normalized reference embeddings and validate tier labels."""
        if not embeddings or len(embeddings) != len(labels):
            msg = (
                "Expected non-empty aligned embeddings and labels "
                f"({len(embeddings)} != {len(labels)})"
            )
            raise ValueError(msg)
        if k is not None:
            if k <= 0:
                msg = f"k must be > 0, got {k}"
                raise ValueError(msg)
            self.k = k
        if temperature is not None:
            if temperature <= 0.0:
                msg = f"temperature must be > 0, got {temperature}"
                raise ValueError(msg)
            self.temperature = temperature

        dim = len(embeddings[0])
        if dim == 0:
            msg = "Embedding vectors must be non-empty"
            raise ValueError(msg)
        allowed = set(self.tier_order)
        refs: list[list[float]] = []
        clean_labels: list[str] = []
        for idx, (vec, lbl) in enumerate(zip(embeddings, labels, strict=True)):
            if len(vec) != dim:
                msg = f"Embedding dimension mismatch at index {idx}: {len(vec)} != {dim}"
                raise ValueError(msg)
            if lbl not in allowed:
                msg = f"Label {lbl!r} not in router tier_order {self.tier_order}"
                raise ValueError(msg)
            refs.append(_l2_normalize(vec))
            clean_labels.append(lbl)

        self._dim = dim
        self._refs = refs
        self._labels = clean_labels
        return self

    def _raw_scores(
        self, query: str, context: RoutingContext
    ) -> tuple[dict[str, float], float, dict[str, float]]:
        if not self.is_fitted or self._dim is None:
            msg = "KnnEmbeddingRouter must be fitted before calling score()"
            raise RuntimeError(msg)
        raw = (
            context.embedding
            if context.embedding is not None
            else (self.embed_fn(query) if self.embed_fn is not None else None)
        )
        if raw is None:
            msg = "KnnEmbeddingRouter requires `context.embedding` or `embed_fn`"
            raise ValueError(msg)
        if len(raw) != self._dim:
            msg = f"Embedding dimension mismatch: expected {self._dim}, got {len(raw)}"
            raise ValueError(msg)
        q_vec = _l2_normalize(raw)

        scored = [
            (float(math.sumprod(q_vec, ref)), idx, lbl)
            for idx, (ref, lbl) in enumerate(zip(self._refs, self._labels, strict=True))
        ]
        # Deterministic ordering on ties via negative original index.
        top_k = sorted(scored, key=lambda row: (-row[0], row[1]))[: min(self.k, len(scored))]
        max_sim = top_k[0][0]
        votes = {t: 0.0 for t in self.tier_order}
        for sim, _, lbl in top_k:
            votes[lbl] += math.exp((sim - max_sim) / self.temperature)
        total = sum(votes.values())
        probs = {t: (votes[t] / total if total > 0.0 else 0.0) for t in self.tier_order}
        small_key = self.tier_order[0]
        return probs, probs[small_key], {"top_similarity": max_sim, "k_used": float(len(top_k))}

    def to_dict(self) -> dict[str, Any]:
        """Serialize normalized kNN reference index and hyperparameters."""
        if not self.is_fitted or self._dim is None:
            msg = "Cannot serialize unfitted KnnEmbeddingRouter"
            raise RuntimeError(msg)
        return {
            "name": self.name,
            "tier_order": list(self.tier_order),
            "k": self.k,
            "temperature": self.temperature,
            "dim": self._dim,
            "refs": [list(row) for row in self._refs],
            "labels": list(self._labels),
        }

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        tiers: Mapping[str, TierCapabilities],
        *,
        embed_fn: EmbedFn | None = None,
        capability_filter: CapabilityFilter | None = None,
    ) -> KnnEmbeddingRouter:
        """Restore a serialized `KnnEmbeddingRouter`."""
        tier_order = tuple(str(t) for t in data["tier_order"])
        router = cls(
            tiers,
            embed_fn=embed_fn,
            k=int(data["k"]),
            temperature=float(data["temperature"]),
            tier_order=tier_order,
            capability_filter=capability_filter,
            name=str(data.get("name", "knn_embedding")),
        )
        return router.fit(data["refs"], [str(lbl) for lbl in data["labels"]])
