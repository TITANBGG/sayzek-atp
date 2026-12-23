"""Tests for the pair scorers of the cache study (`scripts/score_cache_pairs.py`)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from scripts import score_cache_pairs as score
from scripts.evren_calls import EvrenCaller

CONFIG = Path(__file__).resolve().parents[2] / "configs/experiments/cache-verifiers-1.yaml"


@pytest.fixture(scope="module")
def cfg() -> score.StudyConfig:
    return score.load_study_config(CONFIG)


def _row(key: str, stored: str = "Soru mu?", incoming: str = "Cevap mı?") -> score.PairRow:
    return score.PairRow(
        key, "pool", key.split("-")[0], "paraphrase", "yakin", True, stored, incoming
    )


def _write(path: Path, rows: list[dict[str, Any]]) -> Path:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    return path


def test_reads_the_three_pair_sources(tmp_path: Path) -> None:
    pool = _write(
        tmp_path / "pool.jsonl",
        [
            {
                "pair_id": "cdp1-001-uzak",
                "category": "paraphrase",
                "label": "positive",
                "query_a": "A",
                "query_b": "B",
                "template_id": "cdp1-001",
                "source_group_id": "cdp1-001",
            }
        ],
    )
    human = _write(
        tmp_path / "dev.jsonl",
        [
            {"pair_id": "D1-1", "tur": "tuzak", "kategori": "kisi", "cumle_1": "C", "cumle_2": "D"},
            {
                "pair_id": "D1-2",
                "tur": "ayni_anlam",
                "kategori": "yazim_farki",
                "cumle_1": "E",
                "cumle_2": "F",
            },
        ],
    )
    assert score.load_pairs("pool", pool) == [
        score.PairRow(
            "pool/cdp1-001-uzak", "pool", "cdp1-001", "paraphrase", "uzak", True, "A", "B"
        )
    ]
    assert score.load_pairs("human", human) == [
        score.PairRow("human/D1-1", "human", "D1-1", "person", "person", False, "C", "D"),
        score.PairRow("human/D1-2", "human", "D1-2", "ascii_mixed", "ascii_mixed", True, "E", "F"),
    ]


def _logprobs(**values: float) -> dict[str, Any]:
    top = [{"token": token, "logprob": value} for token, value in values.items()]
    return {"choices": [{"logprobs": {"content": [{"token": "x", "top_logprobs": top}]}}]}


def test_yes_score_adds_every_spelling_of_the_word() -> None:
    body = _logprobs(Evet=math.log(0.3), ev=math.log(0.3), Hay=math.log(0.2), even=math.log(0.1))
    assert score.yes_no_log_odds(body) == pytest.approx(math.log(0.6 / 0.2))


def test_missing_side_is_bounded_by_the_least_likely_listed_token() -> None:
    body = _logprobs(evet=-0.1, foo=-9.0)
    assert score.yes_no_log_odds(body) == pytest.approx(-0.1 + 9.0)
    with pytest.raises(ValueError, match="neither"):
        score.yes_no_log_odds(_logprobs(foo=-0.1))


def test_requests_put_the_stored_message_first(cfg: score.StudyConfig) -> None:
    path, plain = score.build_request(cfg, "rerank_default", "DEPO", "YENI")
    assert (path, plain) == (
        "rerank",
        {"model": "qwen3-reranker-8b", "query": "YENI", "documents": ["DEPO"]},
    )
    assert "instruction" in score.build_request(cfg, "rerank_instruct", "DEPO", "YENI")[1]
    path, chat = score.build_request(cfg, "llm_small", "DEPO", "YENI")
    content = chat["messages"][0]["content"]
    assert path == "chat/completions"
    assert content.index("DEPO") < content.index("YENI")
    assert (chat["temperature"], chat["logprobs"], chat["top_logprobs"]) == (0.0, True, 20)
    assert chat["chat_template_kwargs"] == {"enable_thinking": False}


def _reranker(calls: list[dict[str, Any]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        usage = {"prompt_tokens": 9, "total_tokens": 9, "evren": {"credits_charged_cr": "0.0001"}}
        body = {"model": "v/r", "usage": usage, "results": [{"index": 0, "relevance_score": 0.25}]}
        return httpx.Response(200, json=body)

    return httpx.MockTransport(handler)


async def test_scores_each_pair_once_and_resumes(tmp_path: Path, cfg: score.StudyConfig) -> None:
    calls: list[dict[str, Any]] = []
    journal = tmp_path / "scores.jsonl"
    async with EvrenCaller("http://e.test/v1", "k", transport=_reranker(calls)) as caller:
        await score.score_rows(caller, cfg, "rerank_default", [_row("a-1")], journal)
        await score.score_rows(caller, cfg, "rerank_default", [_row("a-1"), _row("b-1")], journal)
    assert len(calls) == 2
    records = score.read_records(journal)
    assert [(r["scorer"], r["key"], r["score"]) for r in records] == [
        ("rerank_default", "a-1", 0.25),
        ("rerank_default", "b-1", 0.25),
    ]
    assert records[0]["revision"] == "qwen3-reranker-8b@v/r"
    assert (records[0]["tokens_in"], records[0]["credits_cr"]) == (9, 0.0001)
    assert records[0]["latency_ms"] > 0


async def test_embeds_normalized_text_and_keeps_the_order(cfg: score.StudyConfig) -> None:
    sent: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        texts = json.loads(request.content)["input"]
        sent.append(texts)
        data = [{"index": i, "embedding": [float(len(t)), 1.0]} for i, t in enumerate(texts)]
        return httpx.Response(200, json={"model": "v/e", "data": data[::-1]})

    transport = httpx.MockTransport(handler)
    async with EvrenCaller("http://e.test/v1", "k", transport=transport) as caller:
        vectors, revision = await score.embed_texts(
            caller, cfg, "cos_instruct", ["KISA Metin", "a", "KISA Metin"], batch=1
        )
    assert revision == "qwen3-embedding-8b@v/e"
    assert sorted(text for batch in sent for text in batch) == sorted(
        cfg.scorers["cos_instruct"].template.format(text=t) for t in ("kısa metin", "a")
    )
    assert set(vectors) == {"KISA Metin", "a"}
    assert np.linalg.norm(vectors["a"]) == pytest.approx(1.0)


def test_nearest_messages_come_first() -> None:
    vectors = {
        "s1": np.array([1.0, 0.0]),
        "s2": np.array([0.8, 0.6]),
        "s3": np.array([0.0, 1.0]),
        "q": np.array([0.6, 0.8]),
    }
    assert score.nearest("q", ["s1", "s2", "s3"], vectors, k=2) == ["s2", "s3"]
