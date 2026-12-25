"""Tests for the evaluation of the labelling forms (`scripts/rater_analysis.py`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from scripts.rater_analysis import careful_raters, human_label, main, read_answers
from scripts.rater_forms import main as build_forms

from sayzek.stats.agreement import krippendorff_alpha_nominal

POOL = Path("data/cachebench/dev_pool_1.jsonl")


def test_alpha_repeats_the_published_examples() -> None:
    """Krippendorff (2011), Computing Krippendorff's Alpha-Reliability, examples A and C."""
    two = list(zip([0, 1, 0, 0, 0, 0, 0, 0, 1, 0], [1, 1, 1, 0, 0, 1, 0, 0, 0, 0], strict=True))
    assert krippendorff_alpha_nominal(two) == pytest.approx(0.095, abs=0.0005)
    raters = ["123321412...", "12332241 25.3".replace(" ", ""), ".33323422 51.".replace(" ", "")]
    raters.append("12332441251.")
    units = [[r[i] for r in raters if r[i] != "."] for i in range(12)]
    assert krippendorff_alpha_nominal(units) == pytest.approx(0.743, abs=0.0005)


def test_alpha_is_undefined_without_two_labels() -> None:
    assert krippendorff_alpha_nominal([["a", "a"], ["a", "a"]]) is None
    assert krippendorff_alpha_nominal([["a"], ["b"]]) is None


def test_majority_needs_more_than_half_of_three_answers() -> None:
    assert human_label(["Evet", "Evet"]) == "too_few"
    assert human_label(["Evet", "Evet", "Hayır"]) == "same"
    assert human_label(["Hayır"] * 3 + ["Evet"] * 2) == "different"
    assert human_label(["Evet", "Evet", "Hayır", "Hayır"]) == "unclear"
    assert human_label(["Emin değilim"] * 3 + ["Evet"]) == "unclear"


def _answers(tmp_path: Path) -> tuple[Path, Path, list[dict[str, Any]]]:
    """Five right raters per form, and in form 1 one careless rater who always says yes."""
    forms = tmp_path / "forms"
    assert build_forms(["--pool", str(POOL), "--out-dir", str(forms)]) == 0
    key_path = forms / "blind_key.jsonl"
    key = [json.loads(line) for line in key_path.read_text("utf-8").splitlines()]
    lines = ["form;kisi;soru;cevap"]
    for row in key:
        right = "Evet" if row["same"] else "Hayır"
        lines += [f'{row["form"]};{rater};{row["question"]};"{right}"' for rater in range(1, 6)]
        if row["form"] == 1:
            lines.append(f'1;6;{row["question"]};"Evet"')
    path = tmp_path / "etiketler.csv"
    path.write_text("\n".join(lines) + "\n", "utf-8")
    return path, key_path, key


def test_a_rater_with_two_wrong_controls_is_left_out(tmp_path: Path) -> None:
    path, _, key = _answers(tmp_path)
    answers = read_answers(path, key)
    kept = careful_raters(answers, key)
    assert (1, 6) not in kept
    assert len(kept) == 25
    commas = tmp_path / "commas.csv"
    commas.write_text(path.read_text("utf-8").replace(";", ","), "utf-8-sig")
    assert read_answers(commas, key) == answers
    # One wrong control is forgiven; not being sure counts as wrong.
    control = next(row["question"] for row in key if row["form"] == 2 and row["control"])
    answers[(2, 1)][control] = "Emin değilim"
    assert (2, 1) in careful_raters(answers, key)


def test_report_drops_pairs_that_people_label_differently(tmp_path: Path) -> None:
    path, key_path, key = _answers(tmp_path)
    changed = next(r for r in key if r["form"] == 3 and not r["control"] and r["same"])
    text = path.read_text("utf-8")
    for rater in range(1, 5):
        old = f'3;{rater};{changed["question"]};"Evet"\n'
        assert old in text
        text = text.replace(old, old.replace("Evet", "Hayır"))
    path.write_text(text, "utf-8")
    out = tmp_path / "result"
    args = ["--answers", str(path), "--key", str(key_path), "--pool", str(POOL)]
    assert main([*args, "--out-dir", str(out), "--resamples", "200"]) == 0
    report = json.loads((out / "report.json").read_text("utf-8"))
    assert report["raters"] == {"answered": 26, "left_out": 1, "used": 25}
    assert report["pairs"] == {"agrees": 199, "differs": 1, "unclear": 0, "too_few": 0}
    assert report["dropped"] == [changed["pair_id"]]
    assert 0.9 < report["alpha"]["value"] < 1.0
    assert report["alpha"]["ci_low"] <= report["alpha"]["value"] <= report["alpha"]["ci_high"]
    assert report["alpha"]["target_met"] is True
    left = (out / "dev_pool_checked.jsonl").read_text("utf-8").splitlines()
    assert len(left) == 861
    assert changed["pair_id"] not in {json.loads(line)["pair_id"] for line in left}


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ('9;1;1;"Evet"', "unknown question"),
        ('1;1;1;"Belki"', "unknown answer"),
        ('1;1;1;"Evet"', "twice"),
    ],
)
def test_broken_answer_files_are_refused(tmp_path: Path, line: str, message: str) -> None:
    path, _, key = _answers(tmp_path)
    path.write_text(path.read_text("utf-8") + line + "\n", "utf-8")
    with pytest.raises(ValueError, match=message):
        read_answers(path, key)
