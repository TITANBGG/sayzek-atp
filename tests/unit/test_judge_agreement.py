"""Hand-computed comparisons for the ADR-010 human calibration gate."""

import json
from pathlib import Path

import pytest
from scripts import analyze_judge_calibration as analyzer


def example(root: Path, n: int = 4) -> tuple[Path, Path, Path]:
    human = root / "human.csv"
    scores = root / "scores.jsonl"
    key = root / "key.csv"
    with human.open("w") as h, scores.open("w") as s, key.open("w") as k:
        h.write("row_id,item_id,yanit,R1,R2,R3,genel_puan\n")
        k.write("row_id,item_id,tier\n")
        for i in range(n):
            a, b = ["00", "10", "11", "11"][i % 4]
            c, d = ["00", "11", "01", "11"][i % 4]
            h.write(f"{i},item,reply,{a},{b},N/A,{50 * (int(a) + int(b))}\n")
            k.write(f"{i},item,small\n")
            s.write(
                json.dumps(
                    {
                        "row_id": str(i),
                        "overall_score": 50 * (int(c) + int(d)),
                        "criteria": [{"index": 2, "score": int(d)}, {"index": 1, "score": int(c)}],
                    }
                )
                + "\n"
            )
    return human, scores, key


def test_hand_computed_gates(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    human, scores, key = example(tmp_path)
    adr = tmp_path / "adr.md"
    adr.write_text("**Karar** `TODO(proje sahibi)`\n")
    monkeypatch.setattr(analyzer, "ADR_PATH", adr)
    rep = analyzer.analyze_calibration(human, scores, key_path=key, gate="quadratic")
    assert rep.pass80_kappa == pytest.approx(0)  # observed = expected = 1/2
    assert rep.criterion_kappa == pytest.approx(7 / 15)  # observed 6/8, expected 34/64
    assert rep.weighted_kappa_quadratic == pytest.approx(7 / 11)  # 1 - 1250/3437.5
    assert rep.weighted_kappa_linear == pytest.approx(3 / 7)  # 1 - 25/43.75
    assert rep.passes is None and rep.passes_adr010_kappa is None
    assert "TODO" in caplog.text
    adr.write_text("**Karar** `pass80`\n")
    assert analyzer.analyze_calibration(human, scores, gate="pass80").passes is False
    with pytest.raises(ValueError, match="ADR-010"):
        analyzer.analyze_calibration(human, scores, gate="criterion")


@pytest.mark.parametrize("issue", ["genel_puan", "criteria", "R1"])
def test_bad_calibration_rejected(tmp_path: Path, issue: str) -> None:
    human, scores, _ = example(tmp_path)
    if issue == "genel_puan":
        human.write_text(human.read_text().replace("N/A,50", "N/A,49"))
    elif issue == "R1":
        human.write_text(human.read_text().replace("reply,0", "reply,"))
    else:
        scores.write_text(scores.read_text().replace('"index": 2', '"index": 3'))
    with pytest.raises(ValueError):
        analyzer.analyze_calibration(human, scores)


def test_blank_overall_score_is_recomputed_from_cells(tmp_path: Path) -> None:
    human, scores, key = example(tmp_path)
    lines = human.read_text().splitlines()
    human.write_text("\n".join([lines[0], *(line.rsplit(",", 1)[0] + "," for line in lines[1:])]))
    rep = analyzer.analyze_calibration(human, scores, key_path=key)
    assert rep.n_rows == 4 and rep.mean_human_score == pytest.approx(62.5)


def test_line_separators_in_the_judge_text_do_not_split_a_record(tmp_path: Path) -> None:
    human, scores, key = example(tmp_path)
    rows = [json.loads(line) for line in scores.read_text().splitlines()]
    for row in rows:
        row["criteria"][0]["reason"] = "fiyat\u2028süre"
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    scores.write_text(text, encoding="utf-8")
    assert analyzer.analyze_calibration(human, scores, key_path=key).n_rows == len(rows)


def test_blind_sheet_validates_return_and_supplies_lengths(tmp_path: Path) -> None:
    human, scores, key = example(tmp_path)
    blind = tmp_path / "blind.csv"
    rows = ["row_id,item_id,yanit,R1,R2,R3,genel_puan"]
    rows += [f'{i},item,"a\nb",,,N/A,' for i in range(4)]
    blind.write_text("\n".join(rows) + "\n", encoding="utf-8")
    # Excel writes CRLF inside the multi-line cell and may switch to semicolons.
    returned = human.read_text().replace(",reply,", ',"a\r\nb",').replace(",", ";")
    human.write_bytes(returned.encode())
    rep = analyzer.analyze_calibration(human, scores, key_path=key, blind_sheet=blind)
    assert rep.per_tier_bias["small"].mean_response_chars == 3
    human.write_bytes(returned.replace("a\r\nb", "a b", 1).encode())
    with pytest.raises(ValueError, match="yanit"):
        analyzer.analyze_calibration(human, scores, key_path=key, blind_sheet=blind)


@pytest.mark.parametrize(("n", "valid"), [(20, True), (19, False), (1, False)])
def test_invalid_threshold(tmp_path: Path, n: int, valid: bool) -> None:
    human, scores, key = example(tmp_path, n)
    scores.write_text("".join(scores.read_text().splitlines(keepends=True)[:-1]))
    (tmp_path / "invalid.jsonl").write_text(json.dumps({"row_id": str(n - 1), "status": "invalid"}))
    rep = analyzer.analyze_calibration(human, scores, key_path=key)
    assert rep.invalid_count == 1 and rep.invalid_by_tier == {"small": 1}
    assert rep.n_rows == n - 1 and rep.per_tier_bias.keys() == ({"small"} if n > 1 else set())
    assert rep.calibration_valid == valid and rep.passes is None
    if not valid:
        assert "geçersiz kalibrasyon" in rep.model_dump_json()
    if n == 1:
        assert rep.pass80_kappa is None and rep.mean_judge_score is None


@pytest.mark.parametrize("gate", ["criterion", "pass80", "quadratic"])
def test_cli_pinned_gate_and_exact_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gate: str
) -> None:
    human, scores, key = example(tmp_path, n=2)
    human.write_text(
        "row_id,item_id,yanit,R1,R2,R3,R4,R5,genel_puan\n"
        "0,item,a,1,1,1,1,0,80\n1,item,b,0,0,0,0,0,0\n"
    )
    scores.write_text(
        "".join(
            json.dumps(
                {
                    "row_id": str(i),
                    "overall_score": score,
                    "criteria": [{"index": j, "score": int(i == 0 and j < 5)} for j in range(1, 6)],
                }
            )
            + "\n"
            for i, score in enumerate((80, 0))
        )
    )
    adr = tmp_path / "adr.md"
    adr.write_text(f"**Karar** `{gate}`\n")
    monkeypatch.setattr(analyzer, "ADR_PATH", adr)
    output = tmp_path / "analysis.json"
    args = [
        "analyze",
        "--human-csv",
        str(human),
        "--judge-jsonl",
        str(scores),
        "--key-csv",
        str(key),
        "--out-json",
        str(output),
    ]
    assert analyzer.main(args) == 0
    assert json.loads(output.read_bytes())["passes"] is None
    assert analyzer.main([*args, "--gate", gate]) == 0
    report = json.loads(output.read_bytes())
    assert report["passes"] is True and report["pass80_kappa"] == 1
