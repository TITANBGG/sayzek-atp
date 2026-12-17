"""Rule, embedding logistic regression, and kNN-embedding routers (Faz 1.4)."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal

import numpy as np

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
# `normalize_turkish` keeps Turkish letters and currency structure; synthetic `[Kaynak N]`
# tags are intentionally NOT matched to prevent format leakage (AUD-RES-09b).
_ASCII_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiuCGIOSUAIU")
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
        raw = tok_term + num_term + reason_term + contrast_term + tool_term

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


class TwoStageEmbeddingRouter(BaseRouter):
    """Class-balanced small-sufficiency router with a conditional medium/large model."""

    def __init__(
        self,
        tiers: Mapping[str, TierCapabilities],
        *,
        feature_mode: Literal["embedding", "embedding_rules", "rules"] = "embedding_rules",
        small_threshold: float = 0.5,
        small_l2: float = 0.1,
        tier_l2: float = 0.1,
        class_weight: Literal["balanced", "none"] = "balanced",
        preprocessing: Literal["l2", "standard", "pca"] = "l2",
        pca_dim: int = 0,
        neighbors: int = 0,
        neighbor_temperature: float = 0.03,
        epochs: int = 200,
        learning_rate: float = 0.5,
        embed_fn: EmbedFn | None = None,
        tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
        capability_filter: CapabilityFilter | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(
            tiers,
            tier_order=tier_order,
            capability_filter=capability_filter,
            name=name or "two_stage_embedding",
        )
        if "small" not in self.tier_order or not {"medium", "large"}.issubset(self.tier_order):
            msg = "TwoStageEmbeddingRouter requires small, medium, and large tiers"
            raise ValueError(msg)
        if feature_mode not in ("embedding", "embedding_rules", "rules"):
            msg = f"Unsupported feature_mode: {feature_mode!r}"
            raise ValueError(msg)
        if not 0.0 < small_threshold < 1.0:
            msg = "small_threshold must be between 0 and 1"
            raise ValueError(msg)
        if small_l2 < 0.0 or tier_l2 < 0.0 or epochs <= 0 or learning_rate <= 0.0:
            msg = "L2 penalties must be non-negative and epochs/learning_rate must be positive"
            raise ValueError(msg)
        if class_weight not in ("balanced", "none"):
            msg = f"Unsupported class_weight: {class_weight!r}"
            raise ValueError(msg)
        if preprocessing not in ("l2", "standard", "pca"):
            raise ValueError("Unsupported embedding preprocessing")
        if (preprocessing == "pca") != (pca_dim > 0) or pca_dim < 0:
            raise ValueError("Provide a positive pca_dim only for PCA")
        if preprocessing != "l2" and feature_mode == "rules":
            raise ValueError("Embedding preprocessing requires embeddings")
        if neighbors < 0 or not math.isfinite(neighbor_temperature) or neighbor_temperature <= 0:
            raise ValueError("Invalid neighbor parameters")
        if neighbors and (feature_mode != "embedding" or preprocessing != "l2"):
            raise ValueError("Neighbor blending requires L2 embeddings alone")

        self.preprocessing = preprocessing
        self.pca_dim = pca_dim
        self.neighbors = neighbors
        self.neighbor_temperature = neighbor_temperature
        self._center = np.empty(0)
        self._transform = np.empty(0)
        self._neighbor_vectors = np.empty((0, 0))
        self._neighbor_targets = np.empty(0)
        self._soft = False
        self.feature_mode = feature_mode
        self.small_threshold = small_threshold
        self.small_l2 = small_l2
        self.tier_l2 = tier_l2
        self.class_weight = class_weight
        self.epochs = epochs
        self.learning_rate = learning_rate
        self.embed_fn = embed_fn
        self._embedding_dim: int | None = None
        self._rule_names: tuple[str, ...] = ()
        self._rule_mean: list[float] = []
        self._rule_scale: list[float] = []
        self._small_weights: list[float] = []
        self._small_bias = 0.0
        self._small_constant: float | None = None
        self._tier_weights: list[float] = []
        self._tier_bias = 0.0
        self._large_constant: float | None = None
        self._fitted = False

    @property
    def is_fitted(self) -> bool:
        """Return whether both routing stages have fitted or constant parameters."""
        return self._fitted

    def fit(
        self,
        queries: Sequence[str],
        labels: Sequence[str],
        *,
        contexts: Sequence[RoutingContext],
        small_rates: Sequence[float] | None = None,
        loss_trace: dict[int, float] | None = None,
    ) -> TwoStageEmbeddingRouter:
        """Fit balanced binary small-sufficiency and conditional medium/large models."""
        if not queries or len(queries) != len(labels) or len(queries) != len(contexts):
            msg = "Expected non-empty aligned queries, labels, and contexts"
            raise ValueError(msg)
        allowed = set(self.tier_order)
        if any(label not in allowed for label in labels):
            msg = f"Labels must be in router tier_order {self.tier_order}"
            raise ValueError(msg)
        small_targets = np.asarray([label == "small" for label in labels], dtype=np.float64)
        if small_rates is not None:
            rates = np.asarray(small_rates, dtype=np.float64)
            if (
                rates.shape != small_targets.shape
                or not np.all((rates >= 0) & (rates <= 1))
                or not np.array_equal(rates >= 2 / 3, small_targets)
            ):
                raise ValueError("Small success rates must match the official 2/3 labels")
            small_targets = rates
        self._soft = small_rates is not None

        raw_embedding_rows: list[np.ndarray] = []
        raw_rule_rows: list[np.ndarray] = []
        rule_names: tuple[str, ...] = ()
        for query, context in zip(queries, contexts, strict=True):
            embedding, rules, current_names = self._extract_parts(query, context)
            if embedding is not None:
                raw_embedding_rows.append(embedding)
            if rules is not None:
                if not rule_names:
                    rule_names = current_names
                elif rule_names != current_names:
                    msg = "Rule feature names changed while fitting"
                    raise ValueError(msg)
                raw_rule_rows.append(rules)

        feature_parts: list[np.ndarray] = []
        if self.feature_mode in ("embedding", "embedding_rules"):
            if len(raw_embedding_rows) != len(queries):
                msg = "Embedding features are incomplete"
                raise ValueError(msg)
            embedding_matrix = np.vstack(raw_embedding_rows)
            self._embedding_dim = int(embedding_matrix.shape[1])
            if self.preprocessing != "l2":
                self._center = embedding_matrix.mean(axis=0)
                if self.preprocessing == "standard":
                    scale = embedding_matrix.std(axis=0)
                    scale[scale < 1e-8] = 1.0
                    self._transform = scale * math.sqrt(self._embedding_dim)
                else:
                    if self.pca_dim > min(embedding_matrix.shape):
                        raise ValueError("PCA dimension exceeds the training matrix")
                    _, _, axes = np.linalg.svd(embedding_matrix - self._center, full_matrices=False)
                    self._transform = axes[: self.pca_dim].T.copy()
            if self.neighbors:
                self._neighbor_vectors = embedding_matrix
                self._neighbor_targets = small_targets
            feature_parts.append(self._project(embedding_matrix))
        else:
            self._embedding_dim = 0

        if self.feature_mode in ("rules", "embedding_rules"):
            if len(raw_rule_rows) != len(queries):
                msg = "Rule features are incomplete"
                raise ValueError(msg)
            rule_matrix = np.vstack(raw_rule_rows)
            means = rule_matrix.mean(axis=0)
            scales = rule_matrix.std(axis=0)
            scales[scales < 1e-8] = 1.0
            self._rule_names = rule_names
            self._rule_mean = means.tolist()
            self._rule_scale = scales.tolist()
            standardized_rules = (rule_matrix - means) / scales
            feature_parts.append(standardized_rules / math.sqrt(rule_matrix.shape[1]))
        else:
            self._rule_names = ()
            self._rule_mean = []
            self._rule_scale = []

        features = np.concatenate(feature_parts, axis=1)
        if features.shape[1] == 0:
            msg = "Router features must not be empty"
            raise ValueError(msg)

        small_weights, small_bias, small_constant = self._fit_binary(
            features, small_targets, self.small_l2, loss_trace
        )
        self._small_weights = small_weights.tolist()
        self._small_bias = small_bias
        self._small_constant = small_constant

        non_small_indices = [idx for idx, label in enumerate(labels) if label != "small"]
        if not non_small_indices:
            self._large_constant = 0.5
            self._tier_weights = []
            self._tier_bias = 0.0
            self._fitted = True
            return self
        tier_features = features[non_small_indices]
        large_targets = np.asarray(
            [labels[idx] == "large" for idx in non_small_indices], dtype=np.float64
        )
        tier_weights, tier_bias, large_constant = self._fit_binary(
            tier_features, large_targets, self.tier_l2
        )
        self._tier_weights = tier_weights.tolist()
        self._tier_bias = tier_bias
        self._large_constant = large_constant
        self._fitted = True
        return self

    def _project(self, values: np.ndarray) -> np.ndarray:
        """Apply only the transform learned on this fit's actionable training rows."""
        if self.preprocessing == "standard":
            return np.asarray((values - self._center) / self._transform)
        if self.preprocessing == "pca":
            return np.asarray((values - self._center) @ self._transform)
        return values

    def _balanced_masses(self, targets: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Balance fractional successes and failures independently."""
        positive = float(targets.sum())
        negative = len(targets) - positive
        if self.class_weight == "balanced" and positive and negative:
            return targets * (len(targets) / (2.0 * positive)), (1 - targets) * (
                len(targets) / (2.0 * negative)
            )
        return targets, 1 - targets

    def _fit_binary(
        self,
        features: np.ndarray,
        targets: np.ndarray,
        l2: float,
        loss_trace: dict[int, float] | None = None,
    ) -> tuple[np.ndarray, float, float | None]:
        """Fit deterministic, vectorized weighted logistic regression for one binary task."""
        positive = float(targets.sum())
        negative = len(targets) - positive
        if positive == 0:
            return np.zeros(features.shape[1]), 0.0, 0.0
        if negative == 0:
            return np.zeros(features.shape[1]), 0.0, 1.0

        successes, failures = self._balanced_masses(targets)
        sample_weights = successes + failures
        balanced_targets = successes / sample_weights

        weights = np.zeros(features.shape[1], dtype=np.float64)
        bias = 0.0
        for step in range(self.epochs):
            logits = features @ weights + bias
            if loss_trace is not None and step in (0, self.epochs // 2, self.epochs - 10):
                loss = successes * np.logaddexp(0, -logits) + failures * np.logaddexp(0, logits)
                loss_trace[step] = float(loss.mean() + l2 * (weights @ weights) / 2)
            probabilities = self._sigmoid(logits)
            residual = (probabilities - balanced_targets) * sample_weights
            grad_weights = features.T @ residual / len(targets) + l2 * weights
            grad_bias = float(residual.mean())
            weights -= self.learning_rate * grad_weights
            bias -= self.learning_rate * grad_bias
        if loss_trace is not None:
            logits = features @ weights + bias
            loss = successes * np.logaddexp(0, -logits) + failures * np.logaddexp(0, logits)
            loss_trace[self.epochs] = float(loss.mean() + l2 * (weights @ weights) / 2)
        return weights, bias, None

    @staticmethod
    def _sigmoid(values: np.ndarray) -> np.ndarray:
        """Compute a numerically bounded logistic sigmoid."""
        bounded = np.clip(values, -35.0, 35.0)
        return np.asarray(1.0 / (1.0 + np.exp(-bounded)))

    def _extract_parts(
        self, query: str, context: RoutingContext
    ) -> tuple[np.ndarray | None, np.ndarray | None, tuple[str, ...]]:
        embedding: np.ndarray | None = None
        if self.feature_mode in ("embedding", "embedding_rules"):
            raw: Sequence[float] | None = context.embedding
            if raw is None and self.embed_fn is not None:
                raw = self.embed_fn(query)
            if raw is None:
                msg = "TwoStageEmbeddingRouter requires `context.embedding` or `embed_fn`"
                raise ValueError(msg)
            embedding = np.asarray(raw, dtype=np.float64)
            if embedding.ndim != 1 or embedding.size == 0:
                msg = "Embedding vector must be one-dimensional and non-empty"
                raise ValueError(msg)
            if self._embedding_dim not in (None, 0, int(embedding.size)):
                msg = f"Expected embedding dimension {self._embedding_dim}, got {embedding.size}"
                raise ValueError(msg)
            norm = float(np.linalg.norm(embedding))
            if not math.isfinite(norm) or norm <= 0.0:
                msg = "Embedding norm must be finite and positive"
                raise ValueError(msg)
            embedding = embedding / norm

        rules: np.ndarray | None = None
        names: tuple[str, ...] = ()
        if self.feature_mode in ("rules", "embedding_rules"):
            rule_map = extract_rule_features(query, context)
            names = tuple(rule_map)
            rules = np.asarray([rule_map[key] for key in names], dtype=np.float64)
        return embedding, rules, names

    def _feature_vector(self, query: str, context: RoutingContext) -> np.ndarray:
        if not self.is_fitted:
            msg = "TwoStageEmbeddingRouter must be fitted before calling score()"
            raise RuntimeError(msg)
        embedding, rules, names = self._extract_parts(query, context)
        parts: list[np.ndarray] = []
        if embedding is not None:
            parts.append(self._project(embedding))
        if rules is not None:
            if names != self._rule_names:
                msg = "Rule feature names do not match fitted router"
                raise ValueError(msg)
            standardized = (rules - np.asarray(self._rule_mean)) / np.asarray(self._rule_scale)
            parts.append(standardized / math.sqrt(len(self._rule_names)))
        return np.concatenate(parts)

    def _raw_scores(
        self, query: str, context: RoutingContext
    ) -> tuple[dict[str, float], float, dict[str, float]]:
        if not self.is_fitted:
            msg = "TwoStageEmbeddingRouter must be fitted before calling score()"
            raise RuntimeError(msg)
        vector = self._feature_vector(query, context)
        if self._small_constant is None:
            small_probability = float(
                self._sigmoid(vector @ np.asarray(self._small_weights) + self._small_bias)
            )
        else:
            small_probability = self._small_constant

        if self.neighbors:
            similarities = self._neighbor_vectors @ vector
            nearest = np.argsort(-similarities, kind="stable")[: self.neighbors]
            weights = np.exp(
                (similarities[nearest] - similarities[nearest[0]]) / self.neighbor_temperature
            )
            successes, failures = self._balanced_masses(self._neighbor_targets)
            hits = float(weights @ successes[nearest])
            misses = float(weights @ failures[nearest])
            small_probability = (small_probability + hits / (hits + misses)) / 2

        if self._large_constant is None:
            large_probability = float(
                self._sigmoid(vector @ np.asarray(self._tier_weights) + self._tier_bias)
            )
        else:
            large_probability = self._large_constant

        small_weight = small_probability / self.small_threshold
        non_small_weight = (1.0 - small_probability) / (1.0 - self.small_threshold)
        # The winning upper tier must compete at the full non-small weight, so
        # uncertainty between medium and large cannot shift the small threshold.
        upper_peak = max(large_probability, 1.0 - large_probability)
        raw_scores = {
            "small": small_weight,
            "medium": non_small_weight * ((1.0 - large_probability) / upper_peak),
            "large": non_small_weight * (large_probability / upper_peak),
        }
        return (
            raw_scores,
            small_probability,
            {
                "p_small_sufficient": small_probability,
                "p_large_given_not_small": large_probability,
                "embedding_dim": float(self._embedding_dim or 0),
            },
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize a fitted router to a JSON-compatible mapping."""
        if not self.is_fitted:
            msg = "Cannot serialize unfitted TwoStageEmbeddingRouter"
            raise RuntimeError(msg)
        state: dict[str, Any] = {
            "name": self.name,
            "tier_order": list(self.tier_order),
            "feature_mode": self.feature_mode,
            "small_threshold": self.small_threshold,
            "small_l2": self.small_l2,
            "tier_l2": self.tier_l2,
            "class_weight": self.class_weight,
            "epochs": self.epochs,
            "learning_rate": self.learning_rate,
            "embedding_dim": self._embedding_dim,
            "rule_names": list(self._rule_names),
            "rule_mean": list(self._rule_mean),
            "rule_scale": list(self._rule_scale),
            "small_weights": list(self._small_weights),
            "small_bias": self._small_bias,
            "small_constant": self._small_constant,
            "tier_weights": list(self._tier_weights),
            "tier_bias": self._tier_bias,
            "large_constant": self._large_constant,
        }
        if self.preprocessing != "l2":
            state.update(
                preprocessing=self.preprocessing,
                pca_dim=self.pca_dim,
                center=self._center.tolist(),
                transform=self._transform.tolist(),
            )
        if self.neighbors or self.neighbor_temperature != 0.03:
            state.update(neighbors=self.neighbors, neighbor_temperature=self.neighbor_temperature)
        if self.neighbors:
            state.update(
                neighbor_vectors=self._neighbor_vectors.tolist(),
                neighbor_targets=self._neighbor_targets.tolist(),
            )
        if self._soft:
            state["soft_targets"] = True
        return state

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        tiers: Mapping[str, TierCapabilities],
        *,
        embed_fn: EmbedFn | None = None,
        capability_filter: CapabilityFilter | None = None,
    ) -> TwoStageEmbeddingRouter:
        """Restore a fitted `TwoStageEmbeddingRouter` from its serialized mapping."""
        router = cls(
            tiers,
            feature_mode=data["feature_mode"],
            small_threshold=float(data["small_threshold"]),
            small_l2=float(data["small_l2"]),
            tier_l2=float(data["tier_l2"]),
            class_weight=data["class_weight"],
            preprocessing=data.get("preprocessing", "l2"),
            pca_dim=int(data.get("pca_dim", 0)),
            neighbors=int(data.get("neighbors", 0)),
            neighbor_temperature=float(data.get("neighbor_temperature", 0.03)),
            epochs=int(data["epochs"]),
            learning_rate=float(data["learning_rate"]),
            embed_fn=embed_fn,
            tier_order=tuple(str(t) for t in data["tier_order"]),
            capability_filter=capability_filter,
            name=str(data.get("name", "two_stage_embedding")),
        )
        router._embedding_dim = int(data["embedding_dim"])
        router._rule_names = tuple(str(key) for key in data["rule_names"])
        router._rule_mean = [float(value) for value in data["rule_mean"]]
        router._rule_scale = [float(value) for value in data["rule_scale"]]
        router._small_weights = [float(value) for value in data["small_weights"]]
        router._small_bias = float(data["small_bias"])
        raw_small_constant = data.get("small_constant")
        router._small_constant = None if raw_small_constant is None else float(raw_small_constant)
        router._tier_weights = [float(value) for value in data["tier_weights"]]
        router._tier_bias = float(data["tier_bias"])
        raw_large_constant = data.get("large_constant")
        router._large_constant = None if raw_large_constant is None else float(raw_large_constant)
        dim = router._embedding_dim
        router._soft = bool(data.get("soft_targets", False))
        if router.preprocessing != "l2":
            router._center = np.asarray(data["center"], dtype=float)
            router._transform = np.asarray(data["transform"], dtype=float)
            shape = (dim, router.pca_dim) if router.pca_dim else (dim,)
            if (
                router._center.shape != (dim,)
                or router._transform.shape != shape
                or not np.isfinite(router._center).all()
                or not np.isfinite(router._transform).all()
                or (not router.pca_dim and np.any(router._transform <= 0))
            ):
                raise ValueError("Invalid serialized embedding transform")
        if router.neighbors:
            router._neighbor_vectors = np.asarray(data["neighbor_vectors"], dtype=float)
            rates = np.asarray(data["neighbor_targets"], dtype=float)
            if (
                rates.ndim != 1
                or not rates.size
                or not np.all((rates >= 0) & (rates <= 1))
                or router._neighbor_vectors.shape != (rates.size, dim)
                or not np.isfinite(router._neighbor_vectors).all()
            ):
                raise ValueError("Invalid serialized neighbor data")
            router._neighbor_targets = rates
        expected_dim = (router.pca_dim or dim) + len(router._rule_names)
        if (
            router._embedding_dim < 0
            or (router.feature_mode == "rules" and router._embedding_dim != 0)
            or len(router._rule_mean) != len(router._rule_names)
            or len(router._rule_scale) != len(router._rule_names)
            or (router._small_constant is None and len(router._small_weights) != expected_dim)
            or (router._large_constant is None and len(router._tier_weights) != expected_dim)
        ):
            msg = "Invalid serialized TwoStageEmbeddingRouter shape"
            raise ValueError(msg)
        router._fitted = True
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
