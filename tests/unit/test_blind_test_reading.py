"""Tests for the blind reading of the test golds; every question here is invented."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest
from scripts import blind_test_reading as btr


def _row(item_id: str, package: str, gold: str, group: str = "g1", **extra: Any) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "package": package,
        "prompt": f"soru {item_id}",
        "gold_answer": gold,
        "template_id": f"t-{group}",
        "source_group_id": group,
        "difficulty": "hard",
        "rubric": ["SECRET"],
        **extra,
    }


def _agent(item_id: str = "a1") -> dict[str, Any]:
    trace = [{"name": "oku", "arguments": {"no": "7"}}, {"name": "yaz", "arguments": {}}]
    return _row(
        item_id,
        "agent",
        json.dumps({"expected_tool_trace": trace, "expected_final_state": {}}),
        agent_spec={"tools": [{"type": "function"}], "expected_tool_trace": trace},
    )


def _reading(answer: str, other: str = "") -> dict[str, str]:
    return {"item_id": "x", "cevap": answer, "savunulabilir_diger": other, "not": ""}


LABELS = _row("c1", "classification", "Red", prompt="Seçenekler: 1) Kabul  2) Red\nMetin: ...")


def test_test_rows_leaves_out_train_validation_and_extraction() -> None:
    seen = _row("n1", "numeric", "1", group="g0")
    rows = btr.test_rows([_row("n2", "numeric", "2"), seen, _row("e1", "extraction", "x")], [seen])
    assert [row["item_id"] for row in rows] == ["n2"]


def test_test_rows_refuses_a_group_shared_with_train() -> None:
    seen = _row("n1", "numeric", "1")
    with pytest.raises(ValueError, match="shared"):
        btr.test_rows([seen, _row("n2", "numeric", "2")], [seen])


def test_blind_row_gives_only_text_and_tools() -> None:
    assert set(btr.blind_row(LABELS)) == {"item_id", "prompt"}
    blind = btr.blind_row(_agent())
    assert set(blind) == {"item_id", "prompt", "tools"}
    assert "expected" not in json.dumps(blind)


@pytest.mark.parametrize(
    ("row", "reading", "verdict"),
    [
        (_row("n", "numeric", "12.50"), _reading("12.5"), "ayni"),
        (_row("n", "numeric", "12.50"), _reading("12.5", "14"), "belirsiz"),
        (_row("n", "numeric", "12.50"), _reading("14", "12.5"), "belirsiz"),
        (_row("n", "numeric", "12.50"), _reading("14", "15"), "farkli"),
        (LABELS, _reading("2"), "ayni"),
        (LABELS, _reading("1"), "farkli"),
        (_agent(), _reading('oku {"no":"7"}'), "ayni"),
        (_agent(), _reading('yaz {"no":"7"}', 'oku {"no":"7"}'), "belirsiz"),
        (_agent(), _reading('oku {"no":"8"}'), "farkli"),
    ],
)
def test_compare_row(row: dict[str, Any], reading: dict[str, str], verdict: str) -> None:
    assert btr.compare_row(row, reading)["verdict"] == verdict


def test_compare_needs_one_answer_per_question() -> None:
    with pytest.raises(ValueError, match="differ"):
        btr.compare([_row("n1", "numeric", "1")], [_reading("1")])


def test_golds_stay_closed_until_the_answers_are_committed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent, train = tmp_path / "p.jsonl", tmp_path / "t.jsonl"
    parent.write_text(json.dumps(_row("n1", "numeric", "5")) + "\n", encoding="utf-8")
    train.write_text("", encoding="utf-8")
    with (tmp_path / "okuma_numeric.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, btr.READING_FIELDS)
        writer.writeheader()
        writer.writerow({**_reading("5"), "item_id": "n1"})
    out = tmp_path / "out"
    args = ["--parent", str(parent), "--train-val", str(train), "--package", "numeric"]
    args += ["--readings", str(tmp_path), "--out-dir", str(out)]
    monkeypatch.setattr(btr, "_is_committed", lambda _: False)
    for command in ("reveal", "compare"):
        with pytest.raises(ValueError, match="Commit"):
            btr.main([command, *args])
    assert not out.exists()

    monkeypatch.setattr(btr, "_is_committed", lambda _: True)
    btr.main(["compare", *args])
    record = json.loads((out / "denetim_numeric.jsonl").read_text(encoding="utf-8"))
    assert record["verdict"] == "ayni"
