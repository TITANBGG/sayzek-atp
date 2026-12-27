"""Content rule for the extraction package: the answer states the gold and adds nothing of its own.

Token F1 with a threshold of 80 rejects `15` for `15 iş günü` even when the question asks for the
number of working days. This rule accepts an answer that contains every content word of the gold
and adds nothing from outside the passage. It was written from the train answers and measured on
validation (docs/reports/olcumler/2026-12-23-1.2-altin-kontrolu/README.md §2).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from sayzek.scoring.metrics import _clean_for_em_f1

MAX_WORDS = 20
STEM_LETTERS = 4
MAX_SHORT_SUFFIX = 3
_THOUSANDS_RE = re.compile(r"(?<=\d)[.,](?=\d{3}(?!\d))")
_APOSTROPHE_SUFFIX_RE = re.compile(r"(?<=\w)['\u2019]\w+")
_YEAR_RE = re.compile(r"20\d\d")
_SOFTENED = str.maketrans("bcdğg", "pçtkk")
_ONES = {"iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9}
_TENS = {"on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50, "altmış": 60} | {
    "yetmiş": 70,
    "seksen": 80,
    "doksan": 90,
}
_UNITS = frozenset(
    {"gün", "hafta", "ay", "yıl", "saat", "dakika", "kişi", "adet", "kez", "taksit", "iş"}
)
_MONTHS = frozenset(
    {
        *("ocak", "şubat", "mart", "nisan", "mayıs", "haziran"),
        *("temmuz", "ağustos", "eylül", "ekim", "kasım", "aralık"),
    }
)
_FUNCTION_WORDS = frozenset(
    {
        *("bir", "bu", "o", "da", "de", "ve", "ile", "için", "arası", "arasında"),
        *("durumunda", "halinde", "nedeniyle", "dolayı", "üzere"),
    }
)
# Auxiliary verbs carry no content on their own, unless they are negated (`yapılamadığı`).
_AUXILIARY_RE = re.compile(
    r"(ol|edil|yapıl|kaynaklan)(d[ıiuü]\w*|m[ae]s[ıi]\w*|m[ıiuü]ş\w*|[ae]ca[kğ]\w*|[ae]ce[kğ]\w*"
    r"|[ae]r[ae]k|[ae]n|m[ae])"
)
_NEGATED_RE = re.compile(
    r"\w{2,}(m[ae]d[ıi]|m[ae]m[ıi]ş|m[ae]m[ae]s|m[ae]y[ae]\w|m[ae]z(?!\w{3}))\w*"
)


def _words(text: str) -> list[str]:
    """Split into normalized words; join `2.000`, drop `'da`, write number words as digits."""
    joined = _APOSTROPHE_SUFFIX_RE.sub("", _THOUSANDS_RE.sub("", text))
    raw = _clean_for_em_f1(joined).split()
    words: list[str] = []
    for index, word in enumerate(raw):
        following = raw[index + 1] if index + 1 < len(raw) else ""
        if word in _ONES and index and raw[index - 1] in _TENS:
            words[-1] = str(int(words[-1]) + _ONES[word])
        elif word in _ONES or word in _TENS:
            words.append(str(_ONES.get(word) or _TENS[word]))
        elif word == "bir" and following in _UNITS:
            words.append("1")
        else:
            words.append(word)
    return words


def _is_function_word(word: str) -> bool:
    return word in _FUNCTION_WORDS or _AUXILIARY_RE.fullmatch(word) is not None


def _is_negated(word: str) -> bool:
    return _NEGATED_RE.fullmatch(word) is not None


def _same_word(one: str, other: str) -> bool:
    """Compare two words without their endings; numbers and negation must agree."""
    if one == other:
        return True
    if one.isdigit() or other.isdigit() or _is_negated(one) != _is_negated(other):
        return False
    short, long = sorted((one.translate(_SOFTENED), other.translate(_SOFTENED)), key=len)
    if len(short) < STEM_LETTERS:
        return long.startswith(short) and len(long) - len(short) <= MAX_SHORT_SUFFIX
    return short[:STEM_LETTERS] == long[:STEM_LETTERS]


def _among(word: str, words: Iterable[str]) -> bool:
    return any(_same_word(word, other) for other in words)


def _number_kinds(words: Sequence[str]) -> list[tuple[str, str]]:
    """Return each number with what it counts; all months are one kind."""
    kinds = []
    for index, word in enumerate(words):
        if word.isdigit():
            unit = next((other for other in words[index + 1 :] if not other.isdigit()), "")
            kinds.append((word, "month" if unit in _MONTHS else unit[:STEM_LETTERS]))
    return kinds


def _has_competing_number(given: Sequence[str], wanted: Sequence[str], asked: set[str]) -> bool:
    """Find another value of the same kind next to the gold value: `14 Mart, 21 Mart`."""
    gold = _number_kinds(wanted)
    kinds = {kind for _, kind in gold} | {""}
    return bool(gold) and any(
        number not in {value for value, _ in gold}
        and number not in asked
        and _YEAR_RE.fullmatch(number) is None
        and kind in kinds
        for number, kind in _number_kinds(given)
    )


def _names(text: str) -> set[str]:
    """Capitalized words, which must be complete: `Yıldız` is not `Yıldırım`."""
    return {
        _clean_for_em_f1(word)
        for word in re.findall(r"\w+", _APOSTROPHE_SUFFIX_RE.sub("", text))
        if word[0].isupper()
    }


def content_match(*, passage: str, question: str, gold: str, answer: str) -> bool:
    """Return whether the answer states the gold and nothing that competes with it."""
    given, wanted, asked = _words(answer), _words(gold), _words(question)
    if not given or len(given) > MAX_WORDS:
        return False
    names = _names(gold)
    needed = [w for w in wanted if not _is_function_word(w) and not _among(w, asked)] or wanted
    for word in needed:
        if word not in given if word in names else not _among(word, given):
            return False
    if {"veya", "ya"} & (set(given) - set(wanted)):
        return False
    if _has_competing_number(given, wanted, set(asked)):
        return False
    known = [*wanted, *asked, *_words(passage)]
    return all(_is_function_word(word) or _among(word, known) for word in given)


def split_extraction_prompt(prompt: str) -> tuple[str, str]:
    """Return the passage and the question of an extraction prompt."""
    passage, _, rest = prompt.partition("\nSoru:")
    return passage.removeprefix("Metin:").strip(), rest.split("\n")[0].strip()
