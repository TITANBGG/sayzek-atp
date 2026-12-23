"""A JSON string may hold U+2028 or U+0085, where `str.splitlines` breaks a line."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from scripts import cache_dev_pool, independent_negatives, score_cache_pairs, t02_analysis

from sayzek.sim.cache_splits import load_cache_pairs


@pytest.mark.parametrize(
    "read",
    [
        cache_dev_pool._records,
        independent_negatives._load_jsonl,
        lambda path: [pair.model_dump() for pair in load_cache_pairs(path)],
        score_cache_pairs.read_records,
        t02_analysis._read_jsonl,
    ],
    ids=["pool", "negatives", "cachebench", "verifier", "online"],
)
def test_texts_of_people_and_models_may_hold_unicode_line_breaks(
    read: Callable[[Path], Sequence[dict[str, Any]]], tmp_path: Path
) -> None:
    texts = ["Toplantı\u2028yarın\x85mı?", "Yarın toplantı var mı?"]
    path = tmp_path / "pairs.jsonl"
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for number, text in enumerate(texts):
            row = {"pair_id": str(number), "category": "paraphrase", "label": "positive"}
            row |= {"query_a": text, "query_b": "x", "template_id": "t", "source_group_id": "s"}
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    assert [row["query_a"] for row in read(path)] == texts
