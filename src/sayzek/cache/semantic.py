"""Semantic cache orchestration (Faz 2.2): eligibility, scoped lookup, write policy,
verification, single-flight and fail-open (ADR-002, ADR-003, ADR-006, ADR-011).

Every failure inside the cache (key building, embedding, search, write) is reported as a
decision/reason pair and never raised to the gateway: the request then simply bypasses the cache.
"""

import asyncio
import logging
import math
import time
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from sayzek.cache.eligibility import Eligibility, assess_eligibility
from sayzek.cache.embedder import Embedder
from sayzek.cache.key import ScopeParts, flight_key, params_fingerprint, scope_key
from sayzek.cache.store import CacheEntry, VectorStore
from sayzek.cache.verifier import Verifier, VerifierConfig
from sayzek.normalize.turkish import normalize_turkish

logger = logging.getLogger(__name__)

_DAY_S = 86400.0
TTL_SECONDS: dict[str, float] = {"genel": 30 * _DAY_S, "belge_bagli": 7 * _DAY_S}
"""ADR-006 TTL table (owner decision 2026-12-04); `zamana_duyarli` is never cached."""

WRITABLE_TIERS = frozenset({"medium", "large"})
"""ADR-006 rule 4: without cascade acceptance only medium/large answers are written."""

LookupDecision = Literal["hit", "miss", "bypass", "error"]
VerifyOutcome = Literal["accepted", "rejected", "identical", "timeout", "error", "model_mismatch"]
"""`identical`: the raw texts are equal, so the model was not asked."""


class CacheConfig(BaseModel):
    """Gateway `cache:` section. Disabled by default; the threshold is chosen on dev (2.5)."""

    enabled: bool = False
    db_path: Path = Path("runs/cache.sqlite3")
    similarity_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    """Decides alone without the verifier; with it, an optional floor for asking it at all."""
    verifier: VerifierConfig = Field(default_factory=VerifierConfig)
    embedding_model: str = "qwen3-embedding-8b"
    embed_timeout_ms: float = Field(default=730.0, gt=0.0)
    store_timeout_ms: float = Field(default=50.0, gt=0.0)
    policy_version: int = Field(default=1, ge=1)
    max_entries: int = Field(default=50_000, ge=1)
    """L6 LRU cap; the ADR-002 reopen condition (50,000 entries) is the provisional default."""

    @model_validator(mode="after")
    def _threshold_required_when_enabled(self) -> Self:
        if not self.enabled:
            return self
        if self.verifier.enabled:
            if self.verifier.threshold is None:
                msg = "cache.verifier.threshold is required when the cache is enabled"
                raise ValueError(msg)
        elif self.similarity_threshold is None:
            msg = "cache.similarity_threshold is required when the cache is enabled"
            raise ValueError(msg)
        return self


@dataclass(frozen=True)
class CacheRequest:
    """Per-request cache context derived once from the request body."""

    eligibility: Eligibility
    scope_key: str = ""
    flight_key: str = ""
    normalized_question: str = ""
    tenant: str = ""
    user_hash: str = ""
    role: str = ""

    @property
    def eligible(self) -> bool:
        """True when the request may read and write the cache."""
        return self.eligibility.eligible

    @property
    def bypass_reason(self) -> str | None:
        """Why the request bypasses the cache, if it does."""
        return self.eligibility.reason


@dataclass(frozen=True)
class LookupResult:
    """Outcome of one cache read; `vector` is reused by the write after a miss."""

    decision: LookupDecision
    reason: str | None = None
    entry: CacheEntry | None = None
    vector: list[float] | None = None
    embedding_revision: str | None = None
    embed_ms: float | None = None
    search_ms: float | None = None
    verify: VerifyOutcome | None = None
    verify_score: float | None = None
    verify_usd: float = 0.0
    verify_ms: float | None = None


@dataclass
class Flight:
    """Single-flight membership: the leader publishes, followers read `shared`."""

    leader: bool
    shared: dict[str, Any] | None = None
    published: dict[str, Any] | None = field(default=None, repr=False)

    def publish(self, response_json: dict[str, Any]) -> None:
        """Offer the leader's cacheable answer to waiting followers."""
        self.published = response_json


def write_decision(
    response_json: Mapping[str, Any], *, tier: str, cascade_accepted: bool
) -> str | None:
    """Return None when ADR-006 rule 4 allows writing the response, else the refusal reason."""
    choices = response_json.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return "choices"
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        return "finish_reason"
    message = choice.get("message")
    if not isinstance(message, dict) or message.get("tool_calls"):
        return "tool_calls"
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        return "empty_content"
    if not cascade_accepted and tier not in WRITABLE_TIERS:
        return "small_tier_without_cascade"
    return None


class SemanticCache:
    """Scoped semantic cache over an embedded vector store."""

    def __init__(
        self,
        *,
        config: CacheConfig,
        store: VectorStore,
        embedder: Embedder,
        verifier: Verifier | None = None,
    ) -> None:
        """Wire the parts; the threshold of whichever part decides must be set (ADR-011)."""
        if config.verifier.enabled:
            if verifier is None or config.verifier.threshold is None:
                msg = "SemanticCache requires a verifier and cache.verifier.threshold"
                raise ValueError(msg)
        elif config.similarity_threshold is None:
            msg = "SemanticCache requires cache.similarity_threshold"
            raise ValueError(msg)
        self._config = config
        self._threshold = (
            -math.inf if config.similarity_threshold is None else config.similarity_threshold
        )
        self._verifier = verifier if config.verifier.enabled else None
        self._store = store
        self._embedder = embedder
        self._flights: dict[str, asyncio.Future[dict[str, Any] | None]] = {}

    def prepare(
        self,
        body: Mapping[str, Any],
        *,
        tenant: str,
        user_hash: str,
        role: str,
        model_id: str,
        model_revision: str,
    ) -> CacheRequest:
        """Assess eligibility and build the scope and single-flight keys (fail-open)."""
        try:
            eligibility = assess_eligibility(body)
            if not eligibility.eligible:
                return CacheRequest(eligibility=eligibility)
            parts = ScopeParts(
                tenant=tenant,
                user=user_hash,
                role=role,
                system_prompt=eligibility.system_prompt,
                document=eligibility.document,
                params=params_fingerprint(body),
                model_id=model_id,
                model_revision=model_revision,
                embedding_model=self._config.embedding_model,
            )
            scope = scope_key(parts)
            question = normalize_turkish(eligibility.question)
            return CacheRequest(
                eligibility=eligibility,
                scope_key=scope,
                flight_key=flight_key(scope, question),
                normalized_question=question,
                tenant=tenant,
                user_hash=user_hash,
                role=role,
            )
        except Exception:
            logger.exception("Cache prepare failed; bypassing cache")
            return CacheRequest(eligibility=Eligibility(eligible=False, reason="cache_error"))

    async def lookup(self, request: CacheRequest) -> LookupResult:
        """Embed the question, search its scope and verify the nearest entry.

        An embedding or search failure yields decision `error`, an unusable verdict `miss`.
        """
        if not request.eligible:
            return LookupResult(decision="bypass", reason=request.bypass_reason)
        started = time.perf_counter()
        try:
            embedding = await asyncio.wait_for(
                self._embedder.embed(request.normalized_question),
                timeout=self._config.embed_timeout_ms / 1000.0,
            )
        except TimeoutError:
            return LookupResult(decision="error", reason="embed_timeout", embed_ms=_ms(started))
        except Exception:
            logger.warning("Cache embedding failed; bypassing cache", exc_info=True)
            return LookupResult(decision="error", reason="embed_error", embed_ms=_ms(started))
        embed_ms = _ms(started)
        started = time.perf_counter()
        try:
            entry = await asyncio.wait_for(
                asyncio.to_thread(
                    self._store.search,
                    scope_key=request.scope_key,
                    vector=embedding.vector,
                    embedding_revision=embedding.revision,
                    threshold=self._threshold,
                ),
                timeout=self._config.store_timeout_ms / 1000.0,
            )
        except TimeoutError:
            reason = "search_timeout"
        except Exception:
            logger.warning("Cache search failed; bypassing cache", exc_info=True)
            reason = "search_error"
        else:
            found = LookupResult(
                decision="hit" if entry is not None else "miss",
                entry=entry,
                vector=embedding.vector,
                embedding_revision=embedding.revision,
                embed_ms=embed_ms,
                search_ms=_ms(started),
            )
            return await self._verified(request, found)
        return LookupResult(
            decision="error", reason=reason, embed_ms=embed_ms, search_ms=_ms(started)
        )

    async def _verified(self, request: CacheRequest, found: LookupResult) -> LookupResult:
        """Keep the hit only if the verifier accepts it (ADR-011); its failures are misses."""
        if found.entry is None or self._verifier is None:
            return found
        incoming = request.eligibility.question
        if found.entry.question == incoming:
            return replace(found, verify="identical")
        limit = self._config.verifier.threshold
        assert limit is not None  # checked in __init__
        score: float | None = None
        usd = 0.0
        outcome: VerifyOutcome
        started = time.perf_counter()
        try:
            verdict = await asyncio.wait_for(
                self._verifier.verify(found.entry.question, incoming),
                timeout=self._config.verifier.timeout_ms / 1000.0,
            )
        except TimeoutError:
            outcome = "timeout"
        except Exception:
            logger.warning("Cache verification failed; treated as a miss", exc_info=True)
            outcome = "error"
        else:
            score, usd = verdict.log_odds, verdict.usd
            if score is None:
                outcome = "model_mismatch"
            else:
                outcome = "accepted" if score > limit else "rejected"
        accepted = outcome == "accepted"
        return replace(
            found,
            decision="hit" if accepted else "miss",
            entry=found.entry if accepted else None,
            verify=outcome,
            verify_score=score,
            verify_usd=usd,
            verify_ms=_ms(started),
        )

    async def offer(
        self,
        request: CacheRequest,
        lookup: LookupResult,
        response_json: dict[str, Any],
        *,
        tier: str,
        cascade_accepted: bool,
        request_id: str,
        model_id: str,
        model_revision: str,
    ) -> str | None:
        """Write the response if the write policy allows it; return the refusal reason or None."""
        if not request.eligible or request.eligibility.category is None:
            return "ineligible"
        refusal = write_decision(response_json, tier=tier, cascade_accepted=cascade_accepted)
        if refusal is not None:
            return refusal
        if lookup.vector is None or lookup.embedding_revision is None:
            return "no_vector"
        try:
            await asyncio.wait_for(
                asyncio.to_thread(
                    self._store.put,
                    scope_key=request.scope_key,
                    question=request.eligibility.question,
                    vector=lookup.vector,
                    embedding_revision=lookup.embedding_revision,
                    response_json=response_json,
                    category=request.eligibility.category,
                    ttl_s=TTL_SECONDS[request.eligibility.category],
                    source_request_id=request_id,
                    model_id=model_id,
                    model_revision=model_revision,
                    tenant=request.tenant,
                    user_hash=request.user_hash,
                    role=request.role,
                ),
                timeout=self._config.store_timeout_ms / 1000.0,
            )
        except Exception:
            logger.warning("Cache write failed; response unaffected", exc_info=True)
            return "write_error"
        return None

    @asynccontextmanager
    async def flight(self, request: CacheRequest) -> AsyncIterator[Flight]:
        """Merge concurrent identical eligible requests behind one leader (ADR-006 rule 5).

        Followers wait for the leader and receive its published answer; when the leader
        publishes nothing (error, disconnect, unwritable answer) they proceed on their own.
        """
        if not request.eligible:
            yield Flight(leader=True)
            return
        pending = self._flights.get(request.flight_key)
        if pending is not None:
            shared = await asyncio.shield(pending)
            yield Flight(leader=False, shared=shared)
            return
        future: asyncio.Future[dict[str, Any] | None] = asyncio.get_running_loop().create_future()
        self._flights[request.flight_key] = future
        flight = Flight(leader=True)
        try:
            yield flight
        finally:
            del self._flights[request.flight_key]
            future.set_result(flight.published)


def _ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000.0
