"""Token log-probability confidence extraction, ECE, and temperature calibration (Faz 1.5)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, Field

# Token that closes the thinking part of an answer: `gemma-4-31b`, then `qwen3.8` and `glm-5.3`.
END_OF_THINKING = frozenset({"<channel|>", "</think>"})


class LogprobConfidence(BaseModel):
    """Single-pass confidence summary derived from OpenAI/vLLM token logprobs."""

    mean_logprob: float | None = None
    mean_entropy: float | None = None
    min_token_prob: float | None = None
    n_tokens: int = Field(default=0, ge=0)
    confidence: float = Field(ge=0.0, le=1.0)


def _answer_tokens(choice: Mapping[str, Any]) -> list[Any]:
    """Token entries of the answer, without the thinking that came before it."""
    message = choice.get("message")
    if isinstance(message, Mapping) and not (message.get("content") or message.get("tool_calls")):
        return []  # cut off while thinking, so there is no answer to trust
    logprobs = choice.get("logprobs")
    content = logprobs.get("content") if isinstance(logprobs, Mapping) else None
    if not isinstance(content, list):
        return []
    entries = [entry for entry in content if isinstance(entry, Mapping)]
    ends = [i for i, entry in enumerate(entries) if entry.get("token") in END_OF_THINKING]
    return entries[ends[-1] + 1 :] if ends else entries


def extract_logprob_confidence(
    response_json: Mapping[str, Any],
    *,
    temperature: float = 1.0,
) -> LogprobConfidence:
    """Compute bounded confidence from the answer tokens in `choices[0].logprobs.content`."""
    if temperature <= 0.0:
        msg = f"temperature must be > 0, got {temperature}"
        raise ValueError(msg)

    choices = response_json.get("choices")
    if not isinstance(choices, list) or not choices:
        return LogprobConfidence(n_tokens=0, confidence=0.0)
    first = choices[0]
    if not isinstance(first, Mapping):
        return LogprobConfidence(n_tokens=0, confidence=0.0)

    logprobs: list[float] = []
    entropies: list[float] = []
    min_prob = 1.0

    for entry in _answer_tokens(first):
        raw_lp = entry.get("logprob")
        if not isinstance(raw_lp, (int, float)) or isinstance(raw_lp, bool):
            continue
        lp = min(0.0, float(raw_lp))
        logprobs.append(lp)
        prob = min(1.0, max(0.0, math.exp(lp / temperature)))
        if prob < min_prob:
            min_prob = prob

        top_raw = entry.get("top_logprobs")
        if isinstance(top_raw, list) and top_raw:
            probs: list[float] = []
            for cand in top_raw:
                if not isinstance(cand, Mapping):
                    continue
                clp = cand.get("logprob")
                if isinstance(clp, (int, float)) and not isinstance(clp, bool):
                    probs.append(max(0.0, math.exp(min(0.0, float(clp)) / temperature)))
            if probs:
                total_p = sum(probs)
                if total_p < 1.0 - 1e-12:
                    probs.append(1.0 - total_p)
                elif total_p > 1.0:
                    probs = [p / total_p for p in probs]
                if len(probs) <= 1:
                    entropies.append(0.0)
                else:
                    raw_ent = -sum(p * math.log(p) for p in probs if p > 0.0)
                    max_ent = math.log(len(probs))
                    entropies.append(min(1.0, max(0.0, raw_ent / max_ent)))

    if not logprobs:
        return LogprobConfidence(n_tokens=0, confidence=0.0)

    mean_lp = sum(logprobs) / len(logprobs)
    mean_prob = min(1.0, max(0.0, math.exp(mean_lp / temperature)))
    if entropies:
        mean_ent = sum(entropies) / len(entropies)
        conf = 0.5 * mean_prob + 0.5 * (1.0 - mean_ent)
    else:
        mean_ent = None
        conf = mean_prob

    return LogprobConfidence(
        mean_logprob=mean_lp,
        mean_entropy=mean_ent,
        min_token_prob=min_prob,
        n_tokens=len(logprobs),
        confidence=min(1.0, max(0.0, conf)),
    )


def expected_calibration_error(
    confidences: Sequence[float],
    accuracies: Sequence[bool],
    *,
    n_bins: int = 10,
) -> float:
    """Compute binned Expected Calibration Error (ECE) over `[0, 1]` confidences."""
    if len(confidences) != len(accuracies):
        msg = f"Length mismatch: {len(confidences)} != {len(accuracies)}"
        raise ValueError(msg)
    if not confidences:
        msg = "Cannot compute ECE on empty sequences"
        raise ValueError(msg)
    if n_bins < 1:
        msg = f"n_bins must be >= 1, got {n_bins}"
        raise ValueError(msg)

    bins_conf: list[list[float]] = [[] for _ in range(n_bins)]
    bins_acc: list[list[float]] = [[] for _ in range(n_bins)]

    for conf, acc in zip(confidences, accuracies, strict=True):
        c = float(conf)
        if not (0.0 <= c <= 1.0) or math.isnan(c):
            msg = f"Confidence must be in [0, 1], got {conf!r}"
            raise ValueError(msg)
        idx = min(n_bins - 1, int(c * n_bins))
        bins_conf[idx].append(c)
        bins_acc[idx].append(1.0 if acc else 0.0)

    n = len(confidences)
    ece = 0.0
    for b_conf, b_acc in zip(bins_conf, bins_acc, strict=True):
        if not b_conf:
            continue
        avg_conf = sum(b_conf) / len(b_conf)
        avg_acc = sum(b_acc) / len(b_acc)
        ece += (len(b_conf) / n) * abs(avg_acc - avg_conf)
    return ece


def calibrate_temperature(
    logprobs: Sequence[float],
    accuracies: Sequence[bool],
    *,
    candidates: Sequence[float] = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0),
) -> float:
    """Select the positive temperature minimizing binary NLL over mean logprobs."""
    if not logprobs or len(logprobs) != len(accuracies):
        msg = f"Expected non-empty aligned sequences ({len(logprobs)} != {len(accuracies)})"
        raise ValueError(msg)
    if not candidates or any(t <= 0.0 for t in candidates):
        msg = "All temperature candidates must be > 0"
        raise ValueError(msg)

    best_temp = float(candidates[0])
    best_nll = float("inf")
    for temp in candidates:
        t_val = float(temp)
        nll = 0.0
        for lp, acc in zip(logprobs, accuracies, strict=True):
            prob = min(1.0 - 1e-12, max(1e-12, math.exp(min(0.0, float(lp)) / t_val)))
            nll -= math.log(prob) if acc else math.log(1.0 - prob)
        if nll < best_nll:
            best_nll = nll
            best_temp = t_val
    return best_temp
