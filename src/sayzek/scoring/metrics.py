"""Task scoring utilities for Turkish EM/F1, numeric tolerance, and macro averaging."""

import re
from collections import Counter
from collections.abc import Sequence

from sayzek.normalize import normalize_turkish

_OPTIONS_PREFIX = "Seçenekler:"
_NUMBERED_OPTION_RE = re.compile(r"(?:^|\s{2,})(\d+)\)\s+")
# Applied to `_clean_for_em_f1` output, where `2) Kısmen Uygun` has become `2 kısmen uygun`.
_NUMBERED_ANSWER_RE = re.compile(r"(\d+)(?: (.+))?")

_PUNCT_STRIP_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")
_NUMBER_TOKEN_RE = re.compile(r"[+-]?\d+(?:[.,]\d+)*")
_PURE_INT_RE = re.compile(r"^\d+$")
_TR_THOUSANDS_RE = re.compile(r"^[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?$")
_EN_MULTI_COMMA_RE = re.compile(r"^[1-9]\d{0,2}(?:,\d{3}){2,}(?:\.\d+)?$")
_EN_COMMA_DOT_RE = re.compile(r"^[1-9]\d{0,2}(?:,\d{3})+\.\d+$")
_TR_COMMA_DEC_RE = re.compile(r"^\d+,\d+$")
_DOT_DEC_RE = re.compile(r"^\d+\.\d+$")


def _clean_for_em_f1(text: str) -> str:
    """Normalize Turkish text and strip punctuation for EM/F1 evaluation."""
    normalized = normalize_turkish(text)
    no_punct = _PUNCT_STRIP_RE.sub(" ", normalized)
    return _WHITESPACE_RE.sub(" ", no_punct).strip()


def turkish_exact_match(prediction: str, reference: str) -> float:
    """Return 100.0 if normalized Turkish strings match exactly, else 0.0."""
    return 100.0 if _clean_for_em_f1(prediction) == _clean_for_em_f1(reference) else 0.0


def numbered_options_from_prompt(prompt: str) -> list[str]:
    """Return the ordered labels of a `Seçenekler: 1) A  2) B ...` prompt line.

    Returns `[]` when the prompt has no such line or its numbering is not `1..n` in order.
    """
    for line in prompt.splitlines():
        if not line.startswith(_OPTIONS_PREFIX):
            continue
        body = line[len(_OPTIONS_PREFIX) :].strip()
        matches = list(_NUMBERED_OPTION_RE.finditer(body))
        if not matches or any(int(m.group(1)) != i + 1 for i, m in enumerate(matches)):
            return []
        labels = [
            body[m.end() : (matches[i + 1].start() if i + 1 < len(matches) else len(body))].strip()
            for i, m in enumerate(matches)
        ]
        return labels if all(labels) else []
    return []


def exact_label_score(prediction: str, reference: str, *, options: Sequence[str] = ()) -> float:
    """Return 100.0 if normalized classification labels match exactly, else 0.0.

    With the prompt's numbered `options`, an answer that names option `n` by its number, either
    alone (`2`) or followed by exactly that option's label (`2) Kısmen Uygun`), is scored as
    option `n` (`SCORER_VERSION v1.4`). A number that disagrees with the label scores 0.
    """
    if turkish_exact_match(prediction, reference) == 100.0:
        return 100.0
    if not options:
        return 0.0
    match = _NUMBERED_ANSWER_RE.fullmatch(_clean_for_em_f1(prediction))
    if match is None:
        return 0.0
    index = int(match.group(1))
    if not 1 <= index <= len(options):
        return 0.0
    option = options[index - 1]
    rest = match.group(2)
    if rest is not None and rest != _clean_for_em_f1(option):
        return 0.0
    return turkish_exact_match(option, reference)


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


def _parse_single_number_token(token: str) -> float | None:
    """Validate and parse a single numeric token, rejecting malformed separator groupings."""
    sign = ""
    raw = token
    if raw[0] in "+-":
        sign = raw[0]
        raw = raw[1:]

    if _PURE_INT_RE.fullmatch(raw) is not None:
        canonical = raw
    elif _TR_THOUSANDS_RE.fullmatch(raw) is not None:
        canonical = raw.replace(".", "").replace(",", ".")
    elif (
        _EN_MULTI_COMMA_RE.fullmatch(raw) is not None or _EN_COMMA_DOT_RE.fullmatch(raw) is not None
    ):
        canonical = raw.replace(",", "")
    elif _TR_COMMA_DEC_RE.fullmatch(raw) is not None:
        canonical = raw.replace(",", ".")
    elif _DOT_DEC_RE.fullmatch(raw) is not None:
        canonical = raw
    else:
        return None

    try:
        return float(f"{sign}{canonical}")
    except ValueError:
        return None


def parse_turkish_number(text: str) -> float | None:
    """Extract and parse the last valid numeric token from Turkish or English text.

    Uses strict 3-digit grouping so glued/malformed tokens (e.g. `103575.395.879,50`)
    are skipped. Trade-off: `[1-9]\\d{0,2}(?:\\.\\d{3})+` tokens such as `2.125` are parsed
    as Turkish thousands (`2125.0`), whereas comma decimals (`2,125`) and `0.xxx` remain
    fractional (`2.125`, `0.005`).
    """
    for match in reversed(list(_NUMBER_TOKEN_RE.finditer(text.strip()))):
        value = _parse_single_number_token(match.group(0))
        if value is not None:
            return value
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
