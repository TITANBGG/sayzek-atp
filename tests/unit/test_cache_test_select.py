"""Tests for the choice of the RQ2 test pairs (`scripts/cache_test_select.py`)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from scripts import cache_test_select as select

from sayzek.sim.cache_splits import CachePair, load_cache_pairs


def _pair(pair_id: str, category: str, *, human: bool = False) -> CachePair:
    return CachePair(
        pair_id=pair_id,
        category=category,
        label="positive" if category in ("paraphrase", "ascii_mixed") else "hard_negative",
        query_a=f"{pair_id} ilk mesaj",
        query_b=f"{pair_id} ikinci mesaj",
        template_id=pair_id,
        source_group_id=pair_id,
        author="D3" if human else None,
        provenance="insan_yazimi" if human else "llm_taslak",
        independent=human,
    )


def _human(n: int) -> list[CachePair]:
    return [_pair(f"D3-n{i:03d}", "other", human=True) for i in range(n)]


@pytest.mark.parametrize(
    ("human", "drafted"), [(0, 0), (1, 2), (60, 140), (116, 270), (117, 273), (120, 270), (400, 0)]
)
def test_human_share_never_falls_below_thirty_percent(human: int, drafted: int) -> None:
    assert select.drafted_trap_count(human) == drafted
    if human:
        assert human / (human + drafted) >= 0.30


def test_goes_round_the_categories_and_skips_an_empty_one() -> None:
    traps = [_pair(f"t-{i}", c) for i, c in enumerate(["b", "a", "a", "a", "b"])]
    picked = select.pick_traps(list(reversed(traps)), 5)
    assert [p.pair_id for p in picked] == ["t-1", "t-0", "t-2", "t-4", "t-3"]
    assert select.pick_traps(traps, 2) == picked[:2]


def test_keeps_all_human_traps_and_all_positives() -> None:
    checked = [_pair(f"c-{c}-{i:03d}", c) for c in ("a", "b", "paraphrase") for i in range(200)]
    test = select.select_test(checked, _human(117))
    assert Counter(p.category for p in test) == {
        "other": 117,
        "a": 137,
        "b": 136,
        "paraphrase": 200,
    }
    assert select.summary(test)["short_of_plan"] == 0
    assert select.summary(test)["human_share"] == 0.3


def test_refuses_mixed_up_files() -> None:
    with pytest.raises(ValueError, match="independent traps only"):
        select.select_test([], [_pair("x", "a")])
    with pytest.raises(ValueError, match="hold an independent"):
        select.select_test(_human(1), [])
    with pytest.raises(ValueError, match="share an id"):
        select.select_test([], _human(1) * 2)


def test_writes_a_candidate_once_without_text_in_its_report(tmp_path: Path) -> None:
    files = {
        "checked": [_pair(f"c-{i:03d}", "a") for i in range(10)] + [_pair("p", "paraphrase")],
        "human": _human(3),
    }
    args: list[str] = []
    for name, pairs in files.items():
        path = tmp_path / f"{name}.jsonl"
        path.write_text(
            "".join(p.model_dump_json(exclude_none=True) + "\n" for p in pairs), "utf-8"
        )
        args += [f"--{name}", str(path)]
    out = tmp_path / "test.jsonl"
    assert select.main([*args, "--out", str(out)]) == 0
    assert len(load_cache_pairs(out)) == 3 + 7 + 1
    meta = out.with_suffix(".meta.json").read_text("utf-8")
    assert json.loads(meta)["human_traps"] == 3
    assert "mesaj" not in meta
    assert select.main([*args, "--out", str(out)]) == 1


@pytest.mark.parametrize("line", ['{"pair_id": "x", "query_a": "gizli tuzak"}', "gizli tuzak"])
def test_an_unreadable_human_file_never_shows_its_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, line: str
) -> None:
    (tmp_path / "checked.jsonl").write_text("", "utf-8")
    (tmp_path / "human.jsonl").write_text(line + "\n", "utf-8")
    paths = [f"--{n}={tmp_path / f'{n}.jsonl'}" for n in ("checked", "human")]
    assert select.main([*paths, f"--out={tmp_path / 'test.jsonl'}"]) == 1
    assert "Invalid pair" in caplog.text
    assert "gizli" not in caplog.text
