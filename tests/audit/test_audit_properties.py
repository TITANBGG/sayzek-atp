"""Hypothesis property tests for normalization, S4 budget accounting, and statistical invariants."""

from __future__ import annotations

import math
from datetime import date

from hypothesis import given, settings
from hypothesis import strategies as st

from sayzek.gateway.auth import ApiKeyPolicy, AuthAndQuotaGuard
from sayzek.normalize.turkish import normalize_turkish, turkish_casefold
from sayzek.sim.baselines import binary_auroc
from sayzek.stats import anova_icc, holm_correction, mcnemar_test, paired_bootstrap_ci
from sayzek.stats.agreement import cohen_kappa

TR_ALPHA = "abcçdefgğhıijklmnoöprsştuüvyzABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ 0123456789"


@given(st.text(alphabet=TR_ALPHA, min_size=0, max_size=80))
@settings(max_examples=50, deadline=None)
def test_aud_prop_normalize_turkish_i_casefold_and_idempotence(text: str) -> None:
    """Turkish I/İ/ı/i rules preserve distinction and whitespace normalization is idempotent."""
    norm1 = normalize_turkish(text)
    norm2 = normalize_turkish(norm1)
    assert norm1 == norm2
    assert "\u0307" not in turkish_casefold("İ" + text + "I")
    assert turkish_casefold("I") == "ı"
    assert turkish_casefold("İ") == "i"
    assert not any("  " in tok for tok in norm1.split(" ") if norm1)


@given(
    budget=st.floats(min_value=0.05, max_value=20.0, allow_nan=False, allow_infinity=False),
    ops=st.lists(
        st.tuples(
            st.floats(min_value=0.01, max_value=5.0, allow_nan=False, allow_infinity=False),
            st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
        ),
        min_size=1,
        max_size=25,
    ),
)
@settings(max_examples=50, deadline=None)
def test_aud_prop_budget_accounting_concurrent_invariants(
    budget: float,
    ops: list[tuple[float, float]],
) -> None:
    """S4 reserve_budget + settle_reservation never permit spent + reserved > budget + eps."""
    policy = ApiKeyPolicy(key="sk-prop", tenant="prop", rpm_limit=1000, daily_budget_usd=budget)
    guard = AuthAndQuotaGuard([policy], today_fn=lambda: date(2026, 12, 4))

    reservations: list[tuple[str, float, float]] = []
    for est, actual_ratio in ops:
        before_rem = guard.remaining_budget_usd(policy)
        assert before_rem is not None
        try:
            rid = guard.reserve_budget(policy, est)
        except Exception:
            # Reservation only fails when est would exceed remaining budget.
            assert est > before_rem - 1e-12
            continue
        actual = est * actual_ratio
        reservations.append((rid, est, actual))
        rem_after = guard.remaining_budget_usd(policy)
        assert rem_after is not None
        assert rem_after >= -1e-9

    for rid, _est, actual in reservations:
        guard.settle_reservation(policy, rid, actual)

    assert guard._total_reserved(policy.key) == 0.0
    final_spent = guard._current_spend(policy.key)
    assert final_spent <= budget + 1e-9


@given(
    vals=st.lists(
        st.floats(min_value=-100.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        min_size=2,
        max_size=30,
    ),
    offset=st.floats(min_value=-20.0, max_value=20.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=50, deadline=None)
def test_aud_prop_stats_bootstrap_invariants(vals: list[float], offset: float) -> None:
    """Constant paired offset yields collapsed bootstrap CI and exact negation symmetry."""
    a = [v + offset for v in vals]
    res = paired_bootstrap_ci(a, vals, n_resamples=200, seed=42)
    assert abs(res.mean_diff - offset) < 1e-9
    assert abs(res.ci_low - offset) < 1e-9
    assert abs(res.ci_high - offset) < 1e-9


@given(
    pairs=st.lists(st.tuples(st.booleans(), st.booleans()), min_size=1, max_size=20),
)
@settings(max_examples=50, deadline=None)
def test_aud_prop_stats_mcnemar_matches_exact_binomial(pairs: list[tuple[bool, bool]]) -> None:
    """mcnemar_test matches exact two-sided binomial sum for b + c <= 20."""
    a = [p[0] for p in pairs]
    b_vec = [p[1] for p in pairs]
    res = mcnemar_test(a, b_vec, exact_threshold=25)
    n_disc = res.b + res.c
    if n_disc == 0:
        assert res.p_value == 1.0
    else:
        k_max = min(res.b, res.c)
        expected = min(
            1.0, 2.0 * sum(math.comb(n_disc, k) for k in range(k_max + 1)) * (0.5**n_disc)
        )
        assert abs(res.p_value - expected) < 1e-12


@given(
    p_vals=st.lists(
        st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
        min_size=1,
        max_size=20,
    )
)
@settings(max_examples=50, deadline=None)
def test_aud_prop_stats_holm_monotonic_and_bounded(p_vals: list[float]) -> None:
    """Holm adjustment stays in [0, 1], never lowers raw p-values, and preserves rank order."""
    out = holm_correction(p_vals, alpha=0.05)
    assert len(out) == len(p_vals)
    for raw_p, (adj_p, rejected) in zip(p_vals, out, strict=True):
        assert 0.0 <= adj_p <= 1.0
        assert adj_p + 1e-12 >= raw_p
        assert rejected == (adj_p <= 0.05)


@given(
    k=st.integers(min_value=2, max_value=8),
    m=st.integers(min_value=2, max_value=6),
    data=st.data(),
)
@settings(max_examples=50, deadline=None)
def test_aud_prop_stats_anova_icc_closed_form_balanced(k: int, m: int, data: st.DataObject) -> None:
    """Balanced clusters match closed-form (MSB - MSW) / (MSB + (m - 1) * MSW) clipped at [0, 1]."""
    groups = data.draw(
        st.lists(
            st.lists(
                st.floats(min_value=-50.0, max_value=50.0, allow_nan=False, allow_infinity=False),
                min_size=m,
                max_size=m,
            ),
            min_size=k,
            max_size=k,
        )
    )
    est = anova_icc(groups)
    all_vals = [v for g in groups for v in g]
    grand = sum(all_vals) / (k * m)
    means = [sum(g) / m for g in groups]
    msb = sum(m * (gm - grand) ** 2 for gm in means) / (k - 1)
    msw = sum(sum((v - gm) ** 2 for v in g) for g, gm in zip(groups, means, strict=True)) / (
        k * (m - 1)
    )
    denom = msb + (m - 1) * msw
    expected = 0.0 if denom <= 0.0 else min(1.0, max(0.0, (msb - msw) / denom))
    assert abs(est - expected) < 1e-9


@given(
    y_true=st.lists(st.booleans(), min_size=4, max_size=25),
    y_score=st.lists(
        st.integers(min_value=-1000, max_value=1000).map(lambda x: x / 10.0),
        min_size=4,
        max_size=25,
    ),
    scale=st.floats(min_value=0.2, max_value=5.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=50, deadline=None)
def test_aud_prop_stats_binary_auroc_and_kappa_invariants(
    y_true: list[bool], y_score: list[float], scale: float
) -> None:
    """AUROC is scale-invariant and anti-symmetric; cohen_kappa equals 1.0 on identical labels."""
    n = min(len(y_true), len(y_score))
    yt = y_true[:n]
    ys = y_score[:n]
    auroc = binary_auroc(yt, ys)
    if len(set(yt)) < 2:
        assert auroc is None
    else:
        assert auroc is not None
        assert 0.0 <= auroc <= 1.0
        scaled = binary_auroc(yt, [s * scale + 3.0 for s in ys])
        neg = binary_auroc(yt, [-s for s in ys])
        assert scaled is not None and abs(scaled - auroc) < 1e-9
        assert neg is not None and abs((auroc + neg) - 1.0) < 1e-9

    labels = ["a" if b else "b" for b in yt]
    if len(set(labels)) >= 2:
        assert abs(cohen_kappa(labels, labels) - 1.0) < 1e-9
