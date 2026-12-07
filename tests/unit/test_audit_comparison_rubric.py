"""Unit tests for Kart M: offline rubric-vs-gold consistency audit across comparison items."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from scripts.audit_comparison_rubric import (
    audit_comparison_items,
    check_missing_entities,
    check_missing_numbers,
    check_superlative_consistency,
    render_markdown_report,
)
from scripts.audit_comparison_rubric import (
    main as audit_main,
)

from sayzek.sim import split_route_items
from sayzek.sim.b0_b1 import RouteItem, load_route_items

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_PATH = REPO_ROOT / "data" / "routebench" / "v1_draft2.jsonl"
REPORT_PATH = (
    REPO_ROOT
    / "docs"
    / "reports"
    / "olcumler"
    / "2026-12-07-comparison-rubrik-tutarlilik"
    / "README.md"
)


def _make_item(
    item_id: str,
    *,
    gold_answer: str,
    rubric: list[str],
    difficulty: Literal["easy", "medium", "hard"] = "easy",
    template_id: str = "tpl-1",
    source_group_id: str = "grp-1",
) -> RouteItem:
    return RouteItem(
        item_id=item_id,
        package="comparison",
        prompt="[Kaynak 1]\nMetin.\n\nSoru: Kıyasla?\n",
        gold_answer=gold_answer,
        scorer_type="rubric",
        template_id=template_id,
        source_group_id=source_group_id,
        difficulty=difficulty,
        rubric=rubric,
    )


def test_rule1_missing_numbers_detects_turkish_numbers_and_ignores_labels() -> None:
    """Missing Turkish formatted numbers are flagged while structural labels are skipped."""
    item = _make_item(
        "cmp-r1",
        gold_answer="- Teklif B: 1.250 TL ve %4,2 fire.",
        rubric=[
            "Teklif B 1.250 TL ve %4,2 fire oranına sahiptir.",
            "Kaynak 1 ve Sürüm 2 tutarlıdır.",
            "Teklif A ise 1.500 TL teklif etmiştir.",
        ],
    )
    flags = check_missing_numbers(item, split="train")
    assert len(flags) == 1
    assert flags[0].rule == "missing_number"
    assert flags[0].rubric_idx == 3
    assert "1500" in flags[0].detail


def test_rule2_superlative_consistency_catches_contradictions_and_skips_thresholds() -> None:
    """Superlatives contradicted by `gold_answer` are flagged; thresholds are skipped."""
    bad = _make_item(
        "cmp-r2-bad",
        gold_answer="Sürüm C: 5 iş günü; Sürüm B: 7 iş günü; Sürüm A: 10 iş günü.",
        rubric=["Sürüm B'nin rapor süresinin en uzun (7 iş günü) olduğu belirtilir."],
        difficulty="hard",
    )
    bad_flags = check_superlative_consistency(bad, split="train")
    assert len(bad_flags) == 1
    assert bad_flags[0].rule == "superlative_mismatch"
    assert "gold max=10" in bad_flags[0].detail

    threshold = _make_item(
        "cmp-r2-thresh",
        gold_answer="- Eski: 12 ay\n- Yeni: 24 ay",
        rubric=["Eski yönetmelikte süre en fazla 12 aydır."],
        difficulty="medium",
    )
    assert check_superlative_consistency(threshold, split="train") == []


def test_rule3_missing_entities_detects_missing_and_matches_turkish_case() -> None:
    """Named entities absent from `gold_answer` are flagged; Turkish `İ/I` casing matches."""
    item = _make_item(
        "cmp-r3",
        gold_answer="- Teklif B (Kuzey: 30 gün).",
        rubric=[
            "Kuzey Bölge Şubesi için 30 gün belirtilir.",
            "İzmir Şube ve Teklif A 45 gün sunar; Kaynak 2 doğrular.",
        ],
    )
    flags = check_missing_entities(item, split="val")
    subkinds = sorted(f.subkind for f in flags)
    assert subkinds == ["bolge_sube", "kaynak", "teklif"]
    assert all(f.rubric_idx == 2 for f in flags)


def test_real_dataset_652_items_audited_and_report_leaks_zero_test_ids() -> None:
    """Committed Kart M report audits all 652 comparison items without quoting any `test` item."""
    all_items = load_route_items(DATASET_PATH)
    splits = split_route_items(all_items, seed=42)
    test_comp_ids = {it.item_id for it in splits.test if it.package == "comparison"}
    assert len(test_comp_ids) == 260

    report = audit_comparison_items(all_items, split_seed=42)
    assert report.total_comparison == 652
    assert report.counts_by_split == {"train": 324, "val": 68, "test": 260}
    assert any(
        f.item_id == "rb1-cmp-050-03" and f.rule == "superlative_mismatch" for f in report.flags
    )

    rendered = render_markdown_report(
        report, dataset_path=Path("data/routebench/v1_draft2.jsonl"), max_examples=20
    )
    committed = REPORT_PATH.read_text(encoding="utf-8")
    assert rendered == committed

    # Hard Gate 7: ZERO `test` split item IDs may appear anywhere in the committed report.
    for test_id in test_comp_ids:
        assert test_id not in committed, f"Test item_id {test_id} leaked into Kart M report"


def test_audit_cli_generates_deterministic_report(tmp_path: Path) -> None:
    """CLI entrypoint reproduces the committed Kart M report byte-for-byte."""
    out_md = tmp_path / "kart_m_report.md"
    rc = audit_main(["--dataset", "data/routebench/v1_draft2.jsonl", "--out", str(out_md)])
    assert rc == 0
    assert out_md.read_text(encoding="utf-8") == REPORT_PATH.read_text(encoding="utf-8")
