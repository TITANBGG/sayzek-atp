"""Unit tests for Faz 1.4 single-interface routers, capability filter, and ADR-008 hints."""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

import pytest

from sayzek.router import (
    BaseRouter,
    CapabilityFilter,
    EmbeddingLogisticRouter,
    KnnEmbeddingRouter,
    NoEligibleTierError,
    RoutingContext,
    RuleRouter,
    TierCapabilities,
    estimate_tokens,
    load_tier_capabilities,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _sample_tiers() -> dict[str, TierCapabilities]:
    return {
        "small": TierCapabilities(
            tier="small",
            name="small-model",
            context_window=4096,
            supports_tools=False,
            supports_logprobs=True,
            supports_structured_output=False,
            price_per_1m_in_usd=0.30,
            price_per_1m_out_usd=1.00,
        ),
        "medium": TierCapabilities(
            tier="medium",
            name="medium-model",
            context_window=16384,
            supports_tools=True,
            supports_logprobs=True,
            supports_structured_output=True,
            price_per_1m_in_usd=0.60,
            price_per_1m_out_usd=2.00,
        ),
        "large": TierCapabilities(
            tier="large",
            name="large-model",
            context_window=65536,
            supports_tools=True,
            supports_logprobs=False,
            supports_structured_output=True,
            price_per_1m_in_usd=5.00,
            price_per_1m_out_usd=16.00,
        ),
    }


def test_load_tier_capabilities_and_token_estimate(tmp_path: Path) -> None:
    """Loads configs/models.yaml capabilities and estimates Turkish token counts."""
    caps = load_tier_capabilities(REPO_ROOT / "configs" / "models.yaml")
    assert set(caps) == {"small", "medium", "large"}
    assert caps["small"].name == "gemma-4-31b"
    assert caps["large"].context_window > caps["small"].context_window

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("tiers: {}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="non-empty"):
        load_tier_capabilities(bad_yaml)

    assert estimate_tokens("") == 0
    assert estimate_tokens("   ") == 0
    assert estimate_tokens("Merhaba dünya!") >= 2


def test_capability_filter_checks_all_constraints_and_budget() -> None:
    """CapabilityFilter rejects context, tools, logprobs, structured output, and budget."""
    tiers = _sample_tiers()
    flt = CapabilityFilter()

    elig_tools, excl_tools = flt.filter(tiers, RoutingContext(requires_tools=True))
    assert elig_tools == ["medium", "large"]
    assert excl_tools["small"] == ["supports_tools"]

    elig_struct, excl_struct = flt.filter(
        tiers, RoutingContext(requires_structured_output=True, requires_logprobs=True)
    )
    assert elig_struct == ["medium"]
    assert "supports_structured_output" in excl_struct["small"]
    assert "supports_logprobs" in excl_struct["large"]

    elig_ctx, excl_ctx = flt.filter(
        tiers, RoutingContext(estimated_input_tokens=5000, max_output_tokens=256)
    )
    assert elig_ctx == ["medium", "large"]
    assert excl_ctx["small"][0].startswith("context_window")

    elig_budget, excl_budget = flt.filter(
        tiers,
        RoutingContext(
            estimated_input_tokens=1000,
            max_output_tokens=1000,
            budget_remaining_usd=0.005,
        ),
    )
    assert elig_budget == ["small", "medium"]
    assert excl_budget["large"][0].startswith("budget")

    # Conflicting requirements eliminate all tiers -> NoEligibleTierError in router.score().
    router = RuleRouter(tiers)
    with pytest.raises(NoEligibleTierError):
        router.score(
            "Araç çağrılı yapısal JSON ve logprobs",
            RoutingContext(
                requires_tools=True,
                requires_logprobs=True,
                requires_structured_output=True,
                estimated_input_tokens=30000,
            ),
        )


def test_single_class_router_extensibility_and_tie_break() -> None:
    """Subclassing BaseRouter with one class gives filtering, renormalization, and cheap ties."""

    class EqualWeightRouter(BaseRouter):
        def _raw_scores(
            self, query: str, context: RoutingContext
        ) -> tuple[dict[str, float], float, dict[str, float]]:
            return {"small": 1.0, "medium": 1.0, "large": 1.0}, 0.5, {"custom": 1.0}

    router = EqualWeightRouter(_sample_tiers())
    # Equal score tie-breaks toward cheaper tier (`small`).
    d1 = router.score("kısa soru")
    assert d1.selected_tier == "small"
    assert sum(d1.probabilities.values()) == pytest.approx(1.0)

    # Requiring tools excludes `small`, renormalizes over medium/large, and breaks tie to `medium`.
    d2 = router.score("stok sorgula", RoutingContext(requires_tools=True))
    assert d2.selected_tier == "medium"
    assert d2.probabilities["small"] == 0.0
    assert d2.probabilities["medium"] == pytest.approx(0.5)
    assert d2.probabilities["large"] == pytest.approx(0.5)


def test_rule_router_difficulty_and_agent_step_hints() -> None:
    """RuleRouter separates easy/hard Turkish queries and honors X-Agent-Step hints."""
    router = RuleRouter(_sample_tiers())

    easy = router.score("Türkiye'nin başkenti neresidir?")
    assert easy.selected_tier == "small"
    assert easy.small_sufficiency_score > 0.70

    hard = router.score(
        "[Kaynak 1] Gelir gider analizi ve %18 KDV farkı hesaplandı; ancak teslimat gecikti.\n"
        "[Kaynak 2] Alternatif tedarikçi maliyeti 45.000 TL.\n"
        "İki kaynağı çelişki ve gerekçeleriyle adım adım karşılaştırıp analiz et.",
        RoutingContext(requires_tools=True),
    )
    assert hard.selected_tier == "large"
    assert hard.small_sufficiency_score < 0.35

    plan_dist = router.score("kısa görev", RoutingContext(agent_step="plan"))
    assert plan_dist.selected_tier == "large"

    tool_dist = router.score("kısa görev", RoutingContext(agent_step="tool", requires_tools=True))
    assert tool_dist.selected_tier == "medium"

    sum_dist = router.score(
        "[Kaynak 1] [Kaynak 2] Uzun analiz ama yalnızca kısa özet.",
        RoutingContext(agent_step="summarize"),
    )
    assert sum_dist.selected_tier == "small"


def test_embedding_logistic_router_fit_serialization_and_errors() -> None:
    """Trains multinomial softmax router cleanly, serializes, and validates embedding dim."""
    tiers = _sample_tiers()
    router = EmbeddingLogisticRouter(
        tiers, embed_fn=lambda q: [1.0, 0.0, 0.0] if "basit" in q else [0.0, 0.0, 1.0]
    )

    with pytest.raises(RuntimeError, match="fitted"):
        router.score("basit", RoutingContext(embedding=[1.0, 0.0, 0.0]))
    with pytest.raises(RuntimeError, match="unfitted"):
        router.to_dict()

    xs = [
        [1.0, 0.0, 0.0],
        [0.9, 0.1, 0.0],
        [0.0, 1.0, 0.0],
        [0.1, 0.9, 0.1],
        [0.0, 0.0, 1.0],
        [0.0, 0.1, 0.9],
    ]
    ys = ["small", "small", "medium", "medium", "large", "large"]
    router.fit(xs, ys, l2=0.1, lr=0.5, epochs=150)
    assert router.is_fitted

    d_small = router.score("basit soru")
    d_med = router.score("orta", RoutingContext(embedding=[0.0, 1.0, 0.0]))
    d_large = router.score("karmaşık çok adımlı soru")
    assert d_small.selected_tier == "small"
    assert d_med.selected_tier == "medium"
    assert d_large.selected_tier == "large"
    assert d_small.small_sufficiency_score > d_large.small_sufficiency_score

    restored = EmbeddingLogisticRouter.from_dict(router.to_dict(), tiers, embed_fn=router.embed_fn)
    assert restored.score("basit soru").probabilities == pytest.approx(d_small.probabilities)

    with pytest.raises(ValueError, match="dimension mismatch"):
        router.score("x", RoutingContext(embedding=[1.0, 0.0]))

    no_embed_router = EmbeddingLogisticRouter.from_dict(router.to_dict(), tiers)
    with pytest.raises(ValueError, match="embed_fn"):
        no_embed_router.score("x")


def test_embedding_logistic_router_follows_the_batch_gradient_definition() -> None:
    """The trained weights equal batch gradient descent written out question by question."""
    rng = random.Random(7)
    order = ("small", "medium", "large")
    xs = [[rng.gauss(0.0, 1.0) for _ in range(5)] for _ in range(12)]
    ys = [order[rng.randrange(3)] for _ in xs]
    l2, lr, epochs = 0.3, 0.4, 25

    weights = [[0.0] * 5 for _ in order]
    bias = [0.0] * 3
    for _ in range(epochs):
        grad_w = [[l2 * w for w in row] for row in weights]
        grad_b = [0.0] * 3
        for x, y in zip(xs, ys, strict=True):
            logits = [b + math.sumprod(row, x) for row, b in zip(weights, bias, strict=True)]
            total = sum(math.exp(z) for z in logits)
            for c, tier in enumerate(order):
                error = math.exp(logits[c]) / total - (tier == y)
                grad_b[c] += error
                grad_w[c] = [g + error * v for g, v in zip(grad_w[c], x, strict=True)]
        bias = [b - lr * g / len(xs) for b, g in zip(bias, grad_b, strict=True)]
        weights = [
            [w - lr * g / len(xs) for w, g in zip(row, grad, strict=True)]
            for row, grad in zip(weights, grad_w, strict=True)
        ]

    router = EmbeddingLogisticRouter(_sample_tiers()).fit(xs, ys, l2=l2, lr=lr, epochs=epochs)
    fitted = router.to_dict()
    assert fitted["bias"] == pytest.approx(bias, abs=1e-12)
    for got, expected in zip(fitted["weights"], weights, strict=True):
        assert got == pytest.approx(expected, abs=1e-12)
    json.dumps(fitted)  # plain floats, not array types


def test_knn_embedding_router_fit_ties_and_serialization() -> None:
    """Tests top-k cosine voting, deterministic ties, serialization, and dim guards."""
    tiers = _sample_tiers()
    router = KnnEmbeddingRouter(tiers, k=3, temperature=0.1)

    with pytest.raises(RuntimeError, match="fitted"):
        router.score("x", RoutingContext(embedding=[1.0, 0.0]))

    refs = [
        [1.0, 0.0],
        [0.95, 0.05],
        [0.0, 1.0],
        [0.05, 0.95],
    ]
    labels = ["small", "small", "large", "large"]
    router.fit(refs, labels)

    d_small = router.score("q1", RoutingContext(embedding=[2.0, 0.0]))
    d_large = router.score("q2", RoutingContext(embedding=[0.0, 3.0]))
    assert d_small.selected_tier == "small"
    assert d_large.selected_tier == "large"
    assert d_small.small_sufficiency_score > d_large.small_sufficiency_score

    # Exact symmetric vector -> ties break deterministically via cheapest tier (`small`).
    d_tie = router.score("q_tie", RoutingContext(embedding=[1.0, 1.0]))
    assert d_tie.selected_tier == "small"

    restored = KnnEmbeddingRouter.from_dict(router.to_dict(), tiers)
    assert restored.score("q2", RoutingContext(embedding=[0.0, 3.0])).selected_tier == "large"

    with pytest.raises(ValueError, match="dimension mismatch"):
        router.score("bad", RoutingContext(embedding=[1.0, 2.0, 3.0]))
    with pytest.raises(ValueError, match="zero-norm"):
        router.score("zero", RoutingContext(embedding=[0.0, 0.0]))


def test_knn_votes_follow_the_cosine_definition() -> None:
    """Votes of the k most similar references, written out reference by reference."""
    rng = random.Random(11)
    order = ("small", "medium", "large")
    refs = [[rng.gauss(0.0, 1.0) for _ in range(6)] for _ in range(20)]
    labels = [order[rng.randrange(3)] for _ in refs]
    query = [rng.gauss(0.0, 1.0) for _ in range(6)]

    def cosine(ref: list[float]) -> float:
        return math.sumprod(query, ref) / math.hypot(*query) / math.hypot(*ref)

    nearest = sorted(((cosine(ref), tier) for ref, tier in zip(refs, labels, strict=True)))[-5:]
    votes = {t: sum(math.exp(sim / 0.2) for sim, tier in nearest if tier == t) for t in order}
    expected = {t: vote / sum(votes.values()) for t, vote in votes.items()}

    router = KnnEmbeddingRouter(_sample_tiers(), k=5, temperature=0.2).fit(refs, labels)
    decision = router.score("q", RoutingContext(embedding=query))
    assert decision.probabilities == pytest.approx(expected, abs=1e-12)
    assert decision.features["top_similarity"] == pytest.approx(nearest[-1][0], abs=1e-12)


def test_router_validation_and_fit_guards() -> None:
    """Covers constructor guards, fit validation errors, and from_dict error branches."""
    tiers = _sample_tiers()
    with pytest.raises(ValueError, match="small_threshold"):
        RuleRouter(tiers, small_threshold=0.8, medium_threshold=0.5)
    with pytest.raises(ValueError, match="temperature"):
        RuleRouter(tiers, temperature=0.0)
    with pytest.raises(ValueError, match="at least one registered tier"):
        RuleRouter(tiers, tier_order=("nonexistent",))

    lr = EmbeddingLogisticRouter(tiers)
    for args in (
        ([], []),
        ([[1.0, 0.0]], ["small", "medium"]),
        ([[]], ["small"]),
        ([[1.0, 0.0], [1.0]], ["small", "medium"]),
        ([[1.0, 0.0]], ["unknown_tier"]),
    ):
        with pytest.raises(ValueError):
            lr.fit(args[0], args[1])
    with pytest.raises(ValueError, match="hyperparameters"):
        lr.fit([[1.0, 0.0]], ["small"], epochs=0)
    with pytest.raises(ValueError, match="Invalid serialized"):
        EmbeddingLogisticRouter.from_dict(
            {"tier_order": ["small", "medium", "large"], "dim": 2, "weights": [], "bias": []},
            tiers,
        )
    with pytest.raises(ValueError, match="row dimension"):
        EmbeddingLogisticRouter.from_dict(
            {
                "tier_order": ["small", "medium", "large"],
                "dim": 2,
                "weights": [[1.0], [1.0, 2.0], [1.0, 2.0]],
                "bias": [0.0, 0.0, 0.0],
            },
            tiers,
        )

    with pytest.raises(ValueError, match="k must be > 0"):
        KnnEmbeddingRouter(tiers, k=0)
    knn = KnnEmbeddingRouter(tiers)
    with pytest.raises(ValueError, match="embed_fn"):
        knn.fit([[1.0, 0.0]], ["small"]).score("no vec")
    with pytest.raises(ValueError, match="k must be > 0"):
        knn.fit([[1.0, 0.0]], ["small"], k=0)
    with pytest.raises(ValueError, match="temperature must be > 0"):
        knn.fit([[1.0, 0.0]], ["small"], temperature=0.0)
    with pytest.raises(ValueError, match="Label"):
        knn.fit([[1.0, 0.0]], ["unknown_tier"])
    with pytest.raises(ValueError, match="dimension mismatch"):
        knn.fit([[1.0, 0.0], [1.0]], ["small", "medium"])
    with pytest.raises(RuntimeError, match="unfitted"):
        KnnEmbeddingRouter(tiers).to_dict()
