"""Faz 2.6: real-pool loader for the T08 workload generator (dev/train data only)."""

import hashlib
from pathlib import Path

import pytest

from sayzek.sim import RouteItem, split_route_items
from sayzek.sim.cache_splits import CachePair, split_cache_pairs
from sayzek.sim.workload import WorkloadParams, generate_workload
from sayzek.sim.workload_pools import (
    build_workload_pools,
    cache_pools,
    load_workload_pools,
    route_bases,
)


def _text(key: str) -> str:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return " ".join(digest[i : i + 6] for i in range(0, 36, 6))


def _route(item_id: str, *, tools: bool = False, n: int = 0) -> RouteItem:
    return RouteItem(
        item_id=item_id,
        package="agent" if tools else "extraction",
        prompt=_text(item_id),
        gold_answer="g",
        scorer_type="em_f1",
        template_id=f"t-{n}",
        source_group_id=f"g-{item_id}",
        agent_spec=(
            {"tools": [{"type": "function", "function": {"name": "f", "parameters": {}}}]}
            if tools
            else None
        ),
    )


def _pair(
    pair_id: str,
    category: str,
    *,
    query_a: str | None = None,
    independent: bool = False,
    template: str | None = None,
) -> CachePair:
    positive = category in ("paraphrase", "ascii_mixed")
    return CachePair(
        pair_id=pair_id,
        category=category,
        label="positive" if positive else "hard_negative",
        query_a=query_a or _text(f"{pair_id}-a"),
        query_b=_text(f"{pair_id}-b"),
        template_id=template or f"tpl-{pair_id}",
        source_group_id=f"src-{pair_id}",
        independent=independent,
    )


def test_route_bases_skip_tool_items_and_have_no_paraphrases() -> None:
    bases = route_bases([_route("r1"), _route("r2", tools=True), _route("r3")])
    assert [b.query_id for b in bases] == ["rb:r1", "rb:r3"]
    assert all(b.paraphrases == () for b in bases)


def test_cache_pools_split_positives_and_time_sensitive() -> None:
    shared = "Toplantı kaçta?"
    pairs = [
        _pair("p1", "paraphrase", query_a=shared),
        _pair("p2", "paraphrase", query_a=f"  {shared} "),  # same query, second paraphrase
        _pair("p3", "ascii_mixed"),
        _pair("n1", "negation"),
        _pair("t1", "time_sensitive"),
    ]
    bases, time_pool = cache_pools(pairs)
    by_text = {b.text: b for b in bases}
    assert set(by_text) == {shared, pairs[2].query_a}
    assert by_text[shared].paraphrases == (pairs[0].query_b, pairs[1].query_b)
    assert {b.text for b in time_pool} == {pairs[4].query_a, pairs[4].query_b}
    all_texts = {b.text for b in bases} | {p for b in bases for p in b.paraphrases}
    assert pairs[3].query_a not in all_texts  # hard negatives are not used


def test_cache_pools_merge_turkish_case_and_whitespace_variants() -> None:
    pairs = [
        _pair("p1", "paraphrase", query_a="İstanbul kaçta?"),
        _pair("p2", "paraphrase", query_a="  istanbul   kaçta? "),
        _pair("p3", "paraphrase", query_a="Istanbul kaçta?"),  # dotless I -> ı: different query
    ]
    bases, _ = cache_pools(pairs)
    merged = [b for b in bases if b.query_id == "cb:p1"]
    assert len(bases) == 2 and len(merged) == 1
    assert merged[0].text == "İstanbul kaçta?"  # first raw text kept, only stripped
    assert merged[0].paraphrases == (pairs[0].query_b, pairs[1].query_b)


def test_cache_pools_refuse_independent_negatives() -> None:
    with pytest.raises(ValueError, match="independent"):
        cache_pools([_pair("D1-n001", "other", independent=True)])


def test_build_pools_have_unique_ids_and_drive_the_generator() -> None:
    route = [_route(f"r{i}") for i in range(300)]
    cache = [_pair(f"p{i}", "paraphrase") for i in range(200)] + [
        _pair(f"t{i}", "time_sensitive") for i in range(20)
    ]
    pools = build_workload_pools(route, cache)
    ids = [b.query_id for b in pools.bases]
    assert len(ids) == len(set(ids)) == 500
    params = WorkloadParams(
        n_requests=600,
        repeat_rate=0.3,
        paraphrase_rate=0.5,
        zipf_s=1.0,
        time_sensitive_rate=0.05,
        seed=3,
    )
    stream = generate_workload(pools.bases, pools.time_pool, params)
    assert {r.kind for r in stream} == {"new", "repeat", "paraphrase", "time_sensitive"}


def test_load_uses_only_train_and_dev_splits(tmp_path: Path) -> None:
    route = [_route(f"r{i:03d}", n=i) for i in range(200)]
    cache = [_pair(f"p{i:03d}", "paraphrase") for i in range(200)] + [
        _pair(f"t{i:03d}", "time_sensitive") for i in range(40)
    ]
    route_path = tmp_path / "routebench.jsonl"
    cache_path = tmp_path / "cachebench.jsonl"
    route_path.write_text("".join(r.model_dump_json() + "\n" for r in route), encoding="utf-8")
    cache_path.write_text("".join(p.model_dump_json() + "\n" for p in cache), encoding="utf-8")

    pools = load_workload_pools(route_path, cache_path, seed=42)

    route_train = {f"rb:{r.item_id}" for r in split_route_items(route, seed=42).train}
    cache_dev = split_cache_pairs(cache, seed=42).dev
    dev_texts = {p.query_a for p in cache_dev} | {p.query_b for p in cache_dev}
    route_ids = {b.query_id for b in pools.bases if b.query_id.startswith("rb:")}
    assert route_ids == route_train
    cache_texts = {b.text for b in pools.bases if b.query_id.startswith("cb:")}
    cache_texts |= {b.text for b in pools.time_pool}
    assert cache_texts and cache_texts <= dev_texts
