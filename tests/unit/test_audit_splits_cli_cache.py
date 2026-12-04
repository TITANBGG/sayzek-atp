"""CLI tests for `scripts/audit_splits.py --kind cache` (Faz 2.7 / T03)."""

import json
from pathlib import Path

from scripts.audit_splits import main as audit_cli_main

from sayzek.sim.cache_splits import CachePair


def _pair(pair_id: str, component: int, *, query_a: str | None = None) -> CachePair:
    return CachePair(
        pair_id=pair_id,
        category="paraphrase",
        label="positive",
        query_a=query_a or f"{pair_id} {component * 7919:x} alfa {component * 104729:x}",
        query_b=f"{component * 1299709:x} beta {pair_id[::-1]} {component * 15485863:x}",
        template_id=f"tpl-{component}",
        source_group_id=f"grp-{pair_id}",
    )


def _write(path: Path, pairs: list[CachePair]) -> None:
    path.write_text("".join(p.model_dump_json() + "\n" for p in pairs), encoding="utf-8")


def test_split_input_writes_splits_manifest_and_reports(tmp_path: Path) -> None:
    src = tmp_path / "pairs.jsonl"
    _write(src, [_pair(f"p{c:02d}-{k}", c) for c in range(40) for k in range(2)])
    out = tmp_path / "out"

    code = audit_cli_main(
        ["--kind", "cache", "--split-input", str(src), "--out-dir", str(out), "--mode", "pilot"]
    )

    assert code == 0
    for name in ("dev.jsonl", "val.jsonl", "test.jsonl", "split_manifest.json"):
        assert (out / name).exists()
    report = json.loads((out / "split_audit_report.json").read_text(encoding="utf-8"))
    assert report["passed"] is True
    assert sum(report["counts"].values()) == 80
    assert "CacheBench" in (out / "split_audit_report.md").read_text(encoding="utf-8")


def test_audit_dir_with_leak_returns_one(tmp_path: Path) -> None:
    shared = "Faturamın son ödeme tarihi ne zaman?"
    _write(tmp_path / "dev.jsonl", [_pair("a", 1, query_a=shared)])
    _write(tmp_path / "val.jsonl", [_pair("b", 2)])
    _write(tmp_path / "test.jsonl", [_pair("c", 3, query_a=shared)])

    code = audit_cli_main(["--kind", "cache", "--audit-dir", str(tmp_path), "--mode", "pilot"])

    assert code == 1
    report = json.loads((tmp_path / "split_audit_report.json").read_text(encoding="utf-8"))
    assert len(report["exact_duplicates"]) == 1
    assert shared not in (tmp_path / "split_audit_report.json").read_text(encoding="utf-8")
