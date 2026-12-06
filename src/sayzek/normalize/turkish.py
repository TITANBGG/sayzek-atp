"""Turkish text normalizer with protected spans and ablation-only deasciifier/stemmer."""

import json
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

NORMALIZER_VERSION = "v1.1"

_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```")
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_URL_RE = re.compile(r"https?://[^\s<>\"'`]+")
_DATE_RE = re.compile(r"\b(?:\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[./]\d{2}[./]\d{4})\b")
_CURRENCY_RE = re.compile(
    r"(?:[₺$€]\s*-?\d+(?:[.,]\d+)*"
    r"|-?\d+(?:[.,]\d+)*\s*(?:TL|USD|EUR|TRY|[₺$€])(?=\b|\s|$|[.,;:!?)\]}]))",
    re.IGNORECASE,
)
_NUMBER_RE = re.compile(r"(?<!\w)[+-]?%?\d+(?:[.,]\d+)*%?(?!\w)")
_WHITESPACE_RE = re.compile(r"\s+")

_PUNCTUATION_TABLE = str.maketrans(
    {
        "“": '"',
        "”": '"',
        "„": '"',
        "‘": "'",
        "’": "'",
        "—": "-",
        "–": "-",
        "\u00a0": " ",
    }
)


@dataclass(frozen=True)
class NormalizeOptions:
    """Configuration options for Turkish normalization.

    Deasciification and stemming are strictly disabled by default and reserved
    for ablation runs only (ADR-009).
    """

    lowercase: bool = True
    collapse_whitespace: bool = True
    normalize_punctuation: bool = True
    deasciify: bool = False
    stem: bool = False
    deasciifier: Callable[[str], str] | None = None
    stemmer: Callable[[str], str] | None = None

    def __post_init__(self) -> None:
        if self.deasciify and self.deasciifier is None:
            msg = "NormalizeOptions(deasciify=True) requires a `deasciifier` callable"
            raise ValueError(msg)
        if self.stem and self.stemmer is None:
            msg = "NormalizeOptions(stem=True) requires a `stemmer` callable"
            raise ValueError(msg)


def turkish_casefold(text: str) -> str:
    """Lowercase text according to Turkish `İ->i` and `I->ı` rules in NFC form."""
    nfc = unicodedata.normalize("NFC", text)
    mapped = nfc.replace("İ", "i").replace("I", "ı").lower()
    return unicodedata.normalize("NFC", mapped.replace("i\u0307", "i"))


def _trim_url_span(text: str, start: int, end: int) -> int:
    """Trim trailing sentence punctuation and unmatched closing brackets from URLs."""
    while end > start:
        ch = text[end - 1]
        is_trailing_punct = ch in ".,;:!?"
        is_unmatched_paren = ch == ")" and text[start:end].count(")") > text[start:end].count("(")
        is_unmatched_bracket = ch == "]" and text[start:end].count("]") > text[start:end].count("[")
        if is_trailing_punct or is_unmatched_paren or is_unmatched_bracket:
            end -= 1
        else:
            break
    return end


def _overlaps(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    """Return True if `[start, end)` overlaps any existing span."""
    return any(not (end <= s_start or start >= s_end) for s_start, s_end in spans)


def _extract_json_spans(text: str, existing: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Find valid JSON object/array spans not overlapping existing spans."""
    decoder = json.JSONDecoder()
    found: list[tuple[int, int]] = []
    idx = 0
    length = len(text)
    while idx < length:
        ch = text[idx]
        if ch in "{[" and not _overlaps(existing, idx, idx + 1):
            try:
                value, end = decoder.raw_decode(text, idx)
            except json.JSONDecodeError:
                idx += 1
                continue
            if isinstance(value, (dict, list)) and not _overlaps(existing, idx, end):
                found.append((idx, end))
                existing.append((idx, end))
                idx = end
                continue
        idx += 1
    return found


def _collect_protected_spans(text: str) -> list[tuple[int, int, bool]]:
    """Collect sorted, non-overlapping protected spans `(start, end, is_currency)`."""
    spans: list[tuple[int, int]] = []
    tagged: list[tuple[int, int, bool]] = []

    def add_regex_spans(
        pattern: re.Pattern[str], *, is_url: bool = False, is_currency: bool = False
    ) -> None:
        for match in pattern.finditer(text):
            start, end = match.start(), match.end()
            if is_url:
                end = _trim_url_span(text, start, end)
            if end > start and not _overlaps(spans, start, end):
                spans.append((start, end))
                tagged.append((start, end, is_currency))

    add_regex_spans(_FENCED_CODE_RE)
    add_regex_spans(_INLINE_CODE_RE)
    for j_start, j_end in _extract_json_spans(text, spans):
        tagged.append((j_start, j_end, False))
    add_regex_spans(_URL_RE, is_url=True)
    add_regex_spans(_DATE_RE)
    add_regex_spans(_CURRENCY_RE, is_currency=True)
    add_regex_spans(_NUMBER_RE)

    tagged.sort(key=lambda item: item[0])
    return tagged


def _pick_sentinel(text: str) -> tuple[str, str]:
    """Choose private-use delimiters guaranteed absent from `text`."""
    code = 0xE000
    while chr(code) in text:
        code += 1
    open_ch = chr(code)
    code += 1
    while chr(code) in text:
        code += 1
    close_ch = chr(code)
    return f"{open_ch}SZPH", close_ch


def _normalize_unprotected(segment: str, opts: NormalizeOptions) -> str:
    """Normalize an unprotected prose segment according to `opts`."""
    result = unicodedata.normalize("NFC", segment)
    if opts.normalize_punctuation:
        result = result.replace("…", "...").translate(_PUNCTUATION_TABLE)
    if opts.lowercase:
        result = turkish_casefold(result)
    if opts.deasciify and opts.deasciifier is not None:
        result = opts.deasciifier(result)
    if opts.stem and opts.stemmer is not None:
        result = opts.stemmer(result)
    return result


def normalize_turkish(text: str, options: NormalizeOptions | None = None) -> str:
    """Normalize Turkish text while preserving numbers, dates, currency, URLs, code, and JSON."""
    opts = options or NormalizeOptions()
    if not text:
        return ""

    spans = _collect_protected_spans(text)
    prefix, suffix = _pick_sentinel(text)
    placeholders: list[tuple[str, str]] = []
    out_parts: list[str] = []
    cursor = 0

    for idx, (start, end, is_currency) in enumerate(spans):
        if start > cursor:
            out_parts.append(_normalize_unprotected(text[cursor:start], opts))
        token = f"{prefix}{idx}{suffix}"
        span_text = text[start:end]
        if is_currency and opts.lowercase:
            span_text = turkish_casefold(span_text)
        placeholders.append((token, span_text))
        out_parts.append(token)
        cursor = end

    if cursor < len(text):
        out_parts.append(_normalize_unprotected(text[cursor:], opts))

    combined = "".join(out_parts)
    if opts.collapse_whitespace:
        combined = _WHITESPACE_RE.sub(" ", combined).strip()

    for token, original in placeholders:
        combined = combined.replace(token, original, 1)

    return combined
