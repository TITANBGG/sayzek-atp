"""Unit tests for Faz 0.12 evaluator data tooling (Görev A import, Görev B blinding, split)."""

import json
from pathlib import Path

import pytest

from sayzek.sim.cache_eval import (
    KATEGORI,
    TUR,
    EvalPair,
    KeyEntry,
    LabeledPair,
    agreement_report,
    build_blind,
    find_cross_duplicates,
    join_labels,
    parse_labels,
    parse_pairs,
    read_csv_matrix,
    rows_from_matrix,
    split_agreeing,
    update_prereg_hashes,
    validate_set,
    write_frozen_jsonl,
)

HEADER = ["no", "tur", "kategori", "cumle_1", "cumle_2", "not"]
PLAN: list[tuple[str, str, int]] = [
    ("ayni_anlam", "yeniden_ifade", 14),
    ("ayni_anlam", "yazim_farki", 6),
    ("tuzak", "olumsuzluk", 8),
    ("tuzak", "kisi", 8),
    ("tuzak", "zaman_kip", 8),
    ("tuzak", "yeterlilik_izin", 8),
    ("tuzak", "soru", 8),
]


def _valid_rows(author: str = "DX") -> list[list[str]]:
    rows: list[list[str]] = []
    no = 0
    for tur, kategori, count in PLAN:
        for i in range(count):
            no += 1
            second = f"{author} ikinci cümle {no}"
            if kategori == "soru" and i < 3:
                second += "?"
            rows.append(
                [str(no), tur, kategori, f"{author} birinci cümle {no}", second, f"gizli not {no}"]
            )
    return rows


def _write_csv(path: Path, rows: list[list[str]], delimiter: str = ",") -> None:
    import csv

    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, delimiter=delimiter)
        writer.writerow(HEADER)
        writer.writerows(rows)


def _pairs(author: str = "DX", flags: dict[int, list[str]] | None = None) -> list[EvalPair]:
    matrix = [HEADER, *_valid_rows(author)]
    pairs, issues = parse_pairs(
        rows_from_matrix(matrix), author=author, provenance="insan_yazimi", flags_by_no=flags or {}
    )
    assert not [i for i in issues if i.level == "error"]
    return pairs


# --- reading -----------------------------------------------------------------------------------


@pytest.mark.parametrize("delimiter", [",", ";"])
def test_read_csv_matrix_handles_bom_and_delimiter(tmp_path: Path, delimiter: str) -> None:
    path = tmp_path / "set.csv"
    _write_csv(
        path, [["1", "ayni_anlam", "yeniden_ifade", "A, virgüllü", "B; noktalı", ""]], delimiter
    )
    rows = rows_from_matrix(read_csv_matrix(path))
    assert rows[0]["no"] == "1"
    assert rows[0]["cumle_1"] == "A, virgüllü"
    assert rows[0]["cumle_2"] == "B; noktalı"


def test_rows_from_matrix_finds_header_below_question_and_skips_empty_numbered_rows() -> None:
    matrix = [
        ["Bu iki cümleye aynı yanıt verilebilir mi?", "", ""],
        ["no", "cumle_1", "cumle_2"],
        ["1", "  Çok  boşluklu İ ", "b"],
        ["2", "", ""],
    ]
    rows = rows_from_matrix(matrix)
    assert len(rows) == 1
    # outer whitespace trimmed, inner text and casing untouched
    assert rows[0]["cumle_1"] == "Çok  boşluklu İ"


def test_rows_from_matrix_requires_header() -> None:
    with pytest.raises(ValueError, match="header"):
        rows_from_matrix([["x", "y"], ["1", "2"]])


# --- parsing and validation --------------------------------------------------------------------


def test_parse_pairs_builds_stable_ids_flags_and_provenance() -> None:
    pairs = _pairs("D2", flags={15: ["ornek_ortusmesi"]})
    assert len(pairs) == 60
    assert pairs[0].pair_id == "D2-001"
    assert pairs[14].flags == ("ornek_ortusmesi",)
    assert pairs[0].flags == ()
    assert pairs[0].provenance == "insan_yazimi"
    assert pairs[0].duzeltme == ""
    assert pairs[0].to_record()["not"] == "gizli not 1"


def test_parse_pairs_reports_invalid_values_without_fixing() -> None:
    matrix = [
        HEADER,
        ["1", "aynı", "yeniden_ifade", "a", "b", ""],
        ["2", "tuzak", "yeniden_ifade", "a", "c", ""],
        ["3", "tuzak", "olumsuzluk", "aynı", "aynı", ""],
        ["4", "tuzak", "olumsuzluk", "", "c", ""],
        ["x", "tuzak", "olumsuzluk", "a", "d", ""],
    ]
    pairs, issues = parse_pairs(
        rows_from_matrix(matrix), author="DX", provenance="p", flags_by_no={}
    )
    messages = " | ".join(i.message for i in issues if i.level == "error")
    assert "invalid tur" in messages
    assert "does not match kategori" in messages
    assert "identical" in messages
    assert "empty sentence" in messages
    assert "invalid no" in messages
    assert pairs[0].tur == "aynı"  # kept as written


def test_validate_set_accepts_target_plan() -> None:
    assert validate_set(_pairs(), author="DX") == []


def test_validate_set_flags_counts_question_marks_and_duplicates() -> None:
    pairs = _pairs()
    soru = [p for p in pairs if p.kategori == "soru"]
    broken = [
        p
        if p.kategori != "soru"
        else EvalPair(**{**p.__dict__, "cumle_2": p.cumle_2.rstrip("?") + "?"})
        for p in pairs
    ]
    broken.append(EvalPair(**{**soru[0].__dict__, "pair_id": "DX-099", "no": 99}))
    messages = " | ".join(i.message for i in validate_set(broken, author="DX"))
    assert "soru: 9 pairs, only 0 without '?'" in messages
    assert "count soru=9, expected 8" in messages
    assert "duplicate pair" in messages


def test_find_cross_duplicates_is_order_insensitive() -> None:
    a = _pairs("DA")
    b = _pairs("DB")
    clone = EvalPair(**{**b[0].__dict__, "cumle_1": a[3].cumle_2, "cumle_2": a[3].cumle_1})
    issues = find_cross_duplicates([*a, clone, *b[1:]])
    assert len(issues) == 1
    assert "DA-004" in issues[0].message and "DB-001" in issues[0].message


# --- blinding ----------------------------------------------------------------------------------


def _blind() -> tuple[dict[str, list[list[str]]], list[KeyEntry], list[EvalPair]]:
    pairs = [*_pairs("D1"), *_pairs("D2", flags={15: ["ornek_ortusmesi"]})]
    sheets, key = build_blind(pairs, assignments={"D1": "D2", "D2": "D1"}, seed=42)
    return sheets, key, pairs


def test_build_blind_crosses_sets_and_hides_metadata() -> None:
    sheets, key, pairs = _blind()
    assert set(sheets) == {"D1", "D2"}
    hidden = set(TUR) | set(KATEGORI) | {p.not_ for p in pairs} | {"ornek_ortusmesi"}
    for labeler, rows in sheets.items():
        assert len(rows) == 60
        other = "D2" if labeler == "D1" else "D1"
        for row in rows:
            assert not hidden.intersection(row)
            assert all(other in cell for cell in row[1:3])  # only the other author's sentences
    by_labeler = [k for k in key if k.labeler == "D1"]
    assert [k.sira for k in by_labeler] == list(range(1, 61))
    order = [int(k.pair_id.split("-")[1]) for k in by_labeler]
    assert order != sorted(order)


def test_build_blind_records_swaps_and_is_deterministic() -> None:
    sheets, key, pairs = _blind()
    lookup = {p.pair_id: p for p in pairs}
    swaps = 0
    for entry in key:
        row = sheets[entry.labeler][entry.sira - 1]
        pair = lookup[entry.pair_id]
        expected = (pair.cumle_2, pair.cumle_1) if entry.swapped else (pair.cumle_1, pair.cumle_2)
        assert (row[1], row[2]) == expected
        swaps += entry.swapped
    assert 0 < swaps < len(key)
    sheets_again, key_again, _ = _blind()
    assert sheets_again == sheets and key_again == key


def test_build_blind_rejects_self_assignment() -> None:
    with pytest.raises(ValueError, match="own pairs"):
        build_blind(_pairs("D1"), assignments={"D1": "D1"}, seed=1)


# --- labels, agreement, split ------------------------------------------------------------------


def _labels_for(key: list[KeyEntry], pairs: list[EvalPair], flip: set[str], unsure: set[str]):
    lookup = {p.pair_id: p for p in pairs}
    out: dict[str, dict[int, str]] = {}
    for entry in key:
        pair = lookup[entry.pair_id]
        label = "evet" if pair.tur == "ayni_anlam" else "hayir"
        if entry.pair_id in flip:
            label = "hayir" if label == "evet" else "evet"
        if entry.pair_id in unsure:
            label = "emin_degilim"
        out.setdefault(entry.labeler, {})[entry.sira] = label
    return out


def test_parse_labels_validates_values_and_reports_missing() -> None:
    rows = rows_from_matrix(
        [
            ["sira", "cumle_a", "cumle_b", "etiket", "not"],
            ["1", "a", "b", " Evet ", ""],
            ["2", "a", "b", "", ""],
            ["3", "a", "b", "belki", ""],
        ]
    )
    labels, issues = parse_labels(rows, labeler="D1")
    assert labels == {1: "evet"}
    text = " | ".join(i.message for i in issues)
    assert "missing label" in text and "invalid label" in text


def test_join_labels_and_agreement_report() -> None:
    _, key, pairs = _blind()
    labels = _labels_for(key, pairs, flip={"D1-001", "D2-030"}, unsure={"D1-002"})
    labeled = join_labels(key, labels, pairs)
    assert len(labeled) == 120
    report = agreement_report(labeled)
    assert report["n_total"] == 120
    assert report["n_unsure"] == 1
    assert report["n_scored"] == 119
    assert report["raw_agreement"] == pytest.approx(117 / 119)
    assert report["kappa"] is not None and 0.9 < report["kappa"] < 1.0
    assert report["by_kategori"]["yeniden_ifade"]["n"] == 27
    assert report["by_labeler"]["D2"]["n"] == 59
    assert report["excluding_flags"]["ornek_ortusmesi"]["n_scored"] == 118


def test_join_labels_reports_unknown_sira() -> None:
    _, key, pairs = _blind()
    with pytest.raises(ValueError, match="no key entry"):
        join_labels(key, {"D1": {999: "evet"}}, pairs)


def test_split_agreeing_stratifies_and_excludes_disagreements() -> None:
    _, key, pairs = _blind()
    labels = _labels_for(key, pairs, flip={"D1-001"}, unsure={"D2-060"})
    labeled = join_labels(key, labels, pairs)
    dev, test, excluded = split_agreeing(labeled, pairs, seed=7, dev_fraction=0.3)
    assert {r["pair_id"] for r in excluded} == {"D1-001", "D2-060"}
    assert len(dev) + len(test) == 118
    assert not {r["pair_id"] for r in dev} & {r["pair_id"] for r in test}
    # stratum (D1, yeniden_ifade) has 13 agreeing pairs -> round(3.9) = 4 dev
    d1_rew = [r for r in dev if r["author"] == "D1" and r["kategori"] == "yeniden_ifade"]
    assert len(d1_rew) == 4
    assert all("label" in r and "flags" in r for r in [*dev, *test])
    again = split_agreeing(labeled, pairs, seed=7, dev_fraction=0.3)
    assert again == (dev, test, excluded)


def test_write_frozen_jsonl_refuses_overwrite(tmp_path: Path) -> None:
    path = tmp_path / "test" / "pairs.jsonl"
    digest = write_frozen_jsonl(path, [{"a": 1}])
    assert len(digest) == 64
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 1}
    with pytest.raises(FileExistsError):
        write_frozen_jsonl(path, [{"a": 2}])


def test_update_prereg_hashes_replaces_marker_block() -> None:
    text = "x\n<!-- cache-eval-hashes:start -->\nold\n<!-- cache-eval-hashes:end -->\ny\n"
    out = update_prereg_hashes(text, {"test/pairs.jsonl": "ab" * 32})
    assert "old" not in out
    assert f"`test/pairs.jsonl`: `{'ab' * 32}`" in out
    assert out.startswith("x\n") and out.endswith("y\n")
    with pytest.raises(ValueError, match="markers"):
        update_prereg_hashes("no markers", {})


def test_labeled_pair_agree_is_none_when_unsure() -> None:
    lp = LabeledPair("D1-001", "D1", "D2", "ayni_anlam", "yeniden_ifade", "emin_degilim", ())
    assert lp.agree is None
