"""Tests for the ADR-009 evaluation tool (decision rule and one-shot test guard)."""

import hashlib
import json
from pathlib import Path
from typing import Any

from scripts.morph_eval import PairOutcome, decide, main, pairwise_mcnemar, summarize


def _summary(catch: int, n_trap: int, veto: int, n_same: int) -> dict[str, Any]:
    traps = [PairOutcome(f"t{i}", "D1", "kisi", "tuzak", (), i < catch) for i in range(n_trap)]
    same = [
        PairOutcome(f"s{i}", "D1", "yazim_farki", "ayni_anlam", (), i < veto) for i in range(n_same)
    ]
    return summarize(traps + same)


def _outcomes(catch: list[bool], veto: list[bool]) -> list[PairOutcome]:
    return [PairOutcome(f"t{i}", "D1", "kisi", "tuzak", (), v) for i, v in enumerate(catch)] + [
        PairOutcome(f"s{i}", "D2", "yeniden_ifade", "ayni_anlam", (), v) for i, v in enumerate(veto)
    ]


def test_outcome_correctness() -> None:
    assert PairOutcome("a", "D1", "kisi", "tuzak", (), True).correct
    assert not PairOutcome("a", "D1", "kisi", "ayni_anlam", (), True).correct


def test_decide_prefers_cheaper_when_not_significantly_worse() -> None:
    outcomes = {
        "lightweight_rule": _outcomes([True] * 58 + [False] * 2, [True] * 10 + [False] * 15),
        "zeyrek": _outcomes([True] * 60, [True] * 10 + [False] * 15),
        "zemberek": _outcomes([True] * 60, [True] * 10 + [False] * 15),
    }
    summaries = {n: summarize(o) for n, o in outcomes.items()}
    decision = decide(
        summaries,
        pairwise_mcnemar(outcomes, "tuzak"),
        pairwise_mcnemar(outcomes, "ayni_anlam"),
    )
    assert decision["leader"] == "zeyrek"
    assert decision["chosen"] == "lightweight_rule"
    assert decision["adequate"]


def test_decide_drops_significantly_worse_and_uses_preservation() -> None:
    outcomes = {
        "lightweight_rule": _outcomes([True] * 30 + [False] * 30, [False] * 25),
        "zeyrek": _outcomes([True] * 60, [True] * 25),
        "zemberek": _outcomes([True] * 60, [False] * 25),
    }
    summaries = {n: summarize(o) for n, o in outcomes.items()}
    decision = decide(
        summaries,
        pairwise_mcnemar(outcomes, "tuzak"),
        pairwise_mcnemar(outcomes, "ayni_anlam"),
    )
    assert decision["candidates"] == ["zeyrek", "zemberek"]
    assert decision["chosen"] == "zemberek"


def test_decide_flags_inadequate_catch() -> None:
    summaries = {"lightweight_rule": _summary(20, 60, 0, 25)}
    decision = decide(summaries, [], [])
    assert decision["chosen"] == "lightweight_rule"
    assert not decision["adequate"]


def _write_root(tmp_path: Path, *, recorded_hash: str | None = None) -> Path:
    pairs = [
        {
            "pair_id": "X-1",
            "author": "D1",
            "kategori": "olumsuzluk",
            "tur": "tuzak",
            "cumle_1": "Dosyayı sil",
            "cumle_2": "Dosyayı silme",
            "flags": [],
        },
        {
            "pair_id": "X-2",
            "author": "D2",
            "kategori": "yazim_farki",
            "tur": "ayni_anlam",
            "cumle_1": "Faturamı ödedim",
            "cumle_2": "faturami odedim",
            "flags": ["ornek_ortusmesi"],
        },
    ]
    for split in ("dev", "test"):
        path = tmp_path / "data" / "cache_eval" / split / "pairs.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text("".join(json.dumps(p) + "\n" for p in pairs), encoding="utf-8")
    test_file = tmp_path / "data" / "cache_eval" / "test" / "pairs.jsonl"
    digest = recorded_hash or hashlib.sha256(test_file.read_bytes()).hexdigest()
    (tmp_path / "PREREG.md").write_text(f"- `test/pairs.jsonl`: `{digest}`\n", encoding="utf-8")
    (tmp_path / "scripts").mkdir()
    for name in ("bench_morph_analyzers.py", "morph_eval.py"):
        (tmp_path / "scripts" / name).write_text("# stub\n", encoding="utf-8")
    return tmp_path


def test_test_split_runs_once(tmp_path: Path) -> None:
    root = _write_root(tmp_path)
    argv = [
        "--split",
        "test",
        "--root",
        str(root),
        "--analyzers",
        "lightweight_rule",
        "--repeats",
        "1",
    ]
    assert main(argv) == 0
    report = json.loads((root / "data/cache_eval/reports/morph_test_v1.json").read_text("utf-8"))
    lw = report["analyzers"]["lightweight_rule"]
    assert lw["trap_catch"]["k"] == 1
    assert lw["false_veto"]["k"] == 0
    assert lw["excluding_ornek_ortusmesi"]["false_veto"]["n"] == 0
    assert report["decision"]["chosen"] == "lightweight_rule"
    assert main(argv) == 1  # second run refused


def test_test_split_refuses_hash_mismatch(tmp_path: Path) -> None:
    root = _write_root(tmp_path, recorded_hash="0" * 64)
    assert main(["--split", "test", "--root", str(root), "--analyzers", "lightweight_rule"]) == 1
    assert not (root / "data/cache_eval/reports/morph_test_v1.json").exists()


def test_dev_split_can_rerun(tmp_path: Path) -> None:
    root = _write_root(tmp_path)
    argv = [
        "--split",
        "dev",
        "--root",
        str(root),
        "--analyzers",
        "lightweight_rule",
        "--repeats",
        "1",
    ]
    assert main(argv) == 0
    assert main(argv) == 0
