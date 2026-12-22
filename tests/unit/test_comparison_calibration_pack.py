"""Unit tests for Kart L: ADR-010 comparison calibration set, blind CSV exporter, and guide."""

from __future__ import annotations

import codecs
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Literal

import pytest
from scripts.analyze_judge_calibration import analyze_calibration
from scripts.build_comparison_calibration_set import (
    build_comparison_calibration_set,
    select_comparison_calibration_items,
    write_calibration_jsonl,
)
from scripts.build_comparison_calibration_set import (
    main as build_main,
)
from scripts.export_comparison_labeling_sheet import (
    decode_blind_sheet,
    export_comparison_labeling_sheet,
    format_rubric_items,
    split_prompt_sources_and_question,
)
from scripts.export_comparison_labeling_sheet import main as export_main

from sayzek.sim import split_route_items
from sayzek.sim.b0_b1 import RouteItem, load_route_items
from sayzek.store import ImmutableParquetStore, OutputRecord

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_PATH = REPO_ROOT / "data" / "routebench" / "v1_draft3.jsonl"
MANIFEST_PATH = REPO_ROOT / "data" / "routebench" / "split_manifest_v1_draft3.json"
CALIBRATION_JSONL = REPO_ROOT / "data" / "routebench" / "calibration" / "comparison_cal100_v1.jsonl"
CALIBRATION_SHA = REPO_ROOT / "data" / "routebench" / "calibration" / "comparison_cal100_v1.sha256"
SMOKE_SAMPLE_CSV = (
    REPO_ROOT / "data" / "routebench" / "calibration" / "smoke_sample_blind_sheet.csv"
)
GUIDE_MD = REPO_ROOT / "docs" / "proje-sahibi" / "10-comparison-kalibrasyon-kilavuzu.md"


def _make_comparison_item(
    item_id: str,
    *,
    template_id: str,
    source_group_id: str,
    difficulty: Literal["easy", "medium", "hard"],
    rubric: list[str] | None = None,
) -> RouteItem:
    return RouteItem(
        item_id=item_id,
        package="comparison",
        prompt=(
            "[Kaynak 1 — Metin]\nBilgi A.\n\n[Kaynak 2 — Metin]\nBilgi B.\n\n"
            "Soru: Fark nedir?\nKaynakları karşılaştırarak yalnızca madde madde ve öz yanıtla."
        ),
        gold_answer="- Fark budur.",
        scorer_type="rubric",
        template_id=template_id,
        source_group_id=source_group_id,
        difficulty=difficulty,
        rubric=rubric or ["Madde 1 doğru belirtilir.", "Madde 2 doğru belirtilir."],
    )


def test_calibration_selection_is_deterministic_same_seed_same_sha256(tmp_path: Path) -> None:
    """Running calibration selection with `seed=42` twice produces identical SHA-256."""
    items_a = build_comparison_calibration_set(DATASET_PATH, MANIFEST_PATH, seed=42)
    items_b = build_comparison_calibration_set(DATASET_PATH, MANIFEST_PATH, seed=42)
    assert [it.item_id for it in items_a] == [it.item_id for it in items_b]

    out_a = tmp_path / "run_a.jsonl"
    out_b = tmp_path / "run_b.jsonl"
    sha_a = write_calibration_jsonl(items_a, out_a)
    sha_b = write_calibration_jsonl(items_b, out_b)
    assert sha_a == sha_b

    items_other_seed = build_comparison_calibration_set(DATASET_PATH, MANIFEST_PATH, seed=99)
    assert [it.item_id for it in items_other_seed] != [it.item_id for it in items_a]


def test_calibration_selection_train_only_proportional_and_template_capped() -> None:
    """Selected 100 items come strictly from `train`, match 25/25/50, and cap templates <= 2."""
    all_items = load_route_items(DATASET_PATH)
    splits = split_route_items(all_items, seed=42)
    train_ids = {it.item_id for it in splits.train}
    forbidden_ids = {it.item_id for it in [*splits.val, *splits.test]}
    forbidden_tpls = {it.template_id for it in [*splits.val, *splits.test]}
    forbidden_groups = {it.source_group_id for it in [*splits.val, *splits.test]}

    selected = build_comparison_calibration_set(
        DATASET_PATH, MANIFEST_PATH, seed=42, max_per_template=2
    )
    assert len(selected) == 100
    assert all(it.package == "comparison" for it in selected)
    assert all(it.item_id in train_ids for it in selected)
    assert not any(it.item_id in forbidden_ids for it in selected)
    assert not any(it.template_id in forbidden_tpls for it in selected)
    assert not any(it.source_group_id in forbidden_groups for it in selected)

    diff_counts = Counter(it.difficulty for it in selected)
    assert diff_counts == {"easy": 25, "medium": 25, "hard": 50}

    tpl_counts = Counter(it.template_id for it in selected)
    assert max(tpl_counts.values()) <= 2


def test_select_enforces_max_per_template_on_synthetic_pool() -> None:
    """Synthetic pools exceeding `max_per_template` respect the cap or raise `ValueError`."""
    pool = [
        _make_comparison_item(
            f"cmp-{idx:02d}",
            template_id="tpl-only-one",
            source_group_id="grp-1",
            difficulty="easy",
        )
        for idx in range(5)
    ] + [
        _make_comparison_item(
            f"cmp-other-{idx:02d}",
            template_id=f"tpl-{idx}",
            source_group_id=f"grp-{idx + 10}",
            difficulty="easy",
        )
        for idx in range(3)
    ]

    picked = select_comparison_calibration_items(
        pool,
        seed=7,
        difficulty_targets={"easy": 4, "medium": 0, "hard": 0},
        max_per_template=2,
    )
    assert len(picked) == 4
    assert Counter(it.template_id for it in picked)["tpl-only-one"] <= 2

    with pytest.raises(ValueError, match="Insufficient comparison train items"):
        select_comparison_calibration_items(
            pool[:4],
            seed=7,
            difficulty_targets={"easy": 3, "medium": 0, "hard": 0},
            max_per_template=2,
        )


def test_blind_export_hides_tiers_models_shuffles_skips_missing_and_decodes(
    tmp_path: Path,
) -> None:
    """Blind CSV omits tier/model names, skips missing items, and decodes 1-to-1 via key CSV."""
    items = [
        _make_comparison_item(
            "cmp-001",
            template_id="tpl-1",
            source_group_id="grp-1",
            difficulty="easy",
            rubric=["Kriter 1", "Kriter 2"],
        ),
        _make_comparison_item(
            "cmp-002",
            template_id="tpl-2",
            source_group_id="grp-2",
            difficulty="hard",
            rubric=["Kriter A", "Kriter B", "Kriter C", "Kriter D"],
        ),
        _make_comparison_item(
            "cmp-003-missing",
            template_id="tpl-3",
            source_group_id="grp-3",
            difficulty="medium",
            rubric=["Eksik oge kriteri"],
        ),
    ]
    cal_path = tmp_path / "cal.jsonl"
    write_calibration_jsonl(items, cal_path)

    store_dir = tmp_path / "store"
    store = ImmutableParquetStore(store_dir)
    tier_models = [
        ("small", "gemma-4-31b", "gemma-4-31b@google/gemma-4-31b", "Kucuk yanit metni"),
        (
            "medium",
            "qwen3.8-flash-next",
            "qwen3.8-flash-next@qwen/qwen3.8-flash-next",
            "Orta yanit metni",
        ),
        ("large", "glm-5.3", "glm-5.3@zai/glm-5.3-fp8", "Buyuk yanit metni"),
    ]
    for item in items[:2]:
        for rep in (0, 1):
            for tier, model_name, rev, resp in tier_models:
                key = hashlib.sha256(f"{item.item_id}:{tier}:r{rep}".encode()).hexdigest()
                store.put(
                    OutputRecord(
                        content_hash=key,
                        item_id=item.item_id,
                        tier=tier,
                        model_name=model_name,
                        model_revision=rev,
                        sampling_params_json=json.dumps({"repeat": rep, "tier": tier}),
                        repeat_idx=rep,
                        response_text=f"{resp} [{item.item_id} #{rep}]",
                        tokens_in=50,
                        tokens_out=25,
                        latency_ms=120.0,
                        schema_version=2,
                    )
                )

    sheet_path = tmp_path / "blind.csv"
    key_path = tmp_path / "secret_key.csv"
    summary = export_comparison_labeling_sheet(
        cal_path,
        store_dir,
        sheet_path,
        key_path,
        seed=42,
        repeats=(0, 1),
    )

    assert summary.total_calibration_items == 3
    assert summary.exported_items == 2
    assert summary.skipped_items == 1
    assert summary.total_rows == 12
    assert summary.max_rubric_items == 4

    with sheet_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == [
            "row_id",
            "item_id",
            "soru",
            "kaynaklar",
            "rubrik_maddeleri",
            "yanit",
            "R1",
            "R2",
            "R3",
            "R4",
            "genel_puan",
            "not",
        ]
        blind_rows = list(reader)

    assert len(blind_rows) == 12
    assert {r["item_id"] for r in blind_rows} == {"cmp-001", "cmp-002"}

    # Check unused rubric columns are marked N/A for 2-rubric item, blank for 4-rubric item
    cmp1_rows = [r for r in blind_rows if r["item_id"] == "cmp-001"]
    assert all(r["R1"] == "" and r["R2"] == "" for r in cmp1_rows)
    assert all(r["R3"] == "N/A" and r["R4"] == "N/A" for r in cmp1_rows)

    # No tier or model identifier leaks into any column of the blind sheet
    forbidden_tokens = (
        "small",
        "medium",
        "large",
        "gemma-4-31b",
        "qwen3.8-flash-next",
        "glm-5.3",
        "google/gemma",
        "qwen/qwen3.8",
        "zai/glm-5.3",
    )
    for row in blind_rows:
        for col_val in row.values():
            lowered = col_val.lower()
            for tok in forbidden_tokens:
                assert tok not in lowered, f"Leaked {tok!r} in blind sheet cell {col_val!r}"

    # Verify exact round-trip decoding back to secret mapping
    decoded = decode_blind_sheet(sheet_path, key_path)
    assert len(decoded) == 12
    assert Counter(d["tier"] for d in decoded) == {"small": 4, "medium": 4, "large": 4}
    assert Counter(d["repeat_idx"] for d in decoded) == {"0": 6, "1": 6}
    for d in decoded:
        expected_prefix = {
            "small": "Kucuk yanit metni",
            "medium": "Orta yanit metni",
            "large": "Buyuk yanit metni",
        }[d["tier"]]
        assert d["yanit"].startswith(expected_prefix)
        assert f"[{d['item_id']} #{d['repeat_idx']}]" in d["yanit"]

    # Order within at least one item differs from alphabetical ("large", "medium", "small")
    tier_order_cmp1 = [d["tier"] for d in decoded if d["item_id"] == "cmp-001"]
    assert tier_order_cmp1 != sorted(tier_order_cmp1)

    # Corrupt key raises ValueError cleanly
    tampered_key = tmp_path / "tampered_key.csv"
    tampered_text = key_path.read_text(encoding="utf-8").replace("cmp-001", "cmp-WRONG", 1)
    tampered_key.write_text(tampered_text, encoding="utf-8")
    with pytest.raises(ValueError, match="item_id mismatch"):
        decode_blind_sheet(sheet_path, tampered_key)


def test_prompt_splitter_and_rubric_formatter() -> None:
    """Helpers handle normal `\\nSoru:` prompts as well as prompts without marker."""
    src, q = split_prompt_sources_and_question("[Kaynak 1]\nMetin\n\nSoru: Nedir?")
    assert src == "[Kaynak 1]\nMetin"
    assert q == "Nedir?"
    assert split_prompt_sources_and_question("Soru: Tek soru") == ("", "Tek soru")
    assert split_prompt_sources_and_question("Ham metin") == ("", "Ham metin")
    assert format_rubric_items(["Bir", "Iki"]) == "1) Bir\n2) Iki"
    assert format_rubric_items(None) == ""


def test_committed_calibration_artifacts_and_guide_examples() -> None:
    """Committed JSONL/SHA-256, smoke CSV, and 5 non-calibration guide examples match invariants."""
    raw_bytes = CALIBRATION_JSONL.read_bytes()
    assert b"\r\n" not in raw_bytes, "JSONL must use LF endings"
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    pinned_line = CALIBRATION_SHA.read_text(encoding="utf-8").strip()
    assert pinned_line == f"{actual_sha}  {CALIBRATION_JSONL.name}"

    cal_items = load_route_items(CALIBRATION_JSONL)
    assert len(cal_items) == 100
    assert Counter(it.difficulty for it in cal_items) == {"easy": 25, "medium": 25, "hard": 50}
    cal_ids = {it.item_id for it in cal_items}
    cal_tpls = {it.template_id for it in cal_items}

    # Smoke sample CSV has zero leaked model/tier identifiers
    smoke_text = SMOKE_SAMPLE_CSV.read_text(encoding="utf-8")
    for pat in (
        r"\bgemma-4-31b\b",
        r"\bqwen3\.8-flash-next\b",
        r"\bglm-5\.3\b",
        r"\bsmall\b",
        r"\bmedium\b",
        r"\blarge\b",
    ):
        assert not re.search(pat, smoke_text, flags=re.IGNORECASE)

    # All 5 worked examples in guide exist in train, are comparison, and are OUTSIDE cal100
    guide_text = GUIDE_MD.read_text(encoding="utf-8")
    worked_ids = sorted(
        set(re.findall(r"### Örnek \d+ — .*?\(`(rb1-cmp-\d{3}-\d{2})`", guide_text))
    )
    assert len(worked_ids) == 5
    splits = split_route_items(load_route_items(DATASET_PATH), seed=42)
    train_by_id = {it.item_id: it for it in splits.train}
    for wid in worked_ids:
        assert wid in train_by_id
        assert train_by_id[wid].package == "comparison"
        assert wid not in cal_ids
        assert train_by_id[wid].template_id not in cal_tpls


def test_build_cli_writes_verified_calibration_file(tmp_path: Path) -> None:
    """CLI entrypoint produces a 100-item JSONL + sibling `.sha256` with LF endings."""
    out_path = tmp_path / "cal_cli.jsonl"
    rc = build_main(
        [
            "--dataset",
            str(DATASET_PATH),
            "--manifest",
            str(MANIFEST_PATH),
            "--out",
            str(out_path),
            "--seed",
            "42",
        ]
    )
    assert rc == 0
    assert out_path.read_bytes() == CALIBRATION_JSONL.read_bytes()
    assert out_path.with_suffix(".sha256").exists()


def test_require_complete_rejects_partial_item_before_writing(tmp_path: Path) -> None:
    """An item with any missing tier or repeat must fail before either CSV is opened."""
    item = _make_comparison_item("cmp-01", template_id="t", source_group_id="s", difficulty="easy")
    cal = tmp_path / "cal.jsonl"
    write_calibration_jsonl([item], cal)
    store = ImmutableParquetStore(tmp_path / "store")
    for tier in ("small", "medium", "large"):
        store.put(
            OutputRecord(
                content_hash=hashlib.sha256(tier.encode()).hexdigest(),
                item_id=item.item_id,
                tier=tier,
                model_name="test",
                model_revision="rev",
                sampling_params_json="{}",
                repeat_idx=0,
                response_text="ok",
                tokens_in=1,
                tokens_out=1,
                latency_ms=1,
            )
        )
    sheet = tmp_path / "blind.csv"
    key = tmp_path / "private.csv"
    with pytest.raises(ValueError, match="cmp-01.*large.*1"):
        export_comparison_labeling_sheet(
            cal, store.root_dir, sheet, key, repeats=(0, 1), require_complete=True
        )
    assert not sheet.exists() and not key.exists()
    assert (
        export_comparison_labeling_sheet(
            cal, store.root_dir, sheet, key, repeats=(0,), require_complete=True
        ).total_rows
        == 3
    )
    assert not sheet.read_bytes().startswith(codecs.BOM_UTF8)
    assert not key.read_bytes().startswith(codecs.BOM_UTF8)


def test_bom_round_trip_and_analysis(tmp_path: Path) -> None:
    """Multiline Turkish CSVs round-trip through the CLI, decoder and calibration analyzer."""
    item = _make_comparison_item("cmp-02", template_id="t", source_group_id="s", difficulty="hard")
    cal = tmp_path / "cal.jsonl"
    write_calibration_jsonl([item], cal)
    store = ImmutableParquetStore(tmp_path / "store")
    answer = 'İçerik, "örnek"\nİkinci satır'
    store.put(
        OutputRecord(
            content_hash="a" * 64,
            item_id=item.item_id,
            tier="large",
            model_name="test",
            model_revision="rev",
            sampling_params_json="{}",
            repeat_idx=0,
            response_text=answer,
            tokens_in=1,
            tokens_out=1,
            latency_ms=1,
        )
    )
    blind = tmp_path / "blind.csv"
    key = tmp_path / "private.csv"
    assert (
        export_main(
            [
                "--calibration",
                str(cal),
                "--store",
                str(store.root_dir),
                "--repeats",
                "0",
                "--out",
                str(blind),
                "--key-out",
                str(key),
                "--excel-bom",
            ]
        )
        == 0
    )
    assert blind.read_bytes().startswith(codecs.BOM_UTF8)
    assert key.read_bytes().startswith(codecs.BOM_UTF8)
    (row,) = decode_blind_sheet(blind, key)
    assert row["yanit"] == answer
    assert row["row_id"] == "CAL-0001"
    assert "\n" in row["kaynaklar"] and "\n" in row["rubrik_maddeleri"]
    with blind.open(encoding="utf-8-sig", newline="") as f:
        (original,) = csv.DictReader(f, strict=True)
    original.update(R1="1", R2="0", genel_puan="50")
    human = tmp_path / "human.csv"
    with human.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(original))
        writer.writeheader()
        writer.writerow(original)
    records = tmp_path / "judge.jsonl"
    records.write_text(
        json.dumps(
            dict(
                row_id="CAL-0001",
                item_id="cmp-02",
                overall_score=50,
                criteria=[dict(index=1, score=1), dict(index=2, score=0)],
            )
        )
        + "\n",
        encoding="utf-8",
    )
    report = analyze_calibration(human, records, key_path=key)
    assert report.n_rows == 1 and report.per_tier_bias["large"].mae == 0
