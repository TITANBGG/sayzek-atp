"""T10 (Faz 2.9): every threat in docs/threat-model.md maps to a control and existing tests."""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
THREAT_MODEL = REPO_ROOT / "docs" / "threat-model.md"
_ROW = re.compile(r"^\| (T\d+) \|(.*)\|$", re.M)
_TEST_REF = re.compile(r"`(tests/[\w/]+\.py)::(test_\w+)`")


def _rows() -> list[tuple[str, list[str]]]:
    text = THREAT_MODEL.read_text(encoding="utf-8")
    return [(tid, [c.strip() for c in body.split("|")]) for tid, body in _ROW.findall(text)]


def test_threats_are_numbered_consecutively() -> None:
    ids = [tid for tid, _ in _rows()]
    assert ids, "threat table not found"
    assert ids == [f"T{i}" for i in range(1, len(ids) + 1)]


def test_every_threat_has_a_control_and_existing_tests() -> None:
    for tid, cells in _rows():
        threat, control, tests = cells[0], cells[1], cells[2]
        assert threat and control, f"{tid}: threat and control must be filled"
        refs = _TEST_REF.findall(tests)
        assert refs, f"{tid}: no test reference"
        for path, name in refs:
            source = REPO_ROOT / path
            assert source.is_file(), f"{tid}: {path} missing"
            pattern = rf"^(async )?def {name}\("
            assert re.search(pattern, source.read_text(encoding="utf-8"), re.M), (
                f"{tid}: {path}::{name} not defined"
            )
