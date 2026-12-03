"""Benchmark Turkish morphological analyzers for ADR-009 (Faz 0.12 RQ2 pilot).

Compares `lightweight_rule`, `zeyrek`, and `zemberek` on raw Turkish text (no stemming)
across hard-negative catch rate, positive preservation rate, init time, and per-pair latency.

Signature v2 (Faz 0.12 dev tuning, 2026-12-03) adds possessor, pronoun-case, privative
(-sIz) and negation-count features. Third person singular is ignored everywhere, as before.
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import math
import re
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from sayzek.normalize.turkish import turkish_casefold

if TYPE_CHECKING:
    from scripts.build_cache_pilot import CachePair

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[a-zçğıöşü]+")
_QUESTION_PARTICLE_RE = re.compile(
    r"\b(?:mi|mı|mu|mü|misin|mısın|musun|müsün|miyim|mıyım|muyum|müyüm)\b"
)
_NEGATION_WORDS = frozenset({"değil", "degil", "yok", "hayır", "hayir", "sakın", "sakin"})

SIGNATURE_VERSION = "v2"

# Closed-class personal pronouns (ASCII-folded) -> (role, person); 3sg is omitted on purpose.
_PRONOUNS: dict[str, tuple[str, str]] = {}
for _stem, _person in (("ben", "1sg"), ("sen", "2sg"), ("biz", "1pl"), ("siz", "2pl")):
    _PRONOUNS[_stem] = ("nom", _person)
for _word, _person in (
    ("bana", "1sg"),
    ("beni", "1sg"),
    ("bende", "1sg"),
    ("benden", "1sg"),
    ("sana", "2sg"),
    ("seni", "2sg"),
    ("sende", "2sg"),
    ("senden", "2sg"),
    ("bize", "1pl"),
    ("bizi", "1pl"),
    ("bizde", "1pl"),
    ("bizden", "1pl"),
    ("size", "2pl"),
    ("sizi", "2pl"),
    ("sizde", "2pl"),
    ("sizden", "2pl"),
    ("onlara", "3pl"),
    ("onlari", "3pl"),
    ("onlarda", "3pl"),
    ("onlardan", "3pl"),
):
    _PRONOUNS[_word] = ("obj", _person)
_PRONOUNS.update({"senin": ("gen", "2sg"), "sizin": ("gen", "2pl"), "bizim": ("gen", "1pl")})
_PRONOUNS.update({"benim": ("gen", "1sg"), "onlar": ("nom", "3pl"), "onlarin": ("gen", "3pl")})

_CASE_TAIL = r"(?:[iu]|[iu]n|[ae]|y[ae]|d[ae]|t[ae]|d[ae]n|t[ae]n)?"
_POSS_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("2pl", re.compile(rf"n[iu]z{_CASE_TAIL}$")),
    ("1pl", re.compile(rf"m[iu]z{_CASE_TAIL}$")),
    ("1sg", re.compile(rf"[aeiou]m{_CASE_TAIL}$")),
)
_NEG_IMPERATIVE_RE = re.compile(r"m[ae](?:y[iu]n(?:[iu]z)?|y[ae]l[iu]m|s[iu]n|s[iu]nl[ae]r)$")
_PRIVATIVE_RE = re.compile(r"s[iu]z(?:l[ae]r)?$")
_Q_PARTICLE_RE = re.compile(r"m[iu](?:y[iu]m|s[iu]n(?:[iu]z)?|y[iu]z|l[ae]r)?")
_Q_PARTICLE_PERSON = {"yim": "1sg", "sin": "2sg", "yiz": "1pl", "siniz": "2pl"}
_ATTACHED_Q_RE = re.compile(
    r"(.+?(?:[aeiou]r|[iu]yor|[ae]c[ae]k|d[iu]))(m[iu](?:y[iu]m|s[iu]n(?:[iu]z)?|y[iu]z)?)"
)
# Negative -mA followed by tense/mood and a person suffix (e.g. yapmadım, gitmiyoruz).
_NEG_INFLECTED_RE = re.compile(
    r"m(?:[ae]d[iu](?:m|n|k|n[iu]z|l[ae]r)"
    r"|[iu]yor(?:[iu]m|s[iu]n|[iu]z|s[iu]n[iu]z|l[ae]r)"
    r"|[ae]z(?:s[iu]n|l[ae]r|s[iu]n[iu]z)"
    r"|[ae]y[iu]z"
    r"|[ae]y[ae]c[ae](?:g[iu]m|ks[iu]n|g[iu]z|ks[iu]n[iu]z|kl[ae]r)"
    r"|[ae]m[iu]s(?:[iu]m|s[iu]n|[iu]z|s[iu]n[iu]z|l[ae]r)"
    r"|[ae]m[ae]l[iu](?:y[iu]m|s[iu]n|y[iu]z|s[iu]n[iu]z|l[ae]r)?)$"
)

# Ascii/diacritic folding map for matching suffixes in mixed ASCII/Turkish pilot pairs.
_FOLD_TR = str.maketrans("çğıöşü", "cgiosu")


@dataclass(frozen=True)
class MorphSignature:
    """Morphological signature extracted from raw Turkish query text."""

    negation: bool
    persons: frozenset[str]
    tenses: frozenset[str]
    ability: bool
    question: bool
    negations: int = 0
    possessors: frozenset[str] = frozenset()
    objects: frozenset[str] = frozenset()
    privatives: int = 0


class MorphAnalyzerProtocol(Protocol):
    """Common interface for ADR-009 candidate analyzers."""

    name: str

    def signature(self, text: str) -> MorphSignature:
        """Extract morphological signature from raw query text."""
        ...


def signatures_compatible(sig_a: MorphSignature, sig_b: MorphSignature) -> bool:
    """Return True if two queries share compatible morphological intent."""
    if sig_a.negation != sig_b.negation:
        return False
    if sig_a.ability != sig_b.ability:
        return False
    if sig_a.question != sig_b.question:
        return False
    if sig_a.persons != sig_b.persons:
        return False
    if sig_a.negations != sig_b.negations or sig_a.privatives != sig_b.privatives:
        return False
    if sig_a.possessors != sig_b.possessors or sig_a.objects != sig_b.objects:
        return False
    return not (sig_a.tenses and sig_b.tenses and sig_a.tenses != sig_b.tenses)


def _fold_ascii(word: str) -> str:
    return word.translate(_FOLD_TR)


def _extract_rule_word_features(raw_word: str, sig_state: dict[str, Any]) -> None:
    """Extract morphological cues from a single Turkish word token (lightweight rule)."""
    w = _fold_ascii(raw_word)
    if raw_word in _NEGATION_WORDS or w in _NEGATION_WORDS:
        sig_state["negation"] = True
        sig_state["negations"] += 1
        return

    pronoun = _PRONOUNS.get(w)
    if pronoun is not None:
        role, person = pronoun
        target = {"nom": "persons", "gen": "possessors", "obj": "objects"}[role]
        sig_state[target].add(person)
        return

    # Question particles (standalone).
    if _Q_PARTICLE_RE.fullmatch(w):
        sig_state["question"] = True
        q_person = _Q_PARTICLE_PERSON.get(w[2:].replace("u", "i"))
        if q_person is not None:
            sig_state["persons"].add(q_person)
        return

    # Question particle written attached to a finite verb (e.g. "yaparmisiniz").
    attached = _ATTACHED_Q_RE.fullmatch(w)
    if attached is not None and len(attached.group(1)) >= 5:
        _extract_rule_word_features(attached.group(1), sig_state)
        _extract_rule_word_features(attached.group(2), sig_state)
        return

    # Ability / possibility -(y)Abil
    if re.search(r"(?:abil|ebil)", w):
        sig_state["ability"] = True

    # Negation suffixes on verb stems (heuristic for common imperatives/inflected verbs).
    if (
        re.search(r"(?:m[ae]|m[iu]yor|m[ae]z|m[ae]d[iu]|m[ae]y[ae]c[ae]k|m[ae]m[iu]s)$", w)
        and len(w) >= 4
    ) or ((_NEG_IMPERATIVE_RE.search(w) or _NEG_INFLECTED_RE.search(w)) and len(w) >= 5):
        sig_state["negation"] = True
        sig_state["negations"] += 1

    if _PRIVATIVE_RE.search(w) and len(w) >= 5:
        sig_state["privatives"] += 1

    tenses_before = len(sig_state["tenses"])

    # Tense / mood markers (check multi-char markers before single-letter aorist).
    if re.search(r"(?:[ae]c[ae][kg]|[ae]c[ae]g[iu]m|[ae]c[ae]ks[iu]n)", w):
        sig_state["tenses"].add("Fut")
    elif re.search(r"(?:[iu]yor)", w):
        sig_state["tenses"].add("Prog")
    elif re.search(r"(?:m[ae]l[iu])", w):
        sig_state["tenses"].add("Neces")
    elif re.search(r"(?:m[iu]s)$", w):
        sig_state["tenses"].add("Narr")
    elif re.search(r"(?:d[iu]|t[iu])(?:m|n|k|n[iu]z|l[ae]r)?$", w) and not w.endswith(
        ("nti", "ntu")
    ):
        sig_state["tenses"].add("Past")
    elif re.search(r"(?:[ae]r|[iu]r|z)$", w) and len(w) >= 4:
        sig_state["tenses"].add("Aor")

    # Person markers on verbs (1sg, 2sg, 1pl, 2pl).
    if re.search(r"(?:d[iu]m|t[iu]m|y[iu]m|[ae]c[ae]g[iu]m|[iu]yorum|m[iu]s[iu]m|[ae]r[iu]m)$", w):
        sig_state["persons"].add("1sg")
    elif re.search(
        r"(?:d[iu]n|t[iu]n|s[iu]n|[ae]c[ae]ks[iu]n|[iu]yorsun|m[iu]ss[iu]n|[ae]rs[iu]n)$",
        w,
    ):
        sig_state["persons"].add("2sg")
    elif re.search(r"(?:d[iu]k|t[iu]k|y[iu]z|[ae]l[iu]m|[iu]yoruz)$", w):
        sig_state["persons"].add("1pl")
    elif re.search(r"(?:d[iu]n[iu]z|t[iu]n[iu]z|s[iu]n[iu]z|[iu]yorsunuz)$", w):
        sig_state["persons"].add("2pl")
    elif len(sig_state["tenses"]) == tenses_before and len(w) >= 4:
        # Nominal possessive suffixes, only on tokens without a finite-verb marker.
        for person, pattern in _POSS_RULES:
            if pattern.search(w):
                sig_state["possessors"].add(person)
                break


class LightweightRuleAnalyzer:
    """Zero-dependency Turkish rule/suffix analyzer (baseline candidate for ADR-009)."""

    name = "lightweight_rule"

    def signature(self, text: str) -> MorphSignature:
        """Extract morphological signature using lightweight Turkish suffix and particle rules."""
        lowered = turkish_casefold(text)
        state: dict[str, Any] = {
            "negation": False,
            "negations": 0,
            "persons": set(),
            "possessors": set(),
            "objects": set(),
            "privatives": 0,
            "tenses": set(),
            "ability": False,
            "question": bool(_QUESTION_PARTICLE_RE.search(lowered)),
        }
        for word in _WORD_RE.findall(lowered):
            _extract_rule_word_features(word, state)
        return MorphSignature(
            negation=bool(state["negation"]),
            persons=frozenset(state["persons"]),
            tenses=frozenset(state["tenses"]),
            ability=bool(state["ability"]),
            question=bool(state["question"]),
            negations=int(state["negations"]),
            possessors=frozenset(state["possessors"]),
            objects=frozenset(state["objects"]),
            privatives=int(state["privatives"]),
        )


_PERSON_TAGS = frozenset({"A1sg", "A2sg", "A3sg", "A1pl", "A2pl", "A3pl"})
_TENSE_TAGS = frozenset(
    {"Past", "Narr", "Fut", "Prog1", "Prog2", "Aor", "Neces", "Opt", "Cond", "Imp"}
)
_POSS_TAGS = frozenset({"P1sg", "P2sg", "P1pl", "P2pl", "P3pl"})
_OBLIQUE_CASES = frozenset({"Acc", "Dat", "Loc", "Abl", "Ins", "Equ"})


def _pronoun_role(tags: Sequence[str]) -> str:
    """Map a pronoun's case tags to `nom` / `gen` / `obj`."""
    if "Gen" in tags:
        return "gen"
    if any(tag in _OBLIQUE_CASES for tag in tags):
        return "obj"
    return "nom"


class _TagAccumulator:
    """Collect signature v2 features from per-token morpheme tag lists."""

    def __init__(self) -> None:
        self.negations = 0
        self.privatives = 0
        self.ability = False
        self.question = False
        self.persons: set[str] = set()
        self.tenses: set[str] = set()
        self.possessors: set[str] = set()
        self.objects: set[str] = set()

    def add(self, pos: str, tags: Sequence[str], surface: str) -> None:
        if surface in _NEGATION_WORDS or "Neg" in tags:
            self.negations += 1
        if pos == "Ques" or "Ques" in tags:
            self.question = True
        if "Able" in tags:
            self.ability = True
        if "Without" in tags:
            self.privatives += 1
        self.possessors.update(tag for tag in tags if tag in _POSS_TAGS)
        if pos == "Pron":
            persons = [t for t in tags if t in _PERSON_TAGS and t != "A3sg"]
            role = _pronoun_role(tags)
            target = {"nom": self.persons, "gen": self.possessors, "obj": self.objects}[role]
            target.update(f"pron:{p}" if role == "nom" else p for p in persons)
        if pos == "Verb" or "Verb" in tags:
            for tag in tags:
                if tag in _PERSON_TAGS and tag != "A3sg":
                    self.persons.add(tag)
                if tag in _TENSE_TAGS:
                    self.tenses.add(tag)

    def signature(self) -> MorphSignature:
        persons = {p.removeprefix("pron:") for p in self.persons}
        return MorphSignature(
            negation=self.negations > 0,
            persons=frozenset(persons),
            tenses=frozenset(self.tenses),
            ability=self.ability,
            question=self.question,
            negations=self.negations,
            possessors=frozenset(self.possessors),
            objects=frozenset(self.objects),
            privatives=self.privatives,
        )


def _select_zeyrek_parse(word_parses: Sequence[Any]) -> Any:
    """Deterministically select the most informative Zeyrek parse for a token.

    Prefers explicit question-particle parses (`Ques`), then finite/negated/ability
    `Verb` parses over homographic nominal parses, falling back to `word_parses[0]`.
    """
    for parse in word_parses:
        morphemes = tuple(str(m) for m in getattr(parse, "morphemes", ()))
        pos = str(getattr(parse, "pos", ""))
        if pos == "Ques" or "Ques" in morphemes:
            return parse

    for parse in word_parses:
        if str(getattr(parse, "pos", "")) == "Pron":
            return parse

    finite_cues = _TENSE_TAGS | (_PERSON_TAGS - {"A3sg"}) | frozenset({"Neg", "Able"})
    for parse in word_parses:
        if str(getattr(parse, "pos", "")) != "Verb":
            continue
        morphemes = tuple(str(m) for m in getattr(parse, "morphemes", ()))
        if any(tag in finite_cues for tag in morphemes):
            return parse

    return word_parses[0]


class ZeyrekAnalyzer:
    """Pure-Python Zeyrek morphological analyzer wrapper (ADR-009 candidate)."""

    name = "zeyrek"

    def __init__(self) -> None:
        zeyrek_mod = importlib.import_module("zeyrek")
        self._analyzer = zeyrek_mod.MorphAnalyzer()

    def signature(self, text: str) -> MorphSignature:
        """Analyze raw text with Zeyrek and extract morpheme tags across parses."""
        acc = _TagAccumulator()
        for word_parses in self._analyzer.analyze(text):
            if not word_parses:
                continue
            parse = _select_zeyrek_parse(word_parses)
            morphemes = tuple(str(m) for m in getattr(parse, "morphemes", ()))
            pos = str(getattr(parse, "pos", ""))
            # Zeyrek lists derivational morphemes too; only a final Verb POS counts as verbal.
            tags = morphemes if pos == "Verb" else tuple(m for m in morphemes if m != "Verb")
            acc.add(pos, tags, turkish_casefold(str(getattr(parse, "word", ""))))
        return acc.signature()


_ZEMBEREK_TAG_RE = re.compile(r"(?<=[:+|→])([A-Z][A-Za-z0-9]*)")


class ZemberekAnalyzer:
    """Python Zemberek morphological analyzer + disambiguator wrapper (ADR-009 candidate)."""

    name = "zemberek"

    def __init__(self) -> None:
        zemberek_mod = importlib.import_module("zemberek")
        self._morphology = zemberek_mod.TurkishMorphology.create_with_defaults()

    def signature(self, text: str) -> MorphSignature:
        """Analyze and disambiguate raw text using Zemberek."""
        analysis = self._morphology.analyze_and_disambiguate(text)
        acc = _TagAccumulator()
        for best in analysis.best_analysis():
            formatted = str(best.format_string())
            surface = turkish_casefold(str(getattr(best, "surface_form", lambda: "")()))
            tags = _ZEMBEREK_TAG_RE.findall(formatted)
            pos = "Pron" if ":Pron" in formatted.split("]", 1)[0] else ""
            if not pos and (":Verb" in formatted or "+Verb" in formatted):
                pos = "Verb"
            acc.add(pos, tags, surface)
        return acc.signature()


def wilson_ci(successes: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Return 95% Wilson score confidence interval percentages `(low_pct, high_pct)`."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half_width = (z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)
    low = max(0.0, (center - half_width) * 100.0)
    high = min(100.0, (center + half_width) * 100.0)
    return (round(low, 1), round(high, 1))


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    if len(ordered) == 1:
        return ordered[0]
    pos = (pct / 100.0) * (len(ordered) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def _build_analyzer(name: str) -> tuple[MorphAnalyzerProtocol, float]:
    """Instantiate an analyzer and return `(instance, init_ms)`."""
    t0 = time.perf_counter()
    if name == "lightweight_rule":
        instance: MorphAnalyzerProtocol = LightweightRuleAnalyzer()
    elif name == "zeyrek":
        instance = ZeyrekAnalyzer()
    elif name == "zemberek":
        instance = ZemberekAnalyzer()
    else:
        msg = f"Unknown analyzer {name!r}"
        raise ValueError(msg)
    init_ms = (time.perf_counter() - t0) * 1000.0
    return instance, init_ms


def benchmark_analyzer(
    name: str,
    pairs: Sequence[CachePair],
    *,
    warmup: int = 1,
    repeats: int = 3,
    clock: Callable[[], float] = time.perf_counter,
) -> dict[str, Any]:
    """Measure init time, per-pair latency, and category accuracy on `pairs`."""
    try:
        analyzer, init_ms = _build_analyzer(name)
    except Exception as exc:
        logger.warning("Analyzer %s unavailable/failed init: %s", name, exc)
        return {"analyzer": name, "status": "error", "error": str(exc)}

    for _ in range(warmup):
        for pair in pairs[: min(5, len(pairs))]:
            signatures_compatible(
                analyzer.signature(pair.query_a), analyzer.signature(pair.query_b)
            )

    latencies_ms: list[float] = []
    for _ in range(repeats):
        for pair in pairs:
            t0 = clock()
            signatures_compatible(
                analyzer.signature(pair.query_a), analyzer.signature(pair.query_b)
            )
            latencies_ms.append(max(0.0, (clock() - t0) * 1000.0))

    cat_correct: dict[str, int] = defaultdict(int)
    cat_total: dict[str, int] = defaultdict(int)
    neg_caught = 0
    neg_total = 0
    pos_kept = 0
    pos_total = 0

    for pair in pairs:
        compatible = signatures_compatible(
            analyzer.signature(pair.query_a),
            analyzer.signature(pair.query_b),
        )
        cat_total[pair.category] += 1
        if pair.label == "hard_negative":
            neg_total += 1
            if not compatible:
                neg_caught += 1
                cat_correct[pair.category] += 1
        else:
            pos_total += 1
            if compatible:
                pos_kept += 1
                cat_correct[pair.category] += 1

    per_category: dict[str, dict[str, Any]] = {}
    for cat in sorted(cat_total):
        ci_lo, ci_hi = wilson_ci(cat_correct[cat], cat_total[cat])
        per_category[cat] = {
            "correct": cat_correct[cat],
            "total": cat_total[cat],
            "rate_pct": round(100.0 * cat_correct[cat] / cat_total[cat], 1),
            "ci95_low_pct": ci_lo,
            "ci95_high_pct": ci_hi,
        }

    neg_ci_lo, neg_ci_hi = wilson_ci(neg_caught, neg_total)
    pos_rejected = pos_total - pos_kept
    pos_ci_lo, pos_ci_hi = wilson_ci(pos_rejected, pos_total)

    return {
        "analyzer": name,
        "status": "ok",
        "init_ms": round(init_ms, 2),
        "mean_ms": round(sum(latencies_ms) / len(latencies_ms), 4),
        "p50_ms": round(_percentile(latencies_ms, 50.0), 4),
        "p95_ms": round(_percentile(latencies_ms, 95.0), 4),
        "hard_negative_caught": neg_caught,
        "hard_negative_total": neg_total,
        "hard_negative_catch_pct": round(100.0 * neg_caught / neg_total, 1) if neg_total else 0.0,
        "hard_negative_ci95_low_pct": neg_ci_lo,
        "hard_negative_ci95_high_pct": neg_ci_hi,
        "positive_kept": pos_kept,
        "positive_total": pos_total,
        "positive_false_reject_pct": (
            round(100.0 * pos_rejected / pos_total, 1) if pos_total else 0.0
        ),
        "positive_false_reject_ci95_low_pct": pos_ci_lo,
        "positive_false_reject_ci95_high_pct": pos_ci_hi,
        "per_category": per_category,
    }


def load_cache_pairs(path: Path) -> list[CachePair]:
    """Load and validate CachePair JSONL lines."""
    repo_root = str(Path(__file__).resolve().parents[1])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    from scripts.build_cache_pilot import CachePair as cache_pair_cls

    pairs: list[CachePair] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped:
                pairs.append(cache_pair_cls.model_validate_json(stripped))
    return pairs


def render_markdown(results: list[dict[str, Any]]) -> str:
    """Render Markdown comparison table for ADR-009."""
    lines = [
        "# Faz 0.12 · RQ2 Öncül Pilotu ve ADR-009 Analizör Karşılaştırması",
        "",
        "| Analizör | Durum | Init (ms) | Ort (ms/çift) | P50 (ms) | P95 (ms) | "
        "Sert Negatif Yakalama | Pozitif Yanlış Red |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in results:
        if r["status"] != "ok":
            lines.append(f"| `{r['analyzer']}` | error (`{r['error']}`) | - | - | - | - | - | - |")
            continue
        neg_cell = (
            f"{r['hard_negative_caught']}/{r['hard_negative_total']} "
            f"({r['hard_negative_catch_pct']:.1f}%, "
            f"%95 GA [{r['hard_negative_ci95_low_pct']:.1f}, "
            f"{r['hard_negative_ci95_high_pct']:.1f}])"
        )
        pos_rej = r["positive_total"] - r["positive_kept"]
        pos_cell = (
            f"{pos_rej}/{r['positive_total']} "
            f"({r['positive_false_reject_pct']:.1f}%, "
            f"%95 GA [{r['positive_false_reject_ci95_low_pct']:.1f}, "
            f"{r['positive_false_reject_ci95_high_pct']:.1f}])"
        )
        lines.append(
            f"| `{r['analyzer']}` | ok | {r['init_ms']:.2f} | {r['mean_ms']:.4f} | "
            f"{r['p50_ms']:.4f} | {r['p95_ms']:.4f} | {neg_cell} | {pos_cell} |"
        )

    ok_results = [r for r in results if r["status"] == "ok"]
    if ok_results:
        cats = sorted(ok_results[0]["per_category"].keys())
        lines += [
            "",
            "## Kategori Bazında Doğruluk (%95 Wilson Güven Aralığı)",
            "",
            "| Kategori | " + " | ".join(f"`{r['analyzer']}`" for r in ok_results) + " |",
            "| :--- | " + " | ".join("---:" for _ in ok_results) + " |",
        ]
        for cat in cats:
            cells = [
                f"{r['per_category'][cat]['correct']}/{r['per_category'][cat]['total']} "
                f"({r['per_category'][cat]['rate_pct']:.1f}%, "
                f"[{r['per_category'][cat]['ci95_low_pct']:.1f}, "
                f"{r['per_category'][cat]['ci95_high_pct']:.1f}])"
                for r in ok_results
            ]
            lines.append(f"| `{cat}` | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint writing `morph_benchmark.{json,md}`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(
        description="Benchmark Turkish morphology analyzers (ADR-009)."
    )
    parser.add_argument("--data", type=Path, default=Path("data/pilot/cache_pilot.jsonl"))
    parser.add_argument(
        "--analyzers",
        nargs="+",
        default=["lightweight_rule", "zeyrek", "zemberek"],
    )
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--out-dir", type=Path, default=Path("runs/morph-pilot"))
    args = parser.parse_args(argv)

    pairs = load_cache_pairs(args.data)
    results = [
        benchmark_analyzer(name, pairs, warmup=args.warmup, repeats=args.repeats)
        for name in args.analyzers
    ]

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "morph_benchmark.json"
    md_path = args.out_dir / "morph_benchmark.md"
    json_path.write_text(
        json.dumps({"results": results}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    md_path.write_text(render_markdown(results), encoding="utf-8")
    logger.info("Morphology benchmark written to %s", args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
