"""Keep docs/compat-matrix.md in sync with the error codes the gateway can return (AUD-DOC-01)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ERROR_SOURCES = [
    *sorted((ROOT / "src" / "sayzek" / "gateway").glob("*.py")),
    ROOT / "src" / "sayzek" / "cascade" / "engine.py",
]
CODE_PATTERN = re.compile(r"""(?:\bcode=|self\.code = )"([a-z_]+)\"""")


def _emitted_error_codes() -> set[str]:
    codes: set[str] = set()
    for path in ERROR_SOURCES:
        codes.update(CODE_PATTERN.findall(path.read_text(encoding="utf-8")))
    return codes


def test_error_code_scan_finds_known_codes() -> None:
    codes = _emitted_error_codes()
    assert {"invalid_api_key", "upstream_timeout", "invalid_tool_calls"} <= codes


def test_every_gateway_error_code_is_documented_in_compat_matrix() -> None:
    matrix = (ROOT / "docs" / "compat-matrix.md").read_text(encoding="utf-8")
    missing = sorted(code for code in _emitted_error_codes() if f"`{code}`" not in matrix)
    assert missing == [], f"error codes missing from docs/compat-matrix.md: {missing}"
