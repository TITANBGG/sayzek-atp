"""Guard the single frozen router export against any replay drift."""

from pathlib import Path

import pytest
from scripts.export_finalist import check_decisions, read_finalist


def test_equality_requires_244_exact_rows(tmp_path: Path) -> None:
    saved = {str(i): ["small", 0.5] for i in range(244)}
    check_decisions(saved, dict(saved))
    for row in (["large", 0.5], ["small", 0.5000000000000001]):
        with pytest.raises(ValueError, match="mismatch"):
            check_decisions(saved, {**saved, "1": row})
    with pytest.raises(ValueError, match="mismatch"):
        check_decisions({}, {})
    path = tmp_path / "finalist.json"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA"):
        read_finalist(path)
