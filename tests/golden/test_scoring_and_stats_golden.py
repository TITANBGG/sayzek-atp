"""Deterministic golden tests for Turkish scoring and statistical tests."""

import math

import pytest

from sayzek.scoring import (
    exact_label_score,
    macro_weighted_score,
    numeric_tolerance_score,
    parse_turkish_number,
    turkish_exact_match,
    turkish_token_f1,
)
from sayzek.stats import (
    BootstrapResult,
    McNemarResult,
    holm_correction,
    mcnemar_test,
    paired_bootstrap_ci,
)


def test_golden_turkish_exact_match_and_label_score() -> None:
    """Turkish casefolding and punctuation stripping give deterministic 0/100 EM scores."""
    assert turkish_exact_match("İstanbul.", "istanbul") == 100.0
    assert turkish_exact_match("IŞIK ŞEHİR", "ışık   şehir!") == 100.0
    assert turkish_exact_match("Ankara", "İzmir") == 0.0
    assert exact_label_score("  Muhasebe ", "muhasebe") == 100.0
    assert exact_label_score("İnsan Kaynakları", "Finans") == 0.0


def test_golden_turkish_token_f1() -> None:
    """Turkish token F1 matches exact bag-of-words overlap golden values."""
    assert turkish_token_f1("İstanbul büyük şehir", "İSTANBUL BÜYÜK ŞEHİR.") == 100.0
    # Pred: 3 tokens, Ref: 2 tokens, overlap: 2 -> P=2/3, R=1.0, F1 = 2*(2/3)/(5/3) = 0.8 -> 80.0
    assert turkish_token_f1("Ankara Türkiye başkenti", "Ankara başkenti") == pytest.approx(80.0)
    assert turkish_token_f1("elma", "armut") == 0.0
    assert turkish_token_f1("", "") == 100.0
    assert turkish_token_f1("veri", "") == 0.0


def test_golden_parse_turkish_number_and_tolerance() -> None:
    """Turkish/English numbers and ±1% tolerance produce exact golden outputs."""
    assert parse_turkish_number("1.250,50 TL") == pytest.approx(1250.5)
    assert parse_turkish_number("1,250.50 USD") == pytest.approx(1250.5)
    assert parse_turkish_number("%40") == pytest.approx(40.0)
    assert parse_turkish_number("-12,5") == pytest.approx(-12.5)
    assert parse_turkish_number("yok") is None

    assert numeric_tolerance_score("1.250,50 TL", "1250.5") == 100.0
    assert numeric_tolerance_score("%40", "40.3") == 100.0
    assert numeric_tolerance_score("40", "41") == 0.0
    assert numeric_tolerance_score("-12,5", -12.5) == 100.0
    assert numeric_tolerance_score("0.005", "0") == 100.0
    assert numeric_tolerance_score("0.05", "0") == 0.0
    assert numeric_tolerance_score("yok", "10") == 0.0


def test_parse_turkish_number_thousands_separator_regression() -> None:
    """Single-dot Turkish thousands separators parse cleanly without breaking 0.xxx decimals."""
    assert parse_turkish_number("1.250") == pytest.approx(1250.0)
    assert parse_turkish_number("12.500 TL") == pytest.approx(12500.0)
    assert parse_turkish_number("-1.250") == pytest.approx(-1250.0)
    assert parse_turkish_number("1.250.000") == pytest.approx(1250000.0)
    assert parse_turkish_number("0.005") == pytest.approx(0.005)
    assert parse_turkish_number("0.125") == pytest.approx(0.125)
    assert parse_turkish_number("3.14") == pytest.approx(3.14)
    assert parse_turkish_number("1000.125") == pytest.approx(1000.125)
    assert numeric_tolerance_score("1.250 TL", "1250") == 100.0
    assert numeric_tolerance_score("5.061", "5061") == 100.0
    assert numeric_tolerance_score("0.005", "0") == 100.0


def test_parse_turkish_number_last_valid_and_malformed_regression() -> None:
    """Last valid number extraction handles multi-step answers, glued tokens, and trade-offs."""
    # All 9 audited multi-step / self-corrected response patterns resolve to final answer.
    cases = [
        ("5061 * 0.9 = 4554.9\n4554.9 * 1.2 = 5465.88\n\n5465.88", "5465.88", 5465.88),
        (
            "5.061 × 0,90 = 4.554,90\n\n4.554,90 × 1,20 = 5.465,88\n\n5465.88",
            "5465.88",
            5465.88,
        ),
        (
            "5061 * 0.90 = 4554.9\n\n4554.9 * 1.20 = 5465.88\n\n5465.88",
            "5465.88",
            5465.88,
        ),
        (
            "3824.7\n\nWait, let me recalculate.\n\n2897.50 * 0.90 = 2607.75\n"
            "2607.75 * 1.20 = 3129.30\n\n3129.3",
            "3129.30",
            3129.3,
        ),
        (
            "41964.7-8.75\n\nYalnızca sonucu yazman istendiği için düzeltiyorum:\n\n-19.625\n\n"
            "Hesaplama: 6.596,50 × 5 = 32.982,50 → %20 indirim → 26.386 → %10 indirim → "
            "23.747,40 → %20 KDV → 28.496,88\n\n28496.88",
            "28496.88",
            28496.88,
        ),
        (
            "103575.395.879,50 TL\n\n**Hesaplama:**\n\n1. %20 indirim: 6.596,50 × 0,80 = "
            "5.277,20 TL\n4. 5 adet: 5.699,376 × 5 = **28.496,88 TL**\n\n"
            "Toplam ödenecek tutar: **28496.88**",
            "28496.88",
            28496.88,
        ),
        (
            "2821.368\n\nBirim fiyat: 1.198,90 TL\n\nCevap: 2186.7936",
            "2186.79",
            2186.7936,
        ),
        (
            "**30**\n\nOrtalama hız = 283 / 2,25 ≈ 125,78 km/s\n\nDoğru cevap:\n\n**126**",
            "125.78",
            126.0,
        ),
        (
            '16\n\nSo the answer is 2.2.4400\n\nThe problem says "2.244,00 TL" ... '
            "So the answer is 2000.2000",
            "2000",
            2000.2,
        ),
    ]
    for response_text, gold_text, expected_float in cases:
        assert parse_turkish_number(response_text) == pytest.approx(expected_float)
        assert numeric_tolerance_score(response_text, gold_text) == 100.0

    # Malformed / glued groupings are rejected cleanly.
    assert parse_turkish_number("103575.395.879,50") is None
    assert parse_turkish_number("2.2.4400") is None

    # Documented trade-off: dot-3-digit groups are Turkish thousands; comma denotes decimals.
    assert parse_turkish_number("2.125 saat") == pytest.approx(2125.0)
    assert parse_turkish_number("1.500 kg") == pytest.approx(1500.0)
    assert parse_turkish_number("2,125 saat") == pytest.approx(2.125)


def test_golden_macro_weighted_score() -> None:
    """Macro weighted score computes exact normalized weighted average and validates inputs."""
    scores = {"extract": 80.0, "numeric": 100.0, "chat": 60.0}
    weights = {"extract": 0.5, "numeric": 0.25, "chat": 0.25}
    assert macro_weighted_score(scores, weights) == pytest.approx(80.0)

    with pytest.raises(ValueError, match="Missing"):
        macro_weighted_score({"extract": 80.0}, weights)
    with pytest.raises(ValueError, match="positive"):
        macro_weighted_score(scores, {"extract": 0.0, "numeric": 0.0, "chat": 0.0})


def test_golden_paired_bootstrap_ci() -> None:
    """Paired bootstrap CI is reproducible under fixed seed and supports one/two-sided CIs."""
    a = [100.0, 100.0, 0.0, 100.0, 80.0, 90.0, 70.0, 100.0, 85.0, 95.0]
    b = [100.0, 90.0, 0.0, 95.0, 80.0, 85.0, 60.0, 100.0, 80.0, 90.0]

    res1 = paired_bootstrap_ci(a, b, n_resamples=2000, confidence=0.95, seed=42)
    res2 = paired_bootstrap_ci(a, b, n_resamples=2000, confidence=0.95, seed=42)
    assert isinstance(res1, BootstrapResult)
    assert res1 == res2
    assert res1.mean_diff == pytest.approx(4.0)
    assert res1.ci_low <= res1.mean_diff <= res1.ci_high
    assert res1.ci_low == pytest.approx(1.9875)
    assert res1.ci_high == pytest.approx(6.5)

    one_sided = paired_bootstrap_ci(
        a,
        b,
        n_resamples=2000,
        confidence=0.95,
        seed=42,
        one_sided_upper=True,
    )
    assert one_sided.ci_low == -math.inf
    assert one_sided.ci_high == pytest.approx(6.0)

    with pytest.raises(ValueError):
        paired_bootstrap_ci([], [])
    with pytest.raises(ValueError):
        paired_bootstrap_ci([1.0], [1.0, 2.0])


def test_golden_paired_bootstrap_ci_cluster_ids() -> None:
    """Cluster block bootstrap preserves i.i.d. singletons and widens CIs under clustering."""
    a = [100.0, 100.0, 0.0, 100.0, 80.0, 90.0, 70.0, 100.0, 85.0, 95.0]
    b = [100.0, 90.0, 0.0, 95.0, 80.0, 85.0, 60.0, 100.0, 80.0, 90.0]

    iid_default = paired_bootstrap_ci(a, b, n_resamples=2000, confidence=0.95, seed=42)
    iid_explicit = paired_bootstrap_ci(
        a, b, n_resamples=2000, confidence=0.95, seed=42, cluster_ids=None
    )
    assert iid_default.n_clusters is None
    assert iid_explicit == iid_default

    singletons = [f"c{i}" for i in range(len(a))]
    singleton_res = paired_bootstrap_ci(
        a, b, n_resamples=2000, confidence=0.95, seed=42, cluster_ids=singletons
    )
    assert singleton_res.n_clusters == len(a)
    assert singleton_res.mean_diff == pytest.approx(iid_default.mean_diff)
    assert singleton_res.ci_low == pytest.approx(iid_default.ci_low)
    assert singleton_res.ci_high == pytest.approx(iid_default.ci_high)

    # Strong intra-cluster correlation: 6 clusters of size 4, identical diffs per cluster.
    corr_a = [100.0] * 4 + [80.0] * 4 + [100.0] * 4 + [80.0] * 4 + [100.0] * 4 + [80.0] * 4
    corr_b = [90.0] * 24
    corr_clusters = [c for cid in ("c1", "c2", "c3", "c4", "c5", "c6") for c in (cid,) * 4]
    corr_iid = paired_bootstrap_ci(corr_a, corr_b, n_resamples=2000, confidence=0.95, seed=42)
    corr_blk = paired_bootstrap_ci(
        corr_a, corr_b, n_resamples=2000, confidence=0.95, seed=42, cluster_ids=corr_clusters
    )
    assert corr_blk.n_clusters == 6
    assert corr_blk.mean_diff == pytest.approx(corr_iid.mean_diff)
    assert (corr_blk.ci_high - corr_blk.ci_low) > (corr_iid.ci_high - corr_iid.ci_low)

    corr_blk_repeat = paired_bootstrap_ci(
        corr_a, corr_b, n_resamples=2000, confidence=0.95, seed=42, cluster_ids=corr_clusters
    )
    assert corr_blk == corr_blk_repeat

    corr_upper = paired_bootstrap_ci(
        corr_a,
        corr_b,
        n_resamples=2000,
        confidence=0.95,
        seed=42,
        one_sided_upper=True,
        cluster_ids=corr_clusters,
    )
    corr_iid_upper = paired_bootstrap_ci(
        corr_a, corr_b, n_resamples=2000, confidence=0.95, seed=42, one_sided_upper=True
    )
    assert corr_upper.ci_low == -math.inf
    assert corr_upper.ci_high > corr_iid_upper.ci_high

    # Unequal cluster sizes: ratio estimator sum(c_sum) / sum(c_len).
    unequal_a = [100.0, 90.0, 70.0, 70.0, 70.0, 70.0, 70.0, 100.0, 80.0, 80.0, 80.0]
    unequal_b = [80.0] * len(unequal_a)
    unequal_clusters = ["t1", "t1", "t2", "t2", "t2", "t2", "t2", "t3", "t4", "t4", "t4"]
    unequal_res = paired_bootstrap_ci(
        unequal_a, unequal_b, n_resamples=1000, seed=7, cluster_ids=unequal_clusters
    )
    assert unequal_res.n_clusters == 4
    expected_mean = sum(x - y for x, y in zip(unequal_a, unequal_b, strict=True)) / len(unequal_a)
    assert unequal_res.mean_diff == pytest.approx(expected_mean)
    assert unequal_res.ci_low <= unequal_res.mean_diff <= unequal_res.ci_high

    # Single-cluster edge case produces degenerate CI at mean_diff.
    single_res = paired_bootstrap_ci(
        [100.0, 80.0, 90.0, 70.0],
        [90.0, 80.0, 80.0, 70.0],
        n_resamples=200,
        seed=42,
        cluster_ids=["only", "only", "only", "only"],
    )
    assert single_res.n_clusters == 1
    assert single_res.ci_low == pytest.approx(single_res.mean_diff)
    assert single_res.ci_high == pytest.approx(single_res.mean_diff)

    with pytest.raises(ValueError, match="cluster_ids"):
        paired_bootstrap_ci([1.0, 2.0], [1.0, 2.0], cluster_ids=["c1"])
    with pytest.raises(ValueError, match="cluster_ids"):
        paired_bootstrap_ci([1.0, 2.0], [1.0, 2.0], cluster_ids=["c1", ""])


def test_golden_mcnemar_test() -> None:
    """McNemar exact binomial and continuity-corrected chi-square match analytical golden values."""
    # b=10, c=2 -> n=12 < 25 -> exact binomial p = 158 / 4096 = 0.03857421875
    a_small = [True] * 10 + [False] * 2 + [True] * 5
    b_small = [False] * 10 + [True] * 2 + [True] * 5
    res_exact = mcnemar_test(a_small, b_small)
    assert isinstance(res_exact, McNemarResult)
    assert res_exact.b == 10
    assert res_exact.c == 2
    assert res_exact.exact is True
    assert res_exact.p_value == pytest.approx(158.0 / 4096.0)

    # b=30, c=10 -> n=40 >= 25 -> chi2 = (20-1)^2 / 40 = 9.025
    a_large = [True] * 30 + [False] * 10 + [True] * 10
    b_large = [False] * 30 + [True] * 10 + [True] * 10
    res_asym = mcnemar_test(a_large, b_large)
    assert res_asym.b == 30
    assert res_asym.c == 10
    assert res_asym.exact is False
    assert res_asym.statistic == pytest.approx(9.025)
    assert res_asym.p_value == pytest.approx(math.erfc(math.sqrt(9.025 / 2.0)))

    # Zero discordant pairs
    res_zero = mcnemar_test([True, False], [True, False])
    assert res_zero.statistic == 0.0
    assert res_zero.p_value == 1.0

    with pytest.raises(ValueError):
        mcnemar_test([], [])
    with pytest.raises(ValueError):
        mcnemar_test([True], [True, False])


def test_golden_holm_correction() -> None:
    """Holm-Bonferroni step-down correction matches golden adjusted p-values and rejections."""
    adjusted = holm_correction([0.01, 0.04, 0.03, 0.005], alpha=0.05)
    expected = [(0.03, True), (0.06, False), (0.06, False), (0.02, True)]
    assert len(adjusted) == len(expected)
    for (p_got, rej_got), (p_exp, rej_exp) in zip(adjusted, expected, strict=True):
        assert p_got == pytest.approx(p_exp)
        assert rej_got is rej_exp

    assert holm_correction([]) == []
    with pytest.raises(ValueError):
        holm_correction([-0.1])
    with pytest.raises(ValueError):
        holm_correction([1.2])
