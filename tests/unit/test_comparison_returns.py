"""Returned D1/D2 blind sheets are checked against the untouched original before any kappa."""

import json
from pathlib import Path

import pytest
from scripts import check_comparison_returns as returns

HEADER = ["row_id", "item_id", "soru", "kaynaklar", "rubrik_maddeleri", "yanit"]
HEADER += ["R1", "R2", "R3", "genel_puan", "not"]


def _write(path: Path, rows: list[list[str]], *, delimiter: str = ",", eol: str = "\n") -> Path:
    def cell(value: str) -> str:
        return '"' + value.replace('"', '""') + '"'

    lines = [delimiter.join(cell(v) for v in row) for row in [HEADER, *rows]]
    path.write_bytes(("\ufeff" + eol.join(lines) + eol).encode())
    return path


def _original(root: Path) -> Path:
    return _write(
        root / "original.csv",
        [
            [
                "CAL-0001",
                "cmp-1",
                "Soru?",
                "K1",
                "1) a\n2) b",
                "uzun\nyanıt",
                "",
                "",
                "N/A",
                "",
                "",
            ],
            ["CAL-0002", "cmp-1", "Soru?", "K1", "1) a\n2) b", "=kısa", "", "", "N/A", "", ""],
            ["CAL-0003", "cmp-2", "S2", "K2", "1) a\n2) b\n3) c", "x", "", "", "", "", ""],
        ],
    )


def _filled(cells: list[tuple[str, str, str]], scores: tuple[str, str, str]) -> list[list[str]]:
    base = [
        ["CAL-0001", "cmp-1", "Soru?", "K1", "1) a\n2) b", "uzun\nyanıt"],
        ["CAL-0002", "cmp-1", "Soru?", "K1", "1) a\n2) b", "=kısa"],
        ["CAL-0003", "cmp-2", "S2", "K2", "1) a\n2) b\n3) c", "x"],
    ]
    return [[*b, *c, s, ""] for b, c, s in zip(base, cells, scores, strict=True)]


def test_excel_semicolon_crlf_and_blank_overall_score_are_accepted(tmp_path: Path) -> None:
    original = _original(tmp_path)
    returned = _write(
        tmp_path / "d1.csv",
        _filled([("1", "0", "N/A"), ("1", "1", "N/A"), ("1", "0", "0")], ("", "100", "")),
        delimiter=";",
        eol="\r\n",
    )
    returned.write_bytes(returned.read_bytes().replace(b"\n2)", b"\r\n2)"))
    rows = returns.validate_return(original, returned)
    assert [r.row_id for r in rows.values()] == ["CAL-0001", "CAL-0002", "CAL-0003"]
    assert rows["CAL-0001"].cells == (1, 0) and rows["CAL-0001"].score == 50
    assert rows["CAL-0003"].score == 33
    # Length comes from the original sheet, never from the spreadsheet round trip.
    assert rows["CAL-0001"].response_chars == len("uzun\nyanıt")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda r: r[1].__setitem__(5, "#NAME?"), r"CAL-0002.*yanit"),
        (lambda r: r[0].__setitem__(8, "0"), r"CAL-0001.*N/A"),
        (lambda r: r[2].__setitem__(8, ""), r"CAL-0003.*R3"),
        (lambda r: r[0].__setitem__(9, "40"), r"CAL-0001.*genel_puan"),
        (lambda r: r.pop(), r"row_id"),
        (lambda r: r.append(list(r[0])), r"[Dd]uplicate"),
    ],
)
def test_changed_or_incomplete_returns_are_rejected(
    tmp_path: Path, change: object, message: str
) -> None:
    original = _original(tmp_path)
    rows = _filled([("1", "0", "N/A"), ("1", "1", "N/A"), ("1", "0", "0")], ("", "", ""))
    change(rows)  # type: ignore[operator]
    with pytest.raises(ValueError, match=message):
        returns.validate_return(original, _write(tmp_path / "d1.csv", rows))


def test_column_changes_are_rejected(tmp_path: Path) -> None:
    original = _original(tmp_path)
    returned = tmp_path / "d1.csv"
    returned.write_text("row_id,item_id\nCAL-0001,cmp-1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="columns"):
        returns.validate_return(original, returned)


def test_human_agreement_hand_computed(tmp_path: Path) -> None:
    original = _original(tmp_path)
    d1 = _write(
        tmp_path / "d1.csv",
        _filled([("1", "1", "N/A"), ("0", "0", "N/A"), ("1", "1", "0")], ("", "", "")),
    )
    d2 = _write(
        tmp_path / "d2.csv",
        _filled([("1", "1", "N/A"), ("0", "1", "N/A"), ("1", "1", "1")], ("", "", "")),
    )
    rep = returns.human_agreement(original, d1, d2)
    assert rep.n_rows == 3 and rep.n_cells == 7
    # pass80: d1 = [T, F, F], d2 = [T, F, T]; po = 2/3, pe = 1/3*2/3 + 2/3*1/3 = 4/9.
    assert rep.pass80_kappa == pytest.approx((2 / 3 - 4 / 9) / (1 - 4 / 9))
    # cells: d1 = 1100110, d2 = 1101111 -> po = 5/7, pe = (4*6 + 3*1) / 49.
    assert rep.criterion_kappa == pytest.approx((5 / 7 - 27 / 49) / (1 - 27 / 49))


def test_cli_check_and_agreement(tmp_path: Path) -> None:
    original = _original(tmp_path)
    filled = _filled([("1", "1", "N/A"), ("0", "0", "N/A"), ("1", "1", "0")], ("", "", ""))
    d1 = _write(tmp_path / "d1.csv", filled)
    d2 = _write(tmp_path / "d2.csv", filled)
    out = tmp_path / "agreement.json"
    assert returns.main(["check", "--original", str(original), "--returned", str(d1)]) == 0
    args = ["agreement", "--original", str(original), "--d1", str(d1), "--d2", str(d2)]
    assert returns.main([*args, "--out-json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["criterion_kappa"] == pytest.approx(1)
    d1.write_text(d1.read_text(encoding="utf-8-sig").replace("=kısa", "kısa"), encoding="utf-8")
    assert returns.main(["check", "--original", str(original), "--returned", str(d1)]) == 1
