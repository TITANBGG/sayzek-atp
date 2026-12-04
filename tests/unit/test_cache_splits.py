"""Unit tests for Faz 2.7 (T03, CacheBench) component split and leakage audit."""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from pydantic import ValidationError

from sayzek.sim.cache_splits import (
    CachePair,
    CacheSplitDataset,
    audit_cache_splits,
    build_cache_split_manifest,
    load_cache_pairs,
    render_cache_audit_markdown,
    split_cache_pairs,
)

CATEGORIES = ("paraphrase", "negation", "numeric", "entity")


def _text(key: str) -> str:
    """Random-looking but deterministic text so unrelated pairs never look alike."""
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return " ".join(digest[i : i + 6] for i in range(0, 48, 6))


def _pair(
    pair_id: str,
    *,
    category: str = "paraphrase",
    template_id: str | None = None,
    source_group_id: str | None = None,
    query_a: str | None = None,
    query_b: str | None = None,
    independent: bool = False,
) -> CachePair:
    return CachePair(
        pair_id=pair_id,
        category=category,
        label="positive" if category == "paraphrase" else "hard_negative",
        query_a=query_a or _text(f"{pair_id}-a"),
        query_b=query_b or _text(f"{pair_id}-b"),
        template_id=template_id or f"tpl-{pair_id}",
        source_group_id=source_group_id or f"grp-{pair_id}",
        independent=independent,
    )


def _dataset(n_components: int = 100, per_component: int = 4) -> list[CachePair]:
    pairs: list[CachePair] = []
    for comp in range(n_components):
        category = CATEGORIES[comp % len(CATEGORIES)]
        for k in range(per_component):
            pairs.append(
                _pair(
                    f"p{comp:03d}-{k}",
                    category=category,
                    template_id=f"tpl-{comp}",
                    source_group_id=f"grp-{comp}-{k}",
                )
            )
    return pairs


# --- Task 1: model, loader, splitter, manifest ---


def test_extra_field_rejected() -> None:
    with pytest.raises(ValidationError):
        CachePair.model_validate(
            {
                "pair_id": "x",
                "category": "paraphrase",
                "label": "positive",
                "query_a": "a",
                "query_b": "b",
                "template_id": "t",
                "source_group_id": "g",
                "surprise": 1,
            }
        )


def test_load_cache_pairs_roundtrip(tmp_path: Path) -> None:
    pairs = _dataset(3, 2)
    path = tmp_path / "pairs.jsonl"
    path.write_text("".join(p.model_dump_json() + "\n" for p in pairs), encoding="utf-8")
    assert load_cache_pairs(path) == pairs


def test_split_has_no_template_or_source_overlap_and_hits_ratios() -> None:
    splits = split_cache_pairs(_dataset(), seed=7)
    by_name = splits.by_name()
    total = sum(len(v) for v in by_name.values())
    assert total == 400
    for name, target in (("dev", 0.50), ("val", 0.10), ("test", 0.40)):
        assert abs(len(by_name[name]) / total - target) <= 0.03
    tpl = {n: {p.template_id for p in v} for n, v in by_name.items()}
    assert not tpl["dev"] & tpl["val"]
    assert not tpl["dev"] & tpl["test"]
    assert not tpl["val"] & tpl["test"]


def test_independent_component_forced_to_test() -> None:
    pairs = _dataset()
    # Shares a source group with p000-0 (non-independent) -> whole component must go to test.
    pairs.append(_pair("D1-n001", category="other", source_group_id="grp-0-0", independent=True))
    pairs.append(_pair("D2-n001", category="other", independent=True))
    for seed in range(5):
        splits = split_cache_pairs(pairs, seed=seed)
        test_ids = {p.pair_id for p in splits.test}
        assert {"D1-n001", "D2-n001", "p000-0", "p000-1", "p000-2", "p000-3"} <= test_ids


def test_split_is_deterministic_per_seed() -> None:
    a = split_cache_pairs(_dataset(), seed=3)
    b = split_cache_pairs(list(reversed(_dataset())), seed=3)
    assert a == b


def test_empty_input_gives_empty_splits() -> None:
    assert split_cache_pairs([]) == CacheSplitDataset()


def test_manifest_changes_when_pair_moves() -> None:
    splits = split_cache_pairs(_dataset(), seed=1)
    base = build_cache_split_manifest(splits, seed=1)
    moved = CacheSplitDataset(dev=splits.dev[1:], val=splits.val + splits.dev[:1], test=splits.test)
    other = build_cache_split_manifest(moved, seed=1)
    assert base.counts == {"dev": len(splits.dev), "val": len(splits.val), "test": len(splits.test)}
    assert base.membership_sha256["dev"] != other.membership_sha256["dev"]
    assert base.membership_sha256["test"] == other.membership_sha256["test"]


# --- Task 2: audit and Markdown ---


def test_clean_split_passes_strict() -> None:
    report = audit_cache_splits(split_cache_pairs(_dataset(), seed=7))
    assert report.passed, report.balance_violations
    assert report.embedding_threshold is None
    assert sum(report.category_component_counts.values()) == 100


def test_template_overlap_fails() -> None:
    splits = CacheSplitDataset(
        dev=[_pair("a", template_id="t")], val=[_pair("b")], test=[_pair("c", template_id="t")]
    )
    report = audit_cache_splits(splits, mode="pilot")
    assert not report.passed
    assert report.template_id_overlaps == {"dev__test": ["t"]}


def test_cross_side_exact_duplicate_detected() -> None:
    shared = "Faturamın son ödeme tarihi ne zaman?"
    splits = CacheSplitDataset(
        dev=[_pair("a", query_a=shared)],
        val=[_pair("b")],
        test=[_pair("c", query_b="  faturamın SON ödeme tarihi ne zaman? ")],
    )
    report = audit_cache_splits(splits, mode="pilot")
    assert not report.passed
    [match] = report.exact_duplicates
    assert (match.pair_id_a, match.side_a, match.pair_id_b, match.side_b) == ("a", "a", "c", "b")
    assert match.method == "exact_normalized"


def test_char_ngram_near_duplicate_detected() -> None:
    splits = CacheSplitDataset(
        dev=[_pair("a", query_a="Bu ayki elektrik faturamın son ödeme tarihi ne zaman acaba?")],
        val=[_pair("b")],
        test=[_pair("c", query_a="Bu ayki elektrik faturamın son ödeme tarihi ne zaman acaba")],
    )
    report = audit_cache_splits(splits, mode="pilot")
    assert [m.method for m in report.near_duplicates] == ["char_ngram_cosine"]
    assert not report.passed


def test_embedding_near_duplicate_with_fake_embedder() -> None:
    splits = CacheSplitDataset(dev=[_pair("a")], val=[_pair("b")], test=[_pair("c")])
    calls: list[int] = []

    def fake_embed(texts: Sequence[str]) -> list[list[float]]:
        calls.append(len(texts))
        # Every text identical in embedding space -> every cross-split text pair matches.
        return [[1.0, 0.0] for _ in texts]

    report = audit_cache_splits(splits, mode="pilot", embed_fn=fake_embed)
    assert calls == [6]
    assert report.embedding_threshold == 0.90
    # 6 texts, 2 per split: cross-split text pairs = 3 split pairs * 2 * 2.
    assert len(report.embedding_near_duplicates) == 12
    assert not report.passed


def test_independent_outside_test_fails_even_in_pilot() -> None:
    splits = CacheSplitDataset(
        dev=[_pair("D1-n001", category="other", independent=True)],
        val=[_pair("b")],
        test=[_pair("c")],
    )
    report = audit_cache_splits(splits, mode="pilot")
    assert report.independent_outside_test == ["D1-n001"]
    assert not report.passed


def test_ratio_violation_strict_fails_pilot_warns() -> None:
    splits = CacheSplitDataset(dev=[_pair("a"), _pair("b")], val=[_pair("c")], test=[_pair("d")])
    strict = audit_cache_splits(splits, mode="strict")
    pilot = audit_cache_splits(splits, mode="pilot")
    assert not strict.passed and strict.balance_violations
    assert pilot.passed and pilot.warnings and not pilot.balance_violations


def test_empty_splits_fail_strict() -> None:
    report = audit_cache_splits(CacheSplitDataset())
    assert not report.passed
    assert any("empty" in v for v in report.balance_violations)


def test_report_contains_no_pair_text() -> None:
    secret_a = "Gizli bağımsız negatif cümlesi bir"
    secret_b = "Gizli bağımsız negatif cümlesi iki"
    splits = CacheSplitDataset(
        dev=[_pair("a", query_a=secret_a)],
        val=[_pair("b")],
        test=[
            _pair("D1-n001", query_a=secret_a, query_b=secret_b, independent=True, category="other")
        ],
    )
    report = audit_cache_splits(splits, mode="pilot")
    assert report.exact_duplicates  # a real finding exists, yet no text leaks
    dumped = report.model_dump_json() + render_cache_audit_markdown(report)
    assert "Gizli" not in dumped
    assert "gizli" not in dumped


def test_markdown_summarises_counts() -> None:
    report = audit_cache_splits(split_cache_pairs(_dataset(), seed=7))
    md = render_cache_audit_markdown(report)
    assert "GEÇTİ" in md
    assert "`dev`" in md and "Bağımsız negatif test dışında: **0**" in md
    assert json.loads(report.model_dump_json())["passed"] is True
