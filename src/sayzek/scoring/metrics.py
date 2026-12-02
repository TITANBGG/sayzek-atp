"""Task scoring utilities for Turkish EM/F1, numeric tolerance, and macro averaging."""

import re
from collections import Counter

from sayzek.normalize import normalize_turkish

_PUNCT_STRIP_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")
_NUMBER_TOKEN_RE = re.compile(r"[+-]?\d+(?:[.,]\d+)*")
_TR_SINGLE_DOT_THOUSANDS_RE = re.compile(r"^[1-9]\d{0,2}\.\d{3}$")


def _clean_for_em_f1(text: str) -> str:
    """Normalize Turkish text and strip punctuation for EM/F1 evaluation."""
    normalized = normalize_turkish(text)
    no_punct = _PUNCT_STRIP_RE.sub(" ", normalized)
    return _WHITESPACE_RE.sub(" ", no_punct).strip()


def turkish_exact_match(prediction: str, reference: str) -> float:
    """Return 100.0 if normalized Turkish strings match exactly, else 0.0."""
    return 100.0 if _clean_for_em_f1(prediction) == _clean_for_em_f1(reference) else 0.0


def exact_label_score(prediction: str, reference: str) -> float:
    """Return 100.0 if normalized classification labels match exactly, else 0.0."""
    return turkish_exact_match(prediction, reference)


def turkish_token_f1(prediction: str, reference: str) -> float:
    """Compute bag-of-words token F1 on normalized Turkish text on a 0–100 scale."""
    pred_tokens = _clean_for_em_f1(prediction).split()
    ref_tokens = _clean_for_em_f1(reference).split()
    if not pred_tokens and not ref_tokens:
        return 100.0
    if not pred_tokens or not ref_tokens:
        return 0.0

    overlap = sum((Counter(pred_tokens) & Counter(ref_tokens)).values())
    if overlap == 0:
        return 0.0
    precision = overlap / len(pred_tokens)
    recall = overlap / len(ref_tokens)
    return 100.0 * (2.0 * precision * recall) / (precision + recall)


def parse_turkish_number(text: str) -> float | None:
    """Extract and parse a Turkish or English formatted number from text.

    Single-dot tokens matching `[1-9]\\d{0,2}\\.\\d{3}` (e.g. `1.250`) are treated as Turkish
    thousands separators while preserving `0.xxx` and non-grouped dot decimals (`3.14`).
    """
    match = _NUMBER_TOKEN_RE.search(text.strip())
    if match is None:
        return None
    raw = match.group(0)
    sign = ""
    if raw[0] in "+-":
        sign = raw[0]
        raw = raw[1:]

    if "." in raw and "," in raw:
        # The rightmost separator is the decimal point.
        if raw.rfind(",") > raw.rfind("."):
            canonical = raw.replace(".", "").replace(",", ".")
        else:
            canonical = raw.replace(",", "")
    elif "," in raw:
        canonical = raw.replace(",", "") if raw.count(",") > 1 else raw.replace(",", ".")
    elif "." in raw:
        if raw.count(".") > 1 or _TR_SINGLE_DOT_THOUSANDS_RE.fullmatch(raw) is not None:
            canonical = raw.replace(".", "")
        else:
            canonical = raw
    else:
        canonical = raw

    try:
        return float(f"{sign}{canonical}")
    except ValueError:
        return None


def numeric_tolerance_score(
    prediction: str | float,
    reference: str | float,
    *,
    rel_tol: float = 0.01,
) -> float:
    """Return 100.0 if numeric prediction is within `rel_tol` (default ±1%), else 0.0."""
    if rel_tol < 0.0:
        msg = "rel_tol must be non-negative"
        raise ValueError(msg)

    pred_val = (
        float(prediction)
        if isinstance(prediction, (int, float))
        else parse_turkish_number(prediction)
    )
    ref_val = (
        float(reference) if isinstance(reference, (int, float)) else parse_turkish_number(reference)
    )

    if pred_val is None or ref_val is None:
        return 0.0
    if ref_val == 0.0:
        return 100.0 if abs(pred_val - ref_val) <= rel_tol else 0.0
    return 100.0 if (abs(pred_val - ref_val) / abs(ref_val)) <= rel_tol else 0.0


def macro_weighted_score(
    package_scores: dict[str, float],
    weights: dict[str, float],
) -> float:
    """Compute a normalized weighted macro average across task packages."""
    missing = [key for key in weights if key not in package_scores]
    if missing:
        msg = f"Missing package scores for weights: {missing}"
        raise ValueError(msg)
    total_weight = sum(weights.values())
    if total_weight <= 0.0 or any(w < 0.0 for w in weights.values()):
        msg = "Weights must be non-negative and have a positive sum"
        raise ValueError(msg)
    weighted_sum = sum(package_scores[k] * w for k, w in weights.items())
    return weighted_sum / total_weight
