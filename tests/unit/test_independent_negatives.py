"""Hard Gate 6: independent CacheBench test negatives are pinned before guard code (Faz 1.10)."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from scripts.independent_negatives import (
    GUARD_DIR,
    NEGATIVES_PATH,
    PIN_PATH,
    check_gate,
    main,
    pin_negatives,
    validate_negatives,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _record(pair_id: str, **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "pair_id": pair_id,
        "category": "negation",
        "label": "hard_negative",
        "query_a": "Dosyayı sil",
        "query_b": f"Dosyayı silme {pair_id}",
        "template_id": f"ind-{pair_id}",
        "source_group_id": f"ind-{pair_id}",
        "author": "D1",
        "provenance": "insan_yazimi",
        "independent": True,
    }
    base.update(overrides)
    return base


def _valid_set() -> list[dict[str, Any]]:
    return [_record("D1-n01"), _record("D2-n01", author="D2", category="other")]


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records).encode("utf-8")
    )


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "test")
    _git(repo, "config", "commit.gpgsign", "false")
    (repo / "README.md").write_text("x\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def _add_guard(repo: Path) -> None:
    guard = repo / GUARD_DIR
    guard.mkdir(parents=True)
    (guard / "__init__.py").write_text('"""Guard."""\n', encoding="utf-8")


def _pin_in(repo: Path) -> None:
    _write_jsonl(repo / NEGATIVES_PATH, _valid_set())
    pin_negatives(repo, NEGATIVES_PATH, PIN_PATH)


def test_validate_accepts_valid_independent_set() -> None:
    assert validate_negatives(_valid_set()) == []


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        ({"label": "positive"}, "label"),
        ({"author": "claude"}, "author"),
        ({"provenance": "llm_taslak"}, "provenance"),
        ({"independent": False}, "independent"),
        ({"category": "unknown_cat"}, "category"),
        ({"query_b": "Dosyayı sil"}, "identical"),
        ({"template_id": ""}, "template_id"),
    ],
)
def test_validate_rejects_bad_record(override: dict[str, Any], expected: str) -> None:
    records = _valid_set()
    records[0].update(override)
    errors = validate_negatives(records)
    assert any(expected in e for e in errors), errors


def test_validate_rejects_duplicate_ids_and_set_without_out_of_rule_category() -> None:
    dup = [_record("D1-n01"), _record("D1-n01", author="D2")]
    assert any("duplicate" in e for e in validate_negatives(dup))
    only_rule = [_record("D1-n01"), _record("D2-n01", author="D2")]
    assert any("out-of-rule" in e for e in validate_negatives(only_rule))
    assert any("empty" in e for e in validate_negatives([]))


def test_pin_writes_digest_and_refuses_to_repin_changed_data(tmp_path: Path) -> None:
    _write_jsonl(tmp_path / NEGATIVES_PATH, _valid_set())
    digest = pin_negatives(tmp_path, NEGATIVES_PATH, PIN_PATH)
    pin_text = (tmp_path / PIN_PATH).read_text(encoding="utf-8")
    assert pin_text == f"{digest}  {NEGATIVES_PATH.as_posix()}\n"
    assert pin_negatives(tmp_path, NEGATIVES_PATH, PIN_PATH) == digest  # idempotent

    _write_jsonl(tmp_path / NEGATIVES_PATH, [*_valid_set(), _record("D1-n02")])
    with pytest.raises(ValueError, match="already pinned"):
        pin_negatives(tmp_path, NEGATIVES_PATH, PIN_PATH)


def test_pin_refuses_invalid_data(tmp_path: Path) -> None:
    _write_jsonl(tmp_path / NEGATIVES_PATH, [_record("D1-n01", author="claude")])
    with pytest.raises(ValueError, match="author"):
        pin_negatives(tmp_path, NEGATIVES_PATH, PIN_PATH)
    assert not (tmp_path / PIN_PATH).exists()


def test_gate_open_while_no_guard_code(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    assert check_gate(repo) == []


def test_gate_fails_when_guard_exists_without_pin(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _add_guard(repo)
    assert any("not pinned" in e for e in check_gate(repo))


def test_gate_fails_when_pin_is_not_committed(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _pin_in(repo)
    _add_guard(repo)
    assert any("not committed" in e for e in check_gate(repo))


def test_gate_fails_when_pin_and_guard_share_a_commit(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _pin_in(repo)
    _add_guard(repo)
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "pin and guard together")
    assert any("earlier commit" in e for e in check_gate(repo))


def test_gate_fails_when_guard_was_committed_before_pin(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _add_guard(repo)
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "guard first")
    _pin_in(repo)
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "pin later")
    assert any("earlier commit" in e for e in check_gate(repo))


def test_gate_passes_when_pin_precedes_guard_and_detects_tampering(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _pin_in(repo)
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "pin")
    _add_guard(repo)
    assert check_gate(repo) == []  # uncommitted guard work after the pin is fine
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "guard")
    assert check_gate(repo) == []

    _write_jsonl(repo / NEGATIVES_PATH, [*_valid_set(), _record("D1-n02")])
    assert any("digest mismatch" in e for e in check_gate(repo))


def test_cli_pin_and_check_exit_codes(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    assert main(["check", "--repo", str(repo)]) == 0
    _write_jsonl(repo / NEGATIVES_PATH, [_record("D1-n01", author="claude")])
    assert main(["pin", "--repo", str(repo)]) == 1
    _write_jsonl(repo / NEGATIVES_PATH, _valid_set())
    assert main(["pin", "--repo", str(repo)]) == 0
    _add_guard(repo)
    assert main(["check", "--repo", str(repo)]) == 1


def test_hard_gate_6_holds_in_this_repository() -> None:
    assert check_gate(REPO_ROOT) == []


def test_negative_categories_match_cache_pair_schema() -> None:
    from scripts.independent_negatives import OUT_OF_RULE_CATEGORY, RULE_CATEGORIES

    schema = json.loads(
        (REPO_ROOT / "data" / "schema" / "cache_pair.schema.json").read_text(encoding="utf-8")
    )
    enum = set(schema["properties"]["category"]["enum"])
    negative_codes = enum - {"paraphrase", "ascii_mixed"}
    assert negative_codes == set(RULE_CATEGORIES) | {OUT_OF_RULE_CATEGORY}
    allowed = set(schema["properties"])
    assert set(_record("D1-n01")) <= allowed
    guide = (REPO_ROOT / "docs" / "cachebench-kilavuz.md").read_text(encoding="utf-8")
    assert all(f"| `{code}` |" in guide for code in enum)


def _write_csv(path: Path, rows: list[str]) -> None:
    path.write_text("\ufeffno;kategori;cumle_1;cumle_2;not\n" + "\n".join(rows) + "\n", "utf-8")


def test_import_csv_builds_valid_records_without_overwriting(tmp_path: Path) -> None:
    from scripts.independent_negatives import import_csv

    d1 = tmp_path / "D1.csv"
    d2 = tmp_path / "D2.csv"
    _write_csv(d1, ["1;olumsuzluk;Dosyayı sil;Dosyayı silme;", "2;;;;", "3;diger;A yap;B yap;not"])
    _write_csv(d2, ["1;zamana_duyarli;Bugün hava nasıl?;Yarın hava nasıl?;"])
    count = import_csv(tmp_path, {"D1": d1, "D2": d2}, NEGATIVES_PATH)
    assert count == 3
    records = [
        json.loads(line)
        for line in (tmp_path / NEGATIVES_PATH).read_text(encoding="utf-8").splitlines()
    ]
    assert [r["pair_id"] for r in records] == ["D1-n001", "D1-n003", "D2-n001"]
    assert [r["category"] for r in records] == ["negation", "other", "time_sensitive"]
    assert records[0]["template_id"] == records[0]["source_group_id"] == "ind-D1-n001"
    assert validate_negatives(records) == []
    with pytest.raises(FileExistsError):
        import_csv(tmp_path, {"D1": d1}, NEGATIVES_PATH)


def test_import_csv_rejects_unknown_category_and_bad_author(tmp_path: Path) -> None:
    from scripts.independent_negatives import import_csv

    bad = tmp_path / "bad.csv"
    _write_csv(bad, ["1;bilinmeyen;X;Y;"])
    with pytest.raises(ValueError, match="bilinmeyen"):
        import_csv(tmp_path, {"D1": bad}, NEGATIVES_PATH)
    with pytest.raises(ValueError, match="author"):
        import_csv(tmp_path, {"Ali": bad}, NEGATIVES_PATH)
    assert not (tmp_path / NEGATIVES_PATH).exists()


def test_cli_import_csv(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    d1 = tmp_path / "D1.csv"
    _write_csv(d1, ["1;diger;A yap;B yap;"])
    assert main(["import-csv", "--repo", str(repo), "--csv", f"D1={d1}"]) == 0
    assert main(["import-csv", "--repo", str(repo), "--csv", f"D1={d1}"]) == 1
    assert main(["import-csv", "--repo", str(repo), "--csv", "no-equals-sign"]) == 1
    assert main(["pin", "--repo", str(repo)]) == 0


def test_shipped_csv_template_parses_as_empty() -> None:
    from sayzek.sim.cache_eval import read_csv_matrix, rows_from_matrix

    template = REPO_ROOT / "data" / "cachebench" / "templates" / "bagimsiz_negatif_sablonu.csv"
    matrix = read_csv_matrix(template)
    assert matrix[0] == ["no", "kategori", "cumle_1", "cumle_2", "not"]
    assert len(matrix) == 41
    assert rows_from_matrix(matrix) == []
