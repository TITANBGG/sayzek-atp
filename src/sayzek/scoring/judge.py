"""Provider-agnostic independent LLM rubric judge infrastructure (Kart O, ADR-010)."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, Field

JUDGE_PROMPT_VERSION = "judge-v1.0"
FORBIDDEN_JUDGE_FAMILIES: tuple[str, ...] = (
    "google",
    "gemma",
    "qwen",
    "zai",
    "zhipu",
    "glm",
    "deepseek",
)

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class JudgeIndependenceError(ValueError):
    """Raised when a judge model/provider belongs to a forbidden tier or generator family."""


class JudgeParseError(ValueError):
    """Raised when judge JSON output fails schema or criterion-index validation."""


class JudgeInput(BaseModel):
    """Structured rubric-grading request for one comparison response."""

    item_id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    sources: str = ""
    rubric: list[str] = Field(min_length=1)
    response_text: str
    rubric_weights: list[int] | None = None


class JudgePrompt(BaseModel):
    """Versioned system and user prompts for an independent rubric judge."""

    prompt_version: str = JUDGE_PROMPT_VERSION
    system_prompt: str
    user_prompt: str


class JudgeRawResponse(BaseModel):
    """Raw completion payload returned by any `JudgeBackend` implementation."""

    text: str
    returned_model: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0


class CriterionVerdict(BaseModel):
    """Binary (0/1) criterion verdict with short justification."""

    index: int = Field(ge=1)
    score: int = Field(ge=0, le=1)
    reason: str = ""


class JudgeResult(BaseModel):
    """Validated per-criterion and overall score produced by `RubricJudge`."""

    item_id: str
    model_id: str
    provider: str | None = None
    prompt_version: str = JUDGE_PROMPT_VERSION
    criteria: list[CriterionVerdict]
    overall_score: float
    tokens_in: int = 0
    tokens_out: int = 0
    raw_text: str


class JudgeBackend(Protocol):
    """Provider-agnostic async completion interface for external LLM judges."""

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        model_id: str,
    ) -> JudgeRawResponse: ...


def assert_independent_judge_model(model_id: str, provider: str | None = None) -> None:
    """Enforce ADR-010 independence: reject evaluated tier and rubric/data generator families."""
    combined = f"{model_id} {provider or ''}".lower()
    if not combined.strip():
        msg = "Judge model_id must be non-empty"
        raise JudgeIndependenceError(msg)
    for family in FORBIDDEN_JUDGE_FAMILIES:
        if family in combined:
            msg = (
                f"Judge model {model_id!r} (provider={provider!r}) violates ADR-010 independence "
                f"(forbidden family {family!r}: evaluated tiers or DeepSeek generator)."
            )
            raise JudgeIndependenceError(msg)


def build_judge_prompt(item: JudgeInput) -> JudgePrompt:
    """Build anti-verbosity Turkish rubric prompt with fixed `JUDGE_PROMPT_VERSION`."""
    system_prompt = (
        "Sen Türkçe çok kaynaklı karşılaştırma yanıtlarını değerlendiren bağımsız bir hakemsin. "
        "Yalnızca verilen rubrik maddelerinin her birini bağımsız olarak 0 (karşılanmadı) veya "
        "1 (tam karşılandı) şeklinde puanla. Yanıt uzunluğunu, süslü dili veya istenmeyen "
        "ek ayrıntıları ASLA ödüllendirme; kısa ve öz doğru yanıt uzun yanıtla eşit puan alır. "
        "Çıktını yalnızca şu JSON şemasında ver:\n"
        '{"criteria": [{"index": 1, "score": 0, "reason": "kısa gerekçe"}]}'
    )
    rubric_lines = "\n".join(f"{idx}) {crit}" for idx, crit in enumerate(item.rubric, start=1))
    sources_block = item.sources.strip() or "(Kaynak verilmedi)"
    user_prompt = (
        f"Öğe Kimliği: {item.item_id}\n"
        f"Soru: {item.question}\n\n"
        f"Kaynaklar:\n{sources_block}\n\n"
        f"Rubrik Maddeleri:\n{rubric_lines}\n\n"
        f"Model Yanıtı:\n{item.response_text}\n"
    )
    return JudgePrompt(
        prompt_version=JUDGE_PROMPT_VERSION,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
    )


def _strip_code_fence(raw_text: str) -> str:
    stripped = raw_text.strip()
    if stripped.startswith("```"):
        stripped = _FENCE_RE.sub("", stripped).strip()
    return stripped


def rubric_score(met: Sequence[int], weights: Sequence[int]) -> float:
    """Share of the rubric weight that an answer earns, 0–100; weight 0 is not counted."""
    active_weight = sum(w for w in weights if w > 0)
    if active_weight <= 0:
        msg = "At least one rubric criterion must have positive weight"
        raise ValueError(msg)
    earned = sum(m * w for m, w in zip(met, weights, strict=True) if w > 0)
    return 100.0 * (earned / active_weight)


def parse_judge_json(
    raw_text: str,
    n_criteria: int,
    *,
    rubric_weights: Sequence[int] | None = None,
) -> tuple[list[CriterionVerdict], float]:
    """Parse strict per-criterion 0/1 JSON verdicts and compute 0–100 overall score."""
    if n_criteria < 1:
        msg = f"n_criteria must be >= 1, got {n_criteria}"
        raise ValueError(msg)
    if rubric_weights is not None and len(rubric_weights) != n_criteria:
        msg = f"rubric_weights length ({len(rubric_weights)}) != n_criteria ({n_criteria})"
        raise ValueError(msg)

    cleaned = _strip_code_fence(raw_text)
    try:
        parsed = json.loads(cleaned)
    except ValueError as exc:
        msg = f"Judge response is not valid JSON: {exc}"
        raise JudgeParseError(msg) from exc

    if not isinstance(parsed, dict) or not isinstance(parsed.get("criteria"), list):
        msg = "Judge JSON must be an object with a `criteria` list"
        raise JudgeParseError(msg)

    by_index: dict[int, CriterionVerdict] = {}
    for entry in parsed["criteria"]:
        if not isinstance(entry, dict):
            msg = "Each criterion entry must be a JSON object"
            raise JudgeParseError(msg)
        raw_idx = entry.get("index")
        raw_score = entry.get("score")
        if isinstance(raw_idx, bool) or not isinstance(raw_idx, int):
            msg = f"Criterion index must be an integer, got {raw_idx!r}"
            raise JudgeParseError(msg)
        if isinstance(raw_score, bool) or raw_score not in (0, 1):
            msg = f"Criterion score must be 0 or 1, got {raw_score!r}"
            raise JudgeParseError(msg)
        if raw_idx < 1 or raw_idx > n_criteria:
            msg = f"Criterion index {raw_idx} out of bounds 1..{n_criteria}"
            raise JudgeParseError(msg)
        if raw_idx in by_index:
            msg = f"Duplicate criterion index {raw_idx}"
            raise JudgeParseError(msg)
        reason = str(entry.get("reason", ""))
        by_index[raw_idx] = CriterionVerdict(index=raw_idx, score=int(raw_score), reason=reason)

    expected = set(range(1, n_criteria + 1))
    if set(by_index.keys()) != expected:
        missing = sorted(expected - set(by_index.keys()))
        msg = f"Missing criterion indices in judge output: {missing}"
        raise JudgeParseError(msg)

    verdicts = [by_index[i] for i in range(1, n_criteria + 1)]
    weights = list(rubric_weights) if rubric_weights is not None else [1] * n_criteria
    return verdicts, rubric_score([v.score for v in verdicts], weights)


class RubricJudge:
    """Provider-agnostic independent LLM judge enforcing ADR-010 family separation."""

    def __init__(
        self,
        backend: JudgeBackend,
        *,
        model_id: str,
        provider: str | None = None,
    ) -> None:
        assert_independent_judge_model(model_id, provider=provider)
        self.backend = backend
        self.model_id = model_id
        self.provider = provider

    async def evaluate(self, item: JudgeInput) -> JudgeResult:
        """Score one comparison item against its rubric using the configured backend."""
        prompt = build_judge_prompt(item)
        raw = await self.backend.complete(
            prompt.system_prompt,
            prompt.user_prompt,
            model_id=self.model_id,
        )
        return self.score_response(item, raw)

    def score_response(self, item: JudgeInput, raw: JudgeRawResponse) -> JudgeResult:
        """Score a received response while allowing callers to journal failed attempts."""
        verdicts, overall = parse_judge_json(
            raw.text,
            len(item.rubric),
            rubric_weights=item.rubric_weights,
        )
        return JudgeResult(
            item_id=item.item_id,
            model_id=self.model_id,
            provider=self.provider,
            prompt_version=JUDGE_PROMPT_VERSION,
            criteria=verdicts,
            overall_score=overall,
            tokens_in=raw.tokens_in,
            tokens_out=raw.tokens_out,
            raw_text=raw.text,
        )
