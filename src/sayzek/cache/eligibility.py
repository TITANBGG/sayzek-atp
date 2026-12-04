"""Cache eligibility (ADR-006 rules 1-2, lifecycle rule L2).

Only a request with exactly one user message (system/developer prompts excluded), no tool
definitions and no tool-role message may read or write the cache. A message that carries a
document is split into document (hashed into the key) and question (embedded); a long message
whose question cannot be separated reliably bypasses the cache. Time-sensitive questions never
read or write the cache.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from sayzek.normalize.turkish import turkish_casefold
from sayzek.tokens import upper_token_estimate

DOCUMENT_TOKEN_LIMIT = 512
"""ADR-006 rule 2: an unsplittable message above this many tokens bypasses the cache."""

Category = Literal["genel", "belge_bagli"]

_SYSTEM_ROLES = frozenset({"system", "developer"})
_TOOL_ROLES = frozenset({"tool", "function"})
_TOOL_FIELDS = ("tools", "tool_choice", "functions", "function_call")
_PARAGRAPH_RE = re.compile(r"\n[ \t]*\n")
_ASCII_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")

# ADR-006 "zamana_duyarli" cues (Faz 1.10 list), matched on casefolded ASCII-folded text.
# Faz 2 extends the list on the dev set only.
_TIME_SENSITIVE_RE = re.compile(
    r"\b(?:bugun\w*|su ?an\w*|simdi\w*|son durum\w*|guncel\w*|bu hafta\w*"
    r"|kur|kuru|kurun|kurlar\w*|hava durumu\w*)\b"
)


@dataclass(frozen=True)
class Eligibility:
    """Outcome of the eligibility check; `reason` names the bypass cause when ineligible."""

    eligible: bool
    reason: str | None = None
    question: str = ""
    document: str | None = None
    system_prompt: str = ""
    category: Category | None = None


def estimate_tokens(text: str) -> int:
    """Upper token estimate shared with the gateway reservation (Faz 1.6, `sayzek.tokens`)."""
    return upper_token_estimate(text)


def ascii_fold(text: str) -> str:
    """Turkish-aware casefold followed by folding Turkish letters to ASCII."""
    return turkish_casefold(text).translate(_ASCII_FOLD)


def is_time_sensitive(text: str) -> bool:
    """Return True when the text asks about a current state (ADR-006 `zamana_duyarli`)."""
    return _TIME_SENSITIVE_RE.search(ascii_fold(text)) is not None


def _bypass(reason: str) -> Eligibility:
    return Eligibility(eligible=False, reason=reason)


def _split_document(text: str) -> tuple[str | None, str] | None:
    """Split `text` into (document, question); None when the question cannot be separated.

    A question is separable only when the message has at least two blank-line separated
    paragraphs and the last one ends with `?`. Otherwise the whole message is the question.
    """
    paragraphs = _PARAGRAPH_RE.split(text.strip())
    if len(paragraphs) >= 2 and paragraphs[-1].strip().endswith("?"):
        match = list(_PARAGRAPH_RE.finditer(text.strip()))[-1]
        document = text.strip()[: match.start()].strip()
        return document, paragraphs[-1].strip()
    if estimate_tokens(text) > DOCUMENT_TOKEN_LIMIT:
        return None
    return None, text.strip()


def assess_eligibility(body: Mapping[str, Any]) -> Eligibility:
    """Apply ADR-006 rules 1-2 and L2 to an OpenAI chat completion request body."""
    messages = body.get("messages")
    if not isinstance(messages, list) or not all(isinstance(m, Mapping) for m in messages):
        return _bypass("malformed_messages")
    roles = [str(m.get("role", "")) for m in messages]
    if any(role in _TOOL_ROLES for role in roles):
        return _bypass("tool_role")
    if any(body.get(name) for name in _TOOL_FIELDS):
        return _bypass("tools")
    turns = [m for m in messages if str(m.get("role", "")) not in _SYSTEM_ROLES]
    if not turns:
        return _bypass("no_user_message")
    if len(turns) > 1 or str(turns[0].get("role", "")) != "user":
        return _bypass("multi_turn")
    n_choices = body.get("n")
    if n_choices is not None and n_choices != 1:
        return _bypass("multiple_choices")

    system_parts: list[str] = []
    for message in messages:
        if str(message.get("role", "")) in _SYSTEM_ROLES:
            content = message.get("content", "")
            if not isinstance(content, str):
                return _bypass("non_text_content")
            system_parts.append(content)
    user_content = turns[0].get("content")
    if not isinstance(user_content, str):
        return _bypass("non_text_content")
    if not user_content.strip():
        return _bypass("empty_question")

    split = _split_document(user_content)
    if split is None:
        return _bypass("long_unsplittable")
    document, question = split
    if estimate_tokens(question) > DOCUMENT_TOKEN_LIMIT:
        return _bypass("long_unsplittable")
    if is_time_sensitive(question):
        return _bypass("time_sensitive")
    return Eligibility(
        eligible=True,
        question=question,
        document=document,
        system_prompt="\n".join(system_parts),
        category="belge_bagli" if document is not None else "genel",
    )
