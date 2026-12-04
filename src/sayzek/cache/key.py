"""Scoped cache key (ADR-006 rule 3) and the single-flight identity key."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import astuple, dataclass
from typing import Any

_UNKEYED_FIELDS = frozenset({"messages", "stream", "stream_options", "user"})


@dataclass(frozen=True)
class ScopeParts:
    """Everything a cached answer may depend on besides the question text."""

    tenant: str
    user: str
    role: str
    system_prompt: str
    document: str | None
    params: str
    model_id: str
    model_revision: str
    embedding_model: str


def _digest(value: Any) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def params_fingerprint(body: Mapping[str, Any]) -> str:
    """Hash every request field except messages and transport-only fields.

    Hashing all remaining fields (sampling, format, `extra_body` keys, ...) can only cause
    extra misses, never a hit across different generation settings.
    """
    return _digest({k: v for k, v in body.items() if k not in _UNKEYED_FIELDS})


def scope_key(parts: ScopeParts) -> str:
    """Return the ADR-006 scope key; a JSON list encoding prevents concatenation collisions."""
    return _digest(list(astuple(parts)))


def flight_key(scope: str, normalized_question: str) -> str:
    """Identity of concurrent identical requests merged by single-flight."""
    return _digest([scope, normalized_question])
