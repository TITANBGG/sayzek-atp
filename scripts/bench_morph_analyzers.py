"""Benchmark Turkish morphological analyzers for ADR-009 (Faz 0.12 RQ2 pilot).

Compares `lightweight_rule`, `zeyrek`, and `zemberek` on raw Turkish text (no stemming)
across hard-negative catch rate, positive preservation rate, init time, and per-pair latency.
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
    return not (sig_a.tenses and sig_b.tenses and sig_a.tenses != sig_b.tenses)


def _fold_ascii(word: str) -> str:
    return word.translate(_FOLD_TR)


def _extract_rule_word_features(raw_word: str, sig_state: dict[str, Any]) -> None:
    """Extract morphological cues from a single Turkish word token (lightweight rule)."""
    w = _fold_ascii(raw_word)
    if raw_word in _NEGATION_WORDS or w in _NEGATION_WORDS:
        sig_state["negation"] = True
        return

    # Question particles (attached or standalone).
    if re.fullmatch(r"m[iu](?:y[iu]m|s[iu]n(?:[iu]z)?|y[iu]z|l[ae]r)?", w):
        sig_state["question"] = True
        if w in {"miyim", "miyum"} or w.startswith(("miy", "muy")):
            sig_state["persons"].add("1sg")
        elif w.startswith(("mis", "mus")):
            sig_state["persons"].add("2sg")
        elif w.startswith(("miyiz", "muyuz")):
            sig_state["persons"].add("1pl")
        return

    # Ability / possibility -(y)Abil
    if re.search(r"(?:abil|ebil)", w):
        sig_state["ability"] = True

    # Negation suffixes on verb stems (heuristic for common imperatives/inflected verbs).
    if (
        re.search(r"(?:m[ae]|m[iu]yor|m[ae]z|m[ae]d[iu]|m[ae]y[ae]c[ae]k|m[ae]m[iu]s)$", w)
        and len(w) >= 4
    ):
        sig_state["negation"] = True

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


class LightweightRuleAnalyzer:
    """Zero-dependency Turkish rule/suffix analyzer (baseline candidate for ADR-009)."""

    name = "lightweight_rule"

    def signature(self, text: str) -> MorphSignature:
        """Extract morphological signature using lightweight Turkish suffix and particle rules."""
        lowered = turkish_casefold(text)
        state: dict[str, Any] = {
            "negation": False,
            "persons": set(),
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
        )


_PERSON_TAGS = frozenset({"A1sg", "A2sg", "A3sg", "A1pl", "A2pl", "A3pl"})
_TENSE_TAGS = frozenset(
    {"Past", "Narr", "Fut", "Prog1", "Prog2", "Aor", "Neces", "Opt", "Cond", "Imp"}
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
        analyses = self._analyzer.analyze(text)
        neg = False
        ability = False
        question = False
        persons: set[str] = set()
        tenses: set[str] = set()

        for word_parses in analyses:
            if not word_parses:
                continue
            parse = _select_zeyrek_parse(word_parses)
            word_lower = turkish_casefold(str(getattr(parse, "word", "")))
            if word_lower in _NEGATION_WORDS:
                neg = True
            morphemes = tuple(str(m) for m in getattr(parse, "morphemes", ()))
            pos = str(getattr(parse, "pos", ""))
            if pos == "Ques" or "Ques" in morphemes:
                question = True
            if "Neg" in morphemes:
                neg = True
            if "Able" in morphemes:
                ability = True
            if pos == "Verb":
                for tag in morphemes:
                    if tag in _PERSON_TAGS and tag != "A3sg":
                        persons.add(tag)
                    if tag in _TENSE_TAGS:
                        tenses.add(tag)

        return MorphSignature(
            negation=neg,
            persons=frozenset(persons),
            tenses=frozenset(tenses),
            ability=ability,
            question=question,
        )


class ZemberekAnalyzer:
    """Python Zemberek morphological analyzer + disambiguator wrapper (ADR-009 candidate)."""

    name = "zemberek"

    def __init__(self) -> None:
        zemberek_mod = importlib.import_module("zemberek")
        self._morphology = zemberek_mod.TurkishMorphology.create_with_defaults()

    def signature(self, text: str) -> MorphSignature:
        """Analyze and disambiguate raw text using Zemberek."""
        analysis = self._morphology.analyze_and_disambiguate(text)
        neg = False
        ability = False
        question = False
        persons: set[str] = set()
        tenses: set[str] = set()

        for best in analysis.best_analysis():
            formatted = str(best.format_string())
            surface = turkish_casefold(str(getattr(best, "surface_form", lambda: "")()))
            if surface in _NEGATION_WORDS:
                neg = True
            if "+Ques" in formatted or "|Ques" in formatted or "Ques+" in formatted:
                question = True
            if "+Neg" in formatted or ":Neg" in formatted:
                neg = True
            if "+Able" in formatted or ":Able" in formatted:
                ability = True
            if ":Verb" in formatted or "+Verb" in formatted:
                for tag in _PERSON_TAGS:
                    if tag != "A3sg" and (
                        f"+{tag}" in formatted or f"|{tag}" in formatted or f":{tag}" in formatted
                    ):
                        persons.add(tag)
                for tag in _TENSE_TAGS:
                    if f"+{tag}" in formatted or f"|{tag}" in formatted or f":{tag}" in formatted:
                        tenses.add(tag)

        return MorphSignature(
            negation=neg,
            persons=frozenset(persons),
            tenses=frozenset(tenses),
            ability=ability,
            question=question,
        )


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
