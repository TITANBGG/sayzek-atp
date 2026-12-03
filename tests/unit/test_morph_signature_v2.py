"""Signature v2 features (possessor, pronoun, privative, negation count) for ADR-009.

Example sentences are generic and written independently of the D1/D2 dev/test pairs.
"""

import pytest
from scripts.bench_morph_analyzers import (
    LightweightRuleAnalyzer,
    MorphAnalyzerProtocol,
    ZemberekAnalyzer,
    ZeyrekAnalyzer,
    signatures_compatible,
)

CONTRASTS = [
    ("Faturamı ödedim.", "Faturanızı ödedim."),  # possessor P1sg vs P2pl
    ("Belgemi kontrol edin.", "Belgenizi kontrol edin."),
    ("Benim siparişim gecikti.", "Onun siparişi gecikti."),  # pronoun + possessor
    ("Ürün kusursuz geldi.", "Ürün kusurlu geldi."),  # privative -sIz vs -lI
    ("Kapıyı açın.", "Kapıyı açmayın."),  # negative imperative
]
KEEP = [
    ("Faturamı ödedim.", "faturami odedim"),
    ("Kapıyı açın lütfen.", "Lütfen kapıyı açın."),
]


def _check(analyzer: MorphAnalyzerProtocol, *, keep: bool = True) -> None:
    for a, b in CONTRASTS:
        assert not signatures_compatible(analyzer.signature(a), analyzer.signature(b)), (
            f"{analyzer.name} missed {a!r} vs {b!r}"
        )
    if keep:
        for a, b in KEEP:
            assert signatures_compatible(analyzer.signature(a), analyzer.signature(b)), (
                f"{analyzer.name} wrongly rejected {a!r} vs {b!r}"
            )


def test_lightweight_rule_v2_contrasts() -> None:
    _check(LightweightRuleAnalyzer())


def test_negation_count_distinguishes_extra_negated_token() -> None:
    sig = LightweightRuleAnalyzer().signature("Yapmadım, gitmedim.")
    assert sig.negations == 2
    assert sig.negation


@pytest.mark.pilot
def test_zeyrek_v2_contrasts() -> None:
    pytest.importorskip("zeyrek")
    # ASCII-folded input is out of scope for dictionary analyzers without a deasciifier.
    _check(ZeyrekAnalyzer(), keep=False)


@pytest.mark.pilot
def test_zemberek_v2_contrasts() -> None:
    pytest.importorskip("zemberek")
    _check(ZemberekAnalyzer(), keep=False)


def test_lightweight_question_particle_person_and_attached_form() -> None:
    rule = LightweightRuleAnalyzer()
    assert rule.signature("Gelir misiniz").persons == frozenset({"2pl"})
    assert rule.signature("Gelir miyiz").persons == frozenset({"1pl"})
    assert signatures_compatible(rule.signature("Gelir misiniz?"), rule.signature("gelirmisiniz"))
    assert rule.signature("Kargo geldimi").question
    assert not rule.signature("Kodumu unuttum").question
