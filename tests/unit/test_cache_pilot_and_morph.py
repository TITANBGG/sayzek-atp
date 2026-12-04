"""Unit tests for the Faz 0.12 RQ2 morphology pilot dataset and ADR-009 benchmark."""

import json
from collections import Counter
from pathlib import Path

import pytest
from scripts.bench_morph_analyzers import (
    LightweightRuleAnalyzer,
    ZemberekAnalyzer,
    ZeyrekAnalyzer,
    signatures_compatible,
)
from scripts.bench_morph_analyzers import main as bench_main
from scripts.build_cache_pilot import build_cache_pilot_pairs, render_jsonl

from sayzek.stats import wilson_ci

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_cache_pilot_freshness_and_category_counts() -> None:
    """data/pilot/cache_pilot.jsonl matches generator output and satisfies schema & counts."""
    pilot_path = REPO_ROOT / "data" / "pilot" / "cache_pilot.jsonl"
    assert pilot_path.exists()

    pairs = build_cache_pilot_pairs()
    expected_text = render_jsonl(pairs)
    assert pilot_path.read_text(encoding="utf-8") == expected_text

    assert len(pairs) == 60
    pair_ids = [p.pair_id for p in pairs]
    assert len(set(pair_ids)) == 60

    labels = Counter(p.label for p in pairs)
    assert labels == {"positive": 20, "hard_negative": 40}

    cats = Counter(p.category for p in pairs)
    assert cats == {
        "paraphrase": 15,
        "ascii_mixed": 5,
        "negation": 8,
        "person": 8,
        "tense_mood": 8,
        "ability_permission": 8,
        "question": 8,
    }
    for pair in pairs:
        assert pair.template_id
        assert pair.source_group_id


def test_lightweight_rule_analyzer_catches_hard_negatives_and_allows_positives() -> None:
    """LightweightRuleAnalyzer separates key Turkish morphological contrasts."""
    analyzer = LightweightRuleAnalyzer()

    # Positive paraphrase -> compatible
    assert signatures_compatible(
        analyzer.signature("Toplantı saat kaçta başlıyor?"),
        analyzer.signature("Toplantı kaçta?"),
    )

    # Hard negatives across all 5 categories -> incompatible
    neg_pairs = [
        ("Dosyayı sil", "Dosyayı silme"),
        ("Raporu gönderdim mi?", "Raporu gönderdin mi?"),
        ("Sevkiyat geldi mi?", "Sevkiyat gelecek mi?"),
        ("Kapıyı açar mısın?", "Kapıyı açabilir miyim?"),
        ("Onay çıktı", "Onay çıktı mı?"),
    ]
    for q_a, q_b in neg_pairs:
        sig_a = analyzer.signature(q_a)
        sig_b = analyzer.signature(q_b)
        assert not signatures_compatible(sig_a, sig_b), f"Expected reject for {q_a!r} vs {q_b!r}"


def test_bench_morph_analyzers_cli_without_optional_deps(tmp_path: Path) -> None:
    """Benchmark CLI runs lightweight_rule cleanly and emits JSON & Markdown reports."""
    pilot_path = REPO_ROOT / "data" / "pilot" / "cache_pilot.jsonl"
    rc = bench_main(
        [
            "--data",
            str(pilot_path),
            "--analyzers",
            "lightweight_rule",
            "--warmup",
            "1",
            "--repeats",
            "2",
            "--out-dir",
            str(tmp_path),
        ]
    )
    assert rc == 0
    json_out = tmp_path / "morph_benchmark.json"
    md_out = tmp_path / "morph_benchmark.md"
    assert json_out.exists()
    assert md_out.exists()

    report = json.loads(json_out.read_text(encoding="utf-8"))
    assert len(report["results"]) == 1
    row = report["results"][0]
    assert row["analyzer"] == "lightweight_rule"
    assert row["status"] == "ok"
    assert row["hard_negative_total"] == 40
    assert row["positive_total"] == 20
    assert "hard_negative_ci95_low_pct" in row
    assert "hard_negative_ci95_high_pct" in row
    assert "ci95_low_pct" in row["per_category"]["negation"]


def test_wilson_ci_golden_bounds() -> None:
    """Wilson 95% score intervals match exact reference bounds on small pilot counts."""
    assert wilson_ci(8, 8) == (67.6, 100.0)
    assert wilson_ci(6, 8) == (40.9, 92.9)
    assert wilson_ci(0, 8) == (0.0, 32.4)
    assert wilson_ci(0, 0) == (0.0, 0.0)


def test_question_detection_without_punctuation_leakage() -> None:
    """Question detection must rely on Turkish question particles, not '?' punctuation."""
    rule = LightweightRuleAnalyzer()
    assert not rule.signature("Onay çıktı?").question
    assert rule.signature("Onay çıktı mı").question
    assert not signatures_compatible(
        rule.signature("Onay çıktı"),
        rule.signature("Onay çıktı mı"),
    )


@pytest.mark.pilot
def test_optional_morph_analyzers_question_and_unseen_inflected_negations() -> None:
    """Zeyrek and Zemberek catch punctuation-free questions and unseen inflected negations."""
    zeyrek = pytest.importorskip("zeyrek")
    zemberek = pytest.importorskip("zemberek")
    _ = (zeyrek, zemberek)

    unseen_negation_pairs = [
        ("Değiştirdim", "Değiştirmedim"),
        ("Yaptık", "Yapmadık"),
        ("Gidiyorum", "Gitmiyorum"),
        ("Aldım", "Almadım"),
        ("Yazmalıyım", "Yazmamalıyım"),
    ]

    for analyzer in (ZeyrekAnalyzer(), ZemberekAnalyzer()):
        assert not analyzer.signature("Onay çıktı?").question
        assert analyzer.signature("Onay çıktı mı").question
        assert not signatures_compatible(
            analyzer.signature("Onay çıktı"),
            analyzer.signature("Onay çıktı mı"),
        )
        for q_pos, q_neg in unseen_negation_pairs:
            assert not signatures_compatible(
                analyzer.signature(q_pos),
                analyzer.signature(q_neg),
            ), f"{analyzer.name} missed negation contrast {q_pos!r} vs {q_neg!r}"
