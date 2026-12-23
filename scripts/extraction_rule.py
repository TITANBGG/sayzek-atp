"""Proposed content rule for the extraction package, measured against the recorded readings.

The official score is token F1 with a threshold of 80. It rejects `15` for `15 iş günü` even when
the question asks for the number of working days. The proposal accepts an answer that contains
every content word of the gold and adds nothing from outside the passage. It was written from the
train answers; `measure` reports train and validation separately. The official scorer is unchanged.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from scripts.gold_scenarios import _load_items, _read_jsonl, load_verdicts

from sayzek.scoring.metrics import _clean_for_em_f1, turkish_token_f1
from sayzek.scoring.oracle import threshold_for_scorer
from sayzek.sim.b0_b1 import RouteItem

logger = logging.getLogger(__name__)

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


def sibling_answers(item_id: str, groups: Mapping[str, str], golds: Mapping[str, str]) -> list[str]:
    """Golds of the other questions on the same passage: realistic wrong answers."""
    return [
        gold
        for other, gold in golds.items()
        if other != item_id and groups[other] == groups[item_id] and gold != golds[item_id]
    ]


def _split_prompt(prompt: str) -> tuple[str, str]:
    passage, _, rest = prompt.partition("\nSoru:")
    return passage.removeprefix("Metin:").strip(), rest.split("\n")[0].strip()


@dataclass
class Tally:
    """Counts of one split and the cases in which the rule and the reading disagree."""

    counts: Counter[str] = field(default_factory=Counter)
    disagreements: dict[str, list[list[str]]] = field(default_factory=lambda: defaultdict(list))


def _matches(item: RouteItem, answer: str) -> tuple[bool, bool]:
    """Return the official decision and the proposed one, which only adds acceptances."""
    passage, question = _split_prompt(item.prompt)
    official = turkish_token_f1(answer, item.gold_answer) >= threshold_for_scorer("em_f1")
    proposed = official or content_match(
        passage=passage, question=question, gold=item.gold_answer, answer=answer
    )
    return official, proposed


def _tally_answers(
    tally: Tally,
    rows: Iterable[Mapping[str, Any]],
    items: Mapping[str, RouteItem],
    verdicts: Mapping[str, Mapping[str, bool]],
) -> None:
    seen: set[tuple[str, str]] = set()
    for row in rows:
        item, answer = items[row["item_id"]], str(row["response_text"] or "")
        key = _clean_for_em_f1(answer)
        official, proposed = _matches(item, answer)
        right = verdicts.get(item.item_id, {}).get(key, official)
        name = f"{'right' if right else 'wrong'}_{'accepted' if proposed else 'rejected'}"
        tally.counts[f"answers_official_{'accepted' if official else 'rejected'}"] += 1
        tally.counts[f"answers_{name}"] += 1
        if official or (item.item_id, key) in seen:
            continue
        seen.add((item.item_id, key))
        tally.counts[f"distinct_below_threshold_{name}"] += 1
        if right != proposed:
            tally.disagreements[name].append([item.item_id, item.gold_answer, answer])


def _tally_siblings(tally: Tally, items: Mapping[str, RouteItem]) -> None:
    groups = {key: item.source_group_id for key, item in items.items()}
    golds = {key: item.gold_answer for key, item in items.items()}
    for item_id, item in items.items():
        for other in sibling_answers(item_id, groups, golds):
            official, proposed = _matches(item, other)
            tally.counts["siblings"] += 1
            tally.counts["siblings_accepted_official"] += official
            tally.counts["siblings_accepted_proposed"] += proposed
            if proposed:
                tally.disagreements["siblings"].append([item_id, item.gold_answer, other])


def measure(args: argparse.Namespace) -> dict[str, Any]:
    wrong = {row["item_id"] for row in _read_jsonl(args.audit) if row["status"] == "wrong"}
    items = {
        key: item
        for key, item in _load_items(args.data).items()
        if item.package == "extraction" and key not in wrong
    }
    verdicts = load_verdicts(args.extraction_verdicts)
    result: dict[str, Any] = {}
    for split in ("train", "validation"):
        rows = [
            r for r in _read_jsonl(args.outputs_dir / f"{split}.jsonl") if r["item_id"] in items
        ]
        tally = Tally()
        _tally_answers(tally, rows, items, verdicts)
        _tally_siblings(tally, {row["item_id"]: items[row["item_id"]] for row in rows})
        result[split] = {
            "counts": dict(sorted(tally.counts.items())),
            "disagreements": dict(tally.disagreements),
        }
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--extraction-verdicts", type=Path, required=True)
    parser.add_argument("--outputs-dir", type=Path, required=True, help="Released answers")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    result = measure(args)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for split, part in result.items():
        logger.info("%s %s", split, part["counts"])
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
