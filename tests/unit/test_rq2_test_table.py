"""Tests for the RQ2 result table (`scripts/rq2_test_table.py`)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from scripts import rq2_test_table as table

from sayzek.sim.cache_splits import CachePair

STUDY = Path(__file__).resolve().parents[2] / "configs/experiments/cache-verifiers-1.yaml"
SAME, OTHER = "Siparişimi iptal et", "Siparişimi iptal etme"


def _pair(pair_id: str, category: str, *, human: bool = False) -> CachePair:
    positive = category in ("paraphrase", "ascii_mixed")
    return CachePair(
        pair_id=pair_id,
        category=category,
        label="positive" if positive else "hard_negative",
        query_a=SAME,
        query_b=SAME if positive else OTHER,
        template_id=pair_id,
        source_group_id=pair_id,
        independent=human,
    )


def _setup(
    tmp_path: Path, *, traps: int = 200, human: int = 100, wrong: int = 0, missed: int = 0
) -> tuple[list[str], list[dict[str, Any]]]:
    """Write a test where the verifier accepts `wrong` human traps and misses some paraphrases."""
    pairs = [_pair(f"t{i:03d}", "negation", human=i < human) for i in range(traps)]
    pairs += [_pair(f"p{i:03d}", "paraphrase") for i in range(10)] + [_pair("a", "ascii_mixed")]
    text = "".join(p.model_dump_json(exclude_none=True) + "\n" for p in pairs)
    (tmp_path / "test.jsonl").write_bytes(text.encode())
    rules = {
        "test_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "embedding": {"scorer": "cos_plain", "threshold": 0.9, "revision": "e@1"},
        "verifier": {"scorer": "llm_medium", "threshold": 1.0, "revision": "v@1"},
    }
    (tmp_path / "rules.yaml").write_text(yaml.safe_dump(rules), "utf-8")
    accepted = {f"t{i:03d}" for i in range(wrong)} | {f"p{i:03d}" for i in range(missed, 10)}
    records: list[dict[str, Any]] = []
    for pair in pairs:
        key = f"test/{pair.pair_id}"
        verdict = 2.0 if pair.pair_id in accepted else 1.0  # equal to the threshold: refused
        records.append({"scorer": "llm_medium", "key": key, "score": verdict, "revision": "v@1"})
        records.append({"scorer": "cos_plain", "key": key, "score": 0.95, "revision": "e@1"})
    args = [
        f"--pairs={tmp_path / 'test.jsonl'}",
        f"--scores={tmp_path / 'scores.jsonl'}",
        f"--rules={tmp_path / 'rules.yaml'}",
        f"--study={STUDY}",
        f"--out-dir={tmp_path / 'out'}",
    ]
    _write_scores(tmp_path, records)
    return args, records


def _write_scores(tmp_path: Path, records: list[dict[str, Any]]) -> None:
    (tmp_path / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records), "utf-8")


def _result(tmp_path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((tmp_path / "out/rq2.json").read_text("utf-8"))
    return loaded


def test_reports_three_arms_and_human_traps_apart(tmp_path: Path) -> None:
    args, _ = _setup(tmp_path, wrong=1, missed=2)
    assert table.main(args) == 0
    arms = _result(tmp_path)["arms"]
    assert list(arms) == ["signature", "embedding", "verifier"]
    assert arms["embedding"]["all"]["false_hits"] == 200
    assert arms["signature"]["all"]["false_hits"] == 0  # the negation differs
    verifier = arms["verifier"]
    assert (verifier["human"]["false_hits"], verifier["human"]["traps"]) == (1, 100)
    assert (verifier["drafted"]["false_hits"], verifier["drafted"]["traps"]) == (0, 100)
    assert verifier["paraphrase_hit_rate"]["value"] == pytest.approx(0.8)
    assert verifier["ascii"] == {"pairs": 1, "accepted": 0}
    assert verifier["categories"]["negation"]["interval_pct"][0] > 0


@pytest.mark.parametrize(
    ("traps", "wrong", "missed", "met"),
    [(200, 0, 4, True), (200, 0, 5, False), (390, 3, 0, True), (390, 4, 0, False)],
)
def test_only_the_verifier_decides_both_goals(
    tmp_path: Path, traps: int, wrong: int, missed: int, met: bool
) -> None:
    args, _ = _setup(tmp_path, traps=traps, wrong=wrong, missed=missed)
    assert table.main(args) == 0
    result = _result(tmp_path)
    assert result["goals"]["both_met"] is met
    assert result["goals"]["arm"] == "verifier"


def test_the_table_shows_no_message(tmp_path: Path) -> None:
    args, _ = _setup(tmp_path)
    assert table.main(args) == 0
    text = (tmp_path / "out/rq2.md").read_text("utf-8")
    assert "Doğrulayıcı" in text
    assert "Siparişimi" not in text + json.dumps(_result(tmp_path), ensure_ascii=False)


def test_a_test_without_human_traps_still_has_a_table(tmp_path: Path) -> None:
    args, _ = _setup(tmp_path, human=0)
    assert table.main(args) == 0
    assert _result(tmp_path)["arms"]["verifier"]["human"] is None


def test_refuses_a_file_that_is_not_the_frozen_one(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    args, _ = _setup(tmp_path)
    with (tmp_path / "test.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    assert table.main(args) == 1
    assert "SHA-256" in caplog.text


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ("missing", "no score"),
        ("twice", "more than one score"),
        ("unknown", "not in the test"),
        ("revision", "revision"),
    ],
)
def test_refuses_scores_that_do_not_fit(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, change: str, message: str
) -> None:
    args, records = _setup(tmp_path)
    if change == "missing":
        records = records[2:]
    elif change == "twice":
        records = [*records, records[0]]
    elif change == "unknown":
        records = [*records, records[0] | {"key": "test/x"}]
    else:
        records = [r | {"revision": "other@1"} for r in records]
    _write_scores(tmp_path, records)
    assert table.main(args) == 1
    assert message in caplog.text
    assert not (tmp_path / "out").exists()


def test_never_replaces_a_result(tmp_path: Path) -> None:
    args, _ = _setup(tmp_path)
    assert table.main(args) == 0
    before = (tmp_path / "out/rq2.json").read_bytes()
    assert table.main(args) == 1
    assert (tmp_path / "out/rq2.json").read_bytes() == before


def test_an_unreadable_pair_never_shows_its_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    args, _ = _setup(tmp_path)
    line = '{"pair_id": "x", "query_a": "gizli tuzak"}\n'
    (tmp_path / "test.jsonl").write_bytes(line.encode())
    rules = yaml.safe_load((tmp_path / "rules.yaml").read_text("utf-8"))
    rules["test_sha256"] = hashlib.sha256(line.encode()).hexdigest()
    (tmp_path / "rules.yaml").write_text(yaml.safe_dump(rules), "utf-8")
    assert table.main(args) == 1
    assert "Invalid" in caplog.text
    assert "gizli" not in caplog.text
