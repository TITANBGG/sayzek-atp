"""TDD tests for Kart F: numbered classification options in TR-RouteBench v1_draft3."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
V2_SHA256 = "3b465a0739aa1eb22452dd11cc312d7b0cc02827645af9883f3afca73f07a635"


def test_parse_and_format_classification_options_unit(tmp_path: Path) -> None:
    """Deterministic parser/formatter converts `Seçenekler:` to `1) ...  2) ...` safely."""
    from scripts.format_classification_v1_draft3 import (
        format_classification_prompt,
        parse_classification_options,
        parse_numbered_options,
        transform_dataset_to_v1_draft3,
    )

    parsed = parse_classification_options(
        "Seçenekler: Bütçe Artışı, Bütçe Kesintisi, Revizyon Talebi, Onay veya Red."
    )
    assert parsed == [
        "Bütçe Artışı",
        "Bütçe Kesintisi",
        "Revizyon Talebi",
        "Onay",
        "Red",
    ]

    sample_prompt = (
        "İlk satır yönergesi.\n"
        "Seçenekler: Bütçe Artışı, Bütçe Kesintisi, Revizyon Talebi, Onay veya Red.\n"
        "Metin: Revizyon talebi reddedildi."
    )
    formatted_prompt, opts = format_classification_prompt(sample_prompt, "Red")
    assert opts == parsed
    lines = formatted_prompt.splitlines()
    assert lines[0] == "İlk satır yönergesi."
    assert lines[1] == (
        "Seçenekler: 1) Bütçe Artışı  2) Bütçe Kesintisi  3) Revizyon Talebi  4) Onay  5) Red"
    )
    assert lines[2] == "Metin: Revizyon talebi reddedildi."
    assert parse_numbered_options(lines[1]) == parsed

    # Missing gold_answer in options must raise.
    with pytest.raises(ValueError, match="gold_answer"):
        format_classification_prompt(sample_prompt, "Bilinmeyen")

    # Missing Seçenekler line must raise.
    with pytest.raises(ValueError, match="Seçenekler"):
        format_classification_prompt("Metin: test", "Red")

    # Non-final " veya " ambiguity must raise.
    with pytest.raises(ValueError, match="veya"):
        parse_classification_options("Seçenekler: A veya B, C veya D.")

    # Refuse in-place overwrite.
    dummy_src = tmp_path / "src.jsonl"
    dummy_src.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="archive"):
        transform_dataset_to_v1_draft3(dummy_src, dummy_src)

    # Preserve non-classification records verbatim when transforming.
    cls_row = {
        "item_id": "cls-1",
        "package": "classification",
        "prompt": sample_prompt,
        "gold_answer": "Red",
        "scorer_type": "label",
        "template_id": "t1",
        "source_group_id": "g1",
    }
    num_line = json.dumps(
        {
            "item_id": "num-1",
            "package": "numeric",
            "prompt": "2+2?",
            "gold_answer": "4",
            "scorer_type": "numeric",
            "template_id": "t2",
            "source_group_id": "g2",
        },
        ensure_ascii=False,
    )
    src = tmp_path / "in.jsonl"
    dst = tmp_path / "out.jsonl"
    src.write_bytes((json.dumps(cls_row, ensure_ascii=False) + "\n" + num_line + "\n").encode())
    summary = transform_dataset_to_v1_draft3(src, dst)
    assert summary["classification_transformed"] == 1
    assert summary["non_classification_preserved"] == 1
    out_lines = dst.read_text(encoding="utf-8").splitlines()
    assert out_lines[1] == num_line


def test_v1_draft3_dataset_integrity_and_split_preservation() -> None:
    """Generated v1_draft3 preserves archive, non-cls bytes, 492/492 gold match, and splits."""
    from scripts.format_classification_v1_draft3 import parse_numbered_options

    v2_path = REPO_ROOT / "data/routebench/v1_draft2.jsonl"
    v3_path = REPO_ROOT / "data/routebench/v1_draft3.jsonl"
    m2_path = REPO_ROOT / "data/routebench/split_manifest_v1_draft2.json"
    m3_path = REPO_ROOT / "data/routebench/split_manifest_v1_draft3.json"
    tv2_path = REPO_ROOT / "data/routebench/train_val_1768_v1_draft2.jsonl"
    tv3_path = REPO_ROOT / "data/routebench/train_val_1768_v1_draft3.jsonl"
    old_cfg_path = REPO_ROOT / "configs/experiments/routebench-v1-draft2-trainval-think.yaml"
    cfg_path = REPO_ROOT / "configs/experiments/routebench-v1-draft3-trainval-think.yaml"

    assert hashlib.sha256(v2_path.read_bytes()).hexdigest() == V2_SHA256
    assert v3_path.exists()
    raw_v3 = v3_path.read_bytes()
    assert b"\r\n" not in raw_v3

    v2_lines = v2_path.read_text(encoding="utf-8").splitlines()
    v3_lines = v3_path.read_text(encoding="utf-8").splitlines()
    assert len(v2_lines) == len(v3_lines) == 2944

    cls_count = 0
    for ln2, ln3 in zip(v2_lines, v3_lines, strict=True):
        d2 = json.loads(ln2)
        d3 = json.loads(ln3)
        if d2["package"] != "classification":
            assert ln2 == ln3
            continue

        cls_count += 1
        for key in d2:
            if key != "prompt":
                assert d3[key] == d2[key]

        p2_lines = d2["prompt"].splitlines()
        p3_lines = d3["prompt"].splitlines()
        assert len(p2_lines) == len(p3_lines)
        diff_idxs = [i for i, (a, b) in enumerate(zip(p2_lines, p3_lines, strict=True)) if a != b]
        assert len(diff_idxs) == 1
        sec_idx = diff_idxs[0]
        assert p2_lines[sec_idx].startswith("Seçenekler:")
        assert p3_lines[sec_idx].startswith("Seçenekler: 1) ")
        assert " veya " not in p3_lines[sec_idx]
        opts = parse_numbered_options(p3_lines[sec_idx])
        assert d3["gold_answer"] in opts

    assert cls_count == 492

    m2 = json.loads(m2_path.read_text(encoding="utf-8"))
    m3 = json.loads(m3_path.read_text(encoding="utf-8"))
    assert m3["counts"] == m2["counts"] == {"train": 1456, "val": 312, "test": 1176}
    assert m3["membership_sha256"] == m2["membership_sha256"]
    assert m3["dataset_sha256"] == hashlib.sha256(raw_v3).hexdigest()

    assert tv3_path.exists()
    assert b"\r\n" not in tv3_path.read_bytes()
    tv2_items = [json.loads(ln) for ln in tv2_path.read_text(encoding="utf-8").splitlines() if ln]
    tv3_items = [json.loads(ln) for ln in tv3_path.read_text(encoding="utf-8").splitlines() if ln]
    assert len(tv3_items) == 1768
    assert [it["item_id"] for it in tv3_items] == [it["item_id"] for it in tv2_items]
    tv3_cls = [it for it in tv3_items if it["package"] == "classification"]
    assert len(tv3_cls) == 296
    for it in tv3_cls:
        sec_line = next(ln for ln in it["prompt"].splitlines() if ln.startswith("Seçenekler:"))
        assert sec_line.startswith("Seçenekler: 1) ")
        assert it["gold_answer"] in parse_numbered_options(sec_line)

    assert not old_cfg_path.exists()
    assert cfg_path.exists()
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    assert cfg["experiment_id"] == "routebench-v1-draft3-trainval-think"
    assert cfg["data_version"] == "tr-routebench-v1-draft3-trainval1768"
    assert cfg["data_path"] == "data/routebench/train_val_1768_v1_draft3.jsonl"
