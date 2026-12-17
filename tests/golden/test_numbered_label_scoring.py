"""Golden tests for numbered-option tolerant `label` scoring (`SCORER_VERSION v1.4`).

TR-RouteBench v1_draft3+ lists classification options as `Seçenekler: 1) A  2) B ...`.
Answers that echo the option number (`2) B`, `**2) B**`, `2`) name the option unambiguously
and are scored as that option; a number that disagrees with the label is never accepted.
"""

from __future__ import annotations

import pytest

from sayzek.scoring import SCORER_VERSION, exact_label_score, numbered_options_from_prompt
from sayzek.sim.b0_b1 import RouteItem, score_item

OPTIONS = ["Uygun", "Kısmen Uygun", "Uygun Değil", "Belirsiz"]
PROMPT = (
    "Aşağıdaki denetim notunu sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.\n"
    "Seçenekler: 1) Uygun  2) Kısmen Uygun  3) Uygun Değil  4) Belirsiz\n"
    "Metin: Tutanaklar arşivleniyor."
)


def test_scorer_version_is_v1_4() -> None:
    assert SCORER_VERSION == "v1.4"


def test_numbered_options_from_prompt() -> None:
    assert numbered_options_from_prompt(PROMPT) == OPTIONS


@pytest.mark.parametrize(
    "prompt",
    [
        "Seçenekler: Uygun, Kısmen Uygun veya Belirsiz.\nMetin: x",
        "Metin: seçenek satırı yok",
        "Seçenekler: 1) Uygun  3) Belirsiz\nMetin: sıra bozuk",
    ],
)
def test_numbered_options_absent_or_malformed_gives_empty(prompt: str) -> None:
    assert numbered_options_from_prompt(prompt) == []


@pytest.mark.parametrize(
    ("prediction", "reference", "expected"),
    [
        ("Kısmen Uygun", "Kısmen Uygun", 100.0),
        ("2) Kısmen Uygun", "Kısmen Uygun", 100.0),
        ("**2) Kısmen Uygun**", "Kısmen Uygun", 100.0),
        ("2. Kısmen Uygun", "Kısmen Uygun", 100.0),
        ("2", "Kısmen Uygun", 100.0),
        ("2)", "Kısmen Uygun", 100.0),
        ("1) Uygun", "Kısmen Uygun", 0.0),
        ("1", "Kısmen Uygun", 0.0),
        ("1) Kısmen Uygun", "Kısmen Uygun", 0.0),
        ("5", "Kısmen Uygun", 0.0),
        ("0", "Kısmen Uygun", 0.0),
        ("2) Kısmen Uygun çünkü eksik var", "Kısmen Uygun", 0.0),
        ("Cevap: 2", "Kısmen Uygun", 0.0),
    ],
)
def test_exact_label_score_with_numbered_options(
    prediction: str, reference: str, expected: float
) -> None:
    assert exact_label_score(prediction, reference, options=OPTIONS) == expected


def test_exact_label_score_without_options_is_unchanged() -> None:
    assert exact_label_score("2) Kısmen Uygun", "Kısmen Uygun") == 0.0
    assert exact_label_score("2", "Kısmen Uygun") == 0.0
    assert exact_label_score("  Kısmen uygun ", "Kısmen Uygun") == 100.0


def test_score_item_label_uses_prompt_options() -> None:
    item = RouteItem(
        item_id="cls-1",
        package="classification",
        prompt=PROMPT,
        gold_answer="Kısmen Uygun",
        scorer_type="label",
        template_id="tpl-1",
        source_group_id="grp-1",
    )
    assert score_item(item, "2) Kısmen Uygun") == 100.0
    assert score_item(item, "2") == 100.0
    assert score_item(item, "3) Uygun Değil") == 0.0
