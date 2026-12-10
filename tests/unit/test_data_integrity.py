"""Pinned SHA-256 digests of hashed datasets (AUD-TST-02) and LF line endings (AUD-RES-07)."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# Each digest is quoted from the document that pins it; a mismatch means the data changed.
PINNED_SHA256 = {
    # data/routebench/DATASHEET.md ("Taslak SHA-256", arşivlenen ilk sürüm)
    "data/routebench/v1_draft.jsonl": (
        "21a291e3304a6a099b112048f492b3515f74d602bf6c42319199c8924732c725"
    ),
    # data/routebench/DATASHEET.md ("Taslak SHA-256 (`v1_draft2.jsonl`)", arşivlenen önceki sürüm)
    "data/routebench/v1_draft2.jsonl": (
        "3b465a0739aa1eb22452dd11cc312d7b0cc02827645af9883f3afca73f07a635"
    ),
    # data/routebench/DATASHEET.md ("Taslak SHA-256 (`v1_draft3.jsonl`)", Kart F sonrası)
    "data/routebench/v1_draft3.jsonl": (
        "26989d6196e03b58018bb5d47418aa38cf2b78c9e98ab38ebdbfbc97863350c7"
    ),
    # data/routebench/DATASHEET.md ("Taslak SHA-256 (`v1_draft4.jsonl`)", extraction altın kapsamı)
    "data/routebench/v1_draft4.jsonl": (
        "170cf5574ea9f300de6cfbc3dc479d954d49a5e74736fc8de9b1a8a14f88737f"
    ),
    # PREREG.md (cache evaluation input record)
    "data/cache_eval/pairs_v1.jsonl": (
        "79bc786f258931f8a12bb2675277d2854c3460472451c213e8858de6b9230454"
    ),
}


@pytest.mark.parametrize(("rel_path", "expected"), sorted(PINNED_SHA256.items()))
def test_pinned_dataset_sha256(rel_path: str, expected: str) -> None:
    data = (REPO_ROOT / rel_path).read_bytes()
    assert hashlib.sha256(data).hexdigest() == expected


def test_tracked_jsonl_files_use_lf_line_endings() -> None:
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.jsonl"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout.split(b"\0")
    paths = [REPO_ROOT / p.decode("utf-8") for p in tracked if p]
    assert paths, "no tracked JSONL files found"
    crlf = [str(p.relative_to(REPO_ROOT)) for p in paths if b"\r\n" in p.read_bytes()]
    assert crlf == []
