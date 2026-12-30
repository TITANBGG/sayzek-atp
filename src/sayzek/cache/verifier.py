"""Cache candidate verifier (ADR-011): a small model says whether two messages ask the same thing.

The embedding search only proposes a candidate. The prompt, the request settings and the price are
the ones measured on the dev pool (`configs/experiments/cache-verifiers-1.yaml`); the threshold is
valid only together with them and with the model revision that was measured.
"""

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel, Field

from sayzek.normalize.turkish import turkish_casefold

logger = logging.getLogger(__name__)

SAME_REQUEST_PROMPT = (
    "Bir sohbet asistanına iki ayrı zamanda şu iki mesaj yazıldı.\n"
    "\n"
    "Mesaj 1: {stored}\n"
    "Mesaj 2: {incoming}\n"
    "\n"
    'İki mesaj tam olarak aynı şeyi mi anlatıyor? Cevabın "evet" olursa asistanın Mesaj 1\'e '
    "verdiği yanıt, hiç değiştirilmeden Mesaj 2'ye de gönderilecek. "
    'Yalnızca "evet" ya da "hayır" yaz.'
)
_FOLD_I = str.maketrans("ı", "i")


class VerifierConfig(BaseModel):
    """Gateway `cache.verifier:` section; the threshold is chosen on dev only (Faz 2.5)."""

    enabled: bool = False
    model: str = "qwen3.8-flash-next"
    routed_model: str = "qwen/qwen3.8-flash-next"
    """Model that must have answered; a provider that does not report it cannot be checked."""
    threshold: float | None = Field(default=None, allow_inf_nan=False)
    """Log-odds of "evet" that a candidate must exceed."""
    timeout_ms: float = Field(default=3135.0, gt=0.0)
    """Measured P95 (2,090 ms, 2026-12-23) x 1.5, the ADR-003 rule."""
    price_per_1m_in_usd: float = Field(default=0.567, ge=0.0)
    price_per_1m_out_usd: float = Field(default=1.776, ge=0.0)


@dataclass(frozen=True)
class Verdict:
    """Log-odds that both messages ask the same thing; None when another model answered."""

    log_odds: float | None
    usd: float


class Verifier(Protocol):
    """Anything that can compare a stored message with an incoming one."""

    async def verify(self, stored: str, incoming: str) -> Verdict:
        """Rate one pair of raw messages."""
        ...


class ChatBackend(Protocol):
    """The part of `UpstreamClient` the verifier needs (kept abstract to avoid an import cycle)."""

    async def chat_completion(self, payload: dict[str, Any]) -> dict[str, Any]:
        """POST an OpenAI `/chat/completions` request and return the JSON object."""
        ...


def yes_no_log_odds(body: Mapping[str, Any]) -> float:
    """Return log P("evet") - log P("hayır") from the first answer token."""
    listed = body["choices"][0]["logprobs"]["content"][0]["top_logprobs"]
    sides: dict[str, list[float]] = {"evet": [], "hayir": []}
    for entry in listed:
        token = turkish_casefold(entry["token"]).translate(_FOLD_I).strip()
        for word, values in sides.items():
            if token and (word.startswith(token) or token.startswith(word)):
                values.append(float(entry["logprob"]))
    if not sides["evet"] and not sides["hayir"]:
        raise ValueError("neither answer is among the listed tokens")
    # An unlisted token is at most as likely as the least likely listed one.
    floor = min(float(entry["logprob"]) for entry in listed)
    yes, no = (
        math.log(sum(map(math.exp, values))) if values else floor for values in sides.values()
    )
    return yes - no


class UpstreamVerifier:
    """Verify through the gateway's persistent upstream client."""

    def __init__(self, upstream: ChatBackend, config: VerifierConfig) -> None:
        """Bind the verifier to an upstream client."""
        self._upstream = upstream
        self._config = config

    async def verify(self, stored: str, incoming: str) -> Verdict:
        """Ask the model once; a malformed answer raises and the caller treats it as a miss."""
        body = await self._upstream.chat_completion(
            {
                "model": self._config.model,
                "messages": [
                    {
                        "role": "user",
                        "content": SAME_REQUEST_PROMPT.format(stored=stored, incoming=incoming),
                    }
                ],
                "temperature": 0.0,
                "max_tokens": 8,
                "logprobs": True,
                "top_logprobs": 20,
                "chat_template_kwargs": {"enable_thinking": False},
            }
        )
        raw_usage = body.get("usage")
        usage: Mapping[str, Any] = raw_usage if isinstance(raw_usage, Mapping) else {}
        usd = (
            _count(usage, "prompt_tokens") * self._config.price_per_1m_in_usd
            + _count(usage, "completion_tokens") * self._config.price_per_1m_out_usd
        ) / 1e6
        evren = usage.get("evren")
        routed = evren.get("routed_model") if isinstance(evren, Mapping) else None
        if routed and routed != self._config.routed_model:
            logger.warning(
                "Cache verifier model mismatch: expected=%s served=%r",
                self._config.routed_model,
                routed,
            )
            return Verdict(log_odds=None, usd=usd)
        return Verdict(log_odds=yes_no_log_odds(body), usd=usd)


def _count(usage: Mapping[str, Any], key: str) -> int:
    value = usage.get(key)
    return max(0, value) if isinstance(value, int) and not isinstance(value, bool) else 0
