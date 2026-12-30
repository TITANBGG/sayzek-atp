"""Tests for the cache development pool (`scripts/cache_dev_pool.py`)."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import httpx
import pytest
from scripts import cache_dev_pool as pool
from scripts.evren_calls import EvrenCaller

from sayzek.sim.cache_splits import (
    CacheSplitDataset,
    audit_cache_splits,
    load_cache_pairs,
)

CONFIG = Path(__file__).resolve().parents[2] / "configs/experiments/cache-dev-pool-1.yaml"
TEST_CONFIG = CONFIG.with_name("cache-test-pool-1.yaml")
FAMILY = {
    "temel": "Kargom yarın Bursa şubesine gelir mi?",
    "yakin": "Paketim yarın Bursa şubesine ulaşır mı?",
    "uzak": "Bursa'daki şubeden siparişimi yarın alabilecek miyim?",
    "tuzak_1": "Kargom yarın Bursa şubesine gelmez mi?",
    "tuzak_2": "Kargom yarın Adana şubesine gelir mi?",
}


@pytest.fixture(scope="module")
def cfg() -> pool.PoolConfig:
    return pool.load_pool_config(CONFIG)


def test_every_topic_appears_once_and_categories_are_balanced(cfg: pool.PoolConfig) -> None:
    topics = pool.build_topics(cfg)
    assert len({(t.domain, t.situation) for t in topics}) == len(topics) == 250
    assert all(first != second for first, second in (t.categories for t in topics))
    counts = Counter(category for t in topics for category in t.categories)
    assert counts == dict.fromkeys(cfg.categories, 50)
    situations: dict[str, set[str]] = defaultdict(set)
    for topic in topics:
        for category in topic.categories:
            situations[category].add(topic.situation)
    assert all(len(seen) == 5 for seen in situations.values())
    assert topics == pool.build_topics(cfg)


def test_prompt_states_the_topic_and_both_differences(cfg: pool.PoolConfig) -> None:
    topic = pool.build_topics(cfg)[0]
    prompt = pool.build_prompt(cfg, topic)
    assert topic.domain in prompt
    assert topic.situation in prompt
    for category in topic.categories:
        assert cfg.categories[category].rule in prompt


def test_accepts_a_family_of_five_different_messages() -> None:
    assert pool.parse_family(json.dumps(FAMILY)) == FAMILY
    assert pool.parse_family(f"```json\n{json.dumps(FAMILY)}\n```") == FAMILY


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"uzak": ""}, "uzak"),
        ({"uzak": None}, "uzak"),
        ({"tuzak_1": "kargom yarın bursa şubesine gelir mi"}, "same"),
        ({"yakin": "Kargom 5551234567 numarayla yarın gelir mi?"}, "digits"),
        ({"yakin": "Kargom " + "çok " * 80 + "gecikti."}, "long"),
        ({"yakin": "Kargom yarın gelir mi?\nTeşekkürler."}, "line"),
    ],
)
def test_rejects_an_unusable_family(change: dict[str, Any], reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        pool.parse_family(json.dumps({**FAMILY, **change}))


def test_ascii_variant_loses_only_case_letters_and_the_final_mark() -> None:
    assert (
        pool.ascii_variant("Şifremi sıfırlamak için bağlantı gelmedi.")
        == "sifremi sifirlamak icin baglanti gelmedi"
    )
    assert pool.ascii_variant("İzmir'deki depo açık mı?") == "izmir'deki depo acik mi"


def test_family_becomes_labelled_pairs(cfg: pool.PoolConfig) -> None:
    topic = pool.Topic("cdp1-007", "kargo", "soru", ("negation", "entity"))
    pairs = pool.family_pairs(topic, FAMILY, with_ascii=True)
    assert [(p.pair_id, p.category, p.label) for p in pairs] == [
        ("cdp1-007-yakin", "paraphrase", "positive"),
        ("cdp1-007-uzak", "paraphrase", "positive"),
        ("cdp1-007-tuzak_1", "negation", "hard_negative"),
        ("cdp1-007-tuzak_2", "entity", "hard_negative"),
        ("cdp1-007-ascii", "ascii_mixed", "positive"),
    ]
    assert {p.query_a for p in pairs} == {FAMILY["temel"]}
    assert {p.source_group_id for p in pairs} == {"cdp1-007"}
    assert {p.provenance for p in pairs} == {"llm_taslak"}
    assert len(pool.family_pairs(topic, FAMILY, with_ascii=False)) == 4


def test_finds_topics_that_repeat_an_outside_sentence() -> None:
    other = {name: f"{text} Bekliyorum." for name, text in FAMILY.items()}
    other["temel"] = "Salonun üyelik ücreti ne kadar?"
    families = {"cdp1-001": FAMILY, "cdp1-002": {**other}}
    outside = ["Kargom yarın Bursa şubesine gelir mi", "Bambaşka bir cümle."]
    assert pool.overlapping_topics(families, outside, threshold=0.85) == {"cdp1-001"}


def test_blind_sheet_hides_ids_and_labels(tmp_path: Path) -> None:
    topics = [pool.Topic(f"cdp1-{i:03d}", "d", "s", ("negation", "entity")) for i in range(20)]
    pairs = [p for t in topics for p in pool.family_pairs(t, FAMILY, with_ascii=True)]
    sheet, key = pool.blind_rows(pairs, seed=42)
    assert len(sheet) == len(key) == 80
    assert not any("cdp1" in line or "negation" in line for line in sheet)
    assert sheet[0].split("\t")[0] == "1"
    drafted = [p.pair_id for p in pairs if p.category != "ascii_mixed"]
    assert key != drafted
    assert sorted(key) == sorted(drafted)
    assert not any(pair_id.endswith("-ascii") for pair_id in key)


def _answered(pairs: list[Any], wrong: dict[str, str]) -> dict[str, str]:
    answers = {p.pair_id: "evet" if p.label == "positive" else "hayir" for p in pairs}
    return {k: wrong.get(k, v) for k, v in answers.items() if not k.endswith("-ascii")}


def test_keeps_only_pairs_whose_blind_answer_matches() -> None:
    topic = pool.Topic("cdp1-001", "d", "s", ("negation", "entity"))
    pairs = pool.family_pairs(topic, FAMILY, with_ascii=True)
    answers = _answered(pairs, {"cdp1-001-uzak": "hayir", "cdp1-001-tuzak_2": "belirsiz"})
    kept, report = pool.apply_answers(pairs, answers)
    assert [p.pair_id for p in kept] == ["cdp1-001-yakin", "cdp1-001-tuzak_1", "cdp1-001-ascii"]
    assert report["paraphrase"] == {"drafted": 2, "kept": 1, "hayir": 1}
    assert report["entity"] == {"drafted": 1, "kept": 0, "belirsiz": 1}
    assert report["ascii_mixed"] == {"drafted": 1, "kept": 1}


def test_refuses_missing_or_unknown_answers() -> None:
    topic = pool.Topic("cdp1-001", "d", "s", ("negation", "entity"))
    pairs = pool.family_pairs(topic, FAMILY, with_ascii=False)
    answers = _answered(pairs, {})
    with pytest.raises(ValueError, match="cdp1-001-uzak"):
        pool.apply_answers(pairs, {k: v for k, v in answers.items() if k != "cdp1-001-uzak"})
    with pytest.raises(ValueError, match="belki"):
        pool.apply_answers(pairs, {**answers, "cdp1-001-uzak": "belki"})


def _chat(content: str) -> httpx.Response:
    return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": content}}]})


async def test_generation_retries_with_the_reason_and_resumes(
    tmp_path: Path, cfg: pool.PoolConfig
) -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        broken = len(sent) == 1
        return _chat(json.dumps({**FAMILY, "uzak": ""} if broken else FAMILY))

    topics = pool.build_topics(cfg)[:2]
    journal = tmp_path / "drafts.jsonl"
    transport = httpx.MockTransport(handler)
    async with EvrenCaller("http://e.test/v1", "k", transport=transport, concurrency=1) as caller:
        await pool.draft_topics(caller, cfg, topics, journal)
        assert len(sent) == 3
        assert sent[1]["messages"][-1]["content"].endswith(
            "kullanılamadı: uzak is missing or empty"
        )
        await pool.draft_topics(caller, cfg, topics, journal)
    assert len(sent) == 3
    assert pool.load_drafts(journal) == {t.topic_id: FAMILY for t in topics}


async def test_topic_is_skipped_after_three_unusable_answers(
    tmp_path: Path, cfg: pool.PoolConfig
) -> None:
    transport = httpx.MockTransport(lambda _request: _chat("not json"))
    journal = tmp_path / "drafts.jsonl"
    async with EvrenCaller("http://e.test/v1", "k", transport=transport) as caller:
        await pool.draft_topics(caller, cfg, pool.build_topics(cfg)[:1], journal)
    records = [json.loads(line) for line in journal.read_text("utf-8").splitlines()]
    assert [r["family"] for r in records] == [None, None, None]
    assert pool.load_drafts(journal) == {}


def test_build_writes_the_pool_once(tmp_path: Path, cfg: pool.PoolConfig) -> None:
    topics = pool.build_topics(cfg)[:2]
    journal = tmp_path / "drafts.jsonl"
    journal.write_text(
        "".join(json.dumps({"topic_id": t.topic_id, "family": FAMILY}) + "\n" for t in topics),
        "utf-8",
    )
    run = ["--config", str(CONFIG), "--drafts", str(journal)]
    sheet, key = tmp_path / "sheet.tsv", tmp_path / "key.json"
    assert pool.main(["sheet", *run, "--sheet", str(sheet), "--key", str(key)]) == 0
    order = json.loads(key.read_text("utf-8"))
    yes = [str(i) for i, pair_id in enumerate(order, 1) if "tuzak" not in pair_id]
    unsure = yes.pop()
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"evet": yes, "belirsiz": [unsure]}), "utf-8")
    out = tmp_path / "pool.jsonl"
    build = ["build", *run, "--key", str(key), "--answers", str(answers), "--out", str(out)]
    assert pool.main(build) == 0
    assert len(load_cache_pairs(out)) == 9
    meta = json.loads(out.with_suffix(".meta.json").read_text("utf-8"))
    assert (meta["pairs"], meta["topics_drafted"]) == (9, 2)
    (dropped,) = out.with_suffix(".dropped.jsonl").read_text("utf-8").splitlines()
    assert json.loads(dropped)["pair_id"] == order[int(unsure) - 1]
    assert json.loads(dropped)["blind_answer"] == "belirsiz"
    before = out.read_bytes()
    assert pool.main(build) == 1
    assert out.read_bytes() == before


def test_test_pool_differs_from_the_development_pool_only_in_its_topics(
    cfg: pool.PoolConfig,
) -> None:
    test = pool.load_pool_config(TEST_CONFIG)
    own = {"pool_id", "seed", "ascii_groups", "compare_with", "use", "complete_answers", "domains"}
    assert test.model_dump(exclude=own) == cfg.model_dump(exclude=own)
    assert not set(test.domains) & set(cfg.domains)
    topics = pool.build_topics(test)
    assert len(topics) == 200
    assert Counter(c for t in topics for c in t.categories) == dict.fromkeys(test.categories, 40)
    assert test.compare_with == ["data/cachebench/dev_pool_1.jsonl"]


def test_outside_sentences_include_the_pools_to_compare_with() -> None:
    root = CONFIG.parents[2]
    dev = load_cache_pairs(root / "data/cachebench/dev_pool_1.jsonl")
    alone = pool.outside_sentences(root, [])
    both = pool.outside_sentences(root, ["data/cachebench/dev_pool_1.jsonl"])
    assert len(both) == len(alone) + 2 * len(dev)
    assert dev[0].query_b in both


def _answers(tmp_path: Path, content: dict[str, list[int]]) -> Path:
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(content), "utf-8")
    return path


def test_complete_answers_accept_every_row_once(tmp_path: Path) -> None:
    path = _answers(tmp_path, {"evet": [1], "hayir": [3], "belirsiz": [2]})
    answers = pool.read_answers(path, ["a", "b", "c"], complete=True)
    assert answers == {"a": "evet", "b": "belirsiz", "c": "hayir"}


@pytest.mark.parametrize(
    "content",
    [
        {"evet": [1], "belirsiz": [2]},
        {"evet": [1], "hayir": [], "belirsiz": [2]},
        {"evet": [1, 3], "hayir": [3], "belirsiz": [2]},
        {"evet": [1], "hayir": [3, 3], "belirsiz": [2]},
        {"evet": [1], "hayir": [3, 4], "belirsiz": [2]},
        {"evet": [0, 1], "hayir": [3], "belirsiz": [2]},
    ],
)
def test_complete_answers_refuse_a_missing_or_repeated_row(
    tmp_path: Path, content: dict[str, list[int]]
) -> None:
    with pytest.raises(ValueError, match="exactly once"):
        pool.read_answers(_answers(tmp_path, content), ["a", "b", "c"], complete=True)


def test_topics_matched_by_the_audit_are_left_out(tmp_path: Path, cfg: pool.PoolConfig) -> None:
    topics = pool.build_topics(cfg)[:2]
    other = {name: f"{i}. salonun üyelik ücreti?" for i, name in enumerate(pool.MESSAGES)}
    journal = tmp_path / "drafts.jsonl"
    journal.write_text(
        "".join(
            json.dumps({"topic_id": t.topic_id, "family": family}) + "\n"
            for t, family in zip(topics, (FAMILY, other), strict=True)
        ),
        "utf-8",
    )
    run = ["pairs", "--config", str(CONFIG), "--drafts", str(journal)]
    first = tmp_path / "all.jsonl"
    assert pool.main([*run, "--out", str(first)]) == 0
    assert {p.source_group_id for p in load_cache_pairs(first)} == {t.topic_id for t in topics}

    outside = pool.Topic("x-001", "d", "s", ("negation", "entity"))
    splits = CacheSplitDataset(
        dev=pool.family_pairs(outside, FAMILY, with_ascii=False)[:1], test=load_cache_pairs(first)
    )
    report = tmp_path / "report.json"
    report.write_text(audit_cache_splits(splits, mode="pilot").model_dump_json(), "utf-8")
    assert pool.leaked_topics(report, cfg.pool_id) == {topics[0].topic_id}

    second = tmp_path / "clean.jsonl"
    assert pool.main([*run, "--audit-report", str(report), "--out", str(second)]) == 0
    assert {p.source_group_id for p in load_cache_pairs(second)} == {topics[1].topic_id}
