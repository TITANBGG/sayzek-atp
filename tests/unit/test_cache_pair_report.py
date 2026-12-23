"""Tests for the analysis of the cache pair scores (`scripts/cache_pair_report.py`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scripts import cache_pair_report as report
from scripts.score_cache_pairs import (
    PairRow,
    StudyConfig,
    candidate_rows,
    load_study_config,
    load_vectors,
)

from sayzek.sim.baselines import binary_auroc

CONFIG = Path(__file__).resolve().parents[2] / "configs/experiments/cache-verifiers-1.yaml"


def _rows(n_groups: int) -> list[PairRow]:
    rows = []
    for g in range(n_groups):
        name = f"g{g:03d}"
        rows.append(PairRow(f"{name}-p", "pool", name, "paraphrase", "yakin", True, "a", "b"))
        rows.append(PairRow(f"{name}-t", "pool", name, "negation", "tuzak_1", False, "a", "c"))
    return rows


def test_threshold_is_the_highest_trap_that_must_be_refused() -> None:
    assert report.strict_threshold([0.2, 0.9, 0.5], allowed_share=0.0) == 0.9
    traps = [i / 200 for i in range(200)]
    assert report.strict_threshold(traps, allowed_share=0.01) == traps[-3]


def test_accepts_every_score_when_no_trap_is_left() -> None:
    assert report.strict_threshold([], allowed_share=0.0) == float("-inf")


def test_held_out_groups_do_not_choose_their_own_threshold() -> None:
    rows = _rows(10)
    folds = report.assign_folds(rows, k=5, seed=42)
    scores = {r.key: 0.5 if r.positive else 0.1 for r in rows}
    scores["g003-t"] = 0.8  # one trap that beats every paraphrase
    hits = report.cross_validated_hits(rows, scores, folds, allowed_share=0.0)
    fold = folds["g003"]
    assert hits["g003-t"]
    for row in rows:
        if row.positive:
            assert hits[row.key] == (folds[row.group] == fold)
    assert sorted(set(folds.values())) == [0, 1, 2, 3, 4]


def test_other_ways_to_deal_the_folds_change_the_number_of_false_hits() -> None:
    rows = _rows(10)
    scores = {r.key: 0.85 if r.positive else 0.1 for r in rows}
    scores |= {"g003-t": 0.9, "g007-t": 0.8}
    result = report.fold_sensitivity(rows, scores, k=5, seeds=range(200))
    # The highest trap always passes, because no other fold holds a higher one. The second trap
    # passes only when both sit in the same fold, which happens for one of the nine other places.
    assert result["false_hits"].keys() == {1, 2}
    assert sum(result["false_hits"].values()) == 200
    assert result["false_hits"][2] == pytest.approx(200 / 9, abs=15)
    assert result["worst_upper_bound"] == pytest.approx(report.upper_bound(2, 10))
    # Paraphrases pass only in the fold that holds the highest trap: two groups of ten.
    assert (result["paraphrase_hit_rate_min"], result["paraphrase_hit_rate_max"]) == (0.2, 0.2)


def test_folds_command_reads_the_pool_only(tmp_path: Path) -> None:
    _, rows = _study(tmp_path)
    pairs = tmp_path / "pool.jsonl"
    _jsonl(
        pairs,
        [
            {
                "pair_id": row.key.partition("/")[2],
                "category": row.category,
                "label": "positive" if row.positive else "hard_negative",
                "query_a": row.stored,
                "query_b": row.incoming,
                "source_group_id": row.group,
            }
            for row in rows
            if row.source == "pool"
        ],
    )
    out = tmp_path / "folds.json"
    args = ["folds", "--config", str(CONFIG), "--pool", str(pairs), "--splits", "20"]
    assert report.main([*args, "--scores-dir", str(tmp_path), "--out", str(out)]) == 0
    result = json.loads(out.read_text("utf-8"))
    assert result.keys() == {"cos_plain", "rerank_default", "llm_small"}
    assert result["llm_small"]["false_hits"] == {"0": 20}
    assert result["llm_small"]["paraphrase_hit_rate_min"] == 1.0


def test_upper_bound_matches_known_values() -> None:
    assert report.upper_bound(0, 200) == pytest.approx(1 - 0.05 ** (1 / 200))
    assert report.upper_bound(4, 500) == pytest.approx(0.0182, abs=1e-4)
    assert report.upper_bound(5, 500) > 0.02
    assert report.upper_bound(3, 3) == 1.0


def test_auroc_interval_agrees_with_the_exact_statistic() -> None:
    rng = np.random.default_rng(0)
    rows = _rows(40)
    scores = {r.key: float(rng.normal(1.0 if r.positive else 0.0)) for r in rows}
    scores["g000-p"] = scores["g001-t"]  # a tie counts half
    weights = report.group_weights(rows, n=2000, seed=42)
    value, low, high = report.auroc_interval(rows, scores, weights)
    exact = binary_auroc([r.positive for r in rows], [scores[r.key] for r in rows])
    assert value == pytest.approx(exact)
    assert low < value < high
    perfect = {r.key: float(r.positive) for r in rows}
    assert report.auroc_interval(rows, perfect, weights) == (1.0, 1.0, 1.0)


def test_rate_interval_resamples_whole_groups() -> None:
    rows = [r for r in _rows(50) if r.positive]
    hits = {r.key: i < 30 for i, r in enumerate(rows)}
    weights = report.group_weights(rows, n=4000, seed=42)
    value, low, high = report.rate_interval(rows, hits, weights)
    assert value == 0.6
    assert low == pytest.approx(0.46, abs=0.03)
    assert high == pytest.approx(0.74, abs=0.03)


def test_names_the_features_that_make_the_signature_refuse() -> None:
    assert report.veto_reasons("Kapıyı kilitle.", "Kapıyı kilitle!") == []
    assert report.veto_reasons("Kapıyı kilitledim.", "Kapıyı kilitledin.") == ["persons"]
    assert "question" in report.veto_reasons("Tamirci geldi.", "Tamirci geldi mi?")


@pytest.mark.parametrize(
    ("false_hits", "traps", "hit_rate", "suitable"),
    [(4, 500, 0.6, True), (5, 500, 0.9, False), (0, 500, 0.59, False)],
)
def test_reading_rule(false_hits: int, traps: int, hit_rate: float, suitable: bool) -> None:
    assert report.is_suitable(false_hits, traps, hit_rate) is suitable


def test_test_size_table() -> None:
    table = {row["traps"]: row for row in report.size_table([200, 500], [0.005])}
    assert table[200]["allowed_errors"] == 0
    assert table[500]["allowed_errors"] == 4
    assert table[200]["pass_probability"]["0.005"] == pytest.approx(0.995**200)
    assert table[500]["pass_probability"]["0.005"] == pytest.approx(0.891, abs=0.002)
    assert report.size_table([100], [0.005])[0]["allowed_errors"] is None


def test_size_command_covers_the_sizes_offered_to_the_owner() -> None:
    """The report compares the planned 200 traps with 390 and 460, so one command prints them."""
    allowed = {
        row["traps"]: row["allowed_errors"] for row in report.size_table(report.SIZES, [0.005])
    }
    assert [allowed.get(n) for n in (200, 390, 460)] == [0, 3, 4]


def test_end_to_end_takes_the_first_accepted_candidate() -> None:
    candidates = {"q1": ["g1", "g2"], "q2": ["g2", "g1"], "q3": ["g1", "g2"]}
    accepted = {("q1", "g2"), ("q2", "g2"), ("q2", "g1")}
    served = report.first_accepted(candidates, lambda q, g: (q, g) in accepted)
    assert served == {"q1": "g2", "q2": "g2", "q3": None}


def _twin_rows() -> list[PairRow]:
    """Topics g0 and g1 store the same message; a trap of g0 repeats the message of g2."""
    stored = {"g0": "Kargom çıktı mı?", "g1": "Kargom çıktı mı?", "g2": "Kargom geldi mi?"}
    rows = [
        PairRow(
            f"pool/{group}-yakin",
            "pool",
            group,
            "paraphrase",
            "yakin",
            True,
            text,
            f"yakın {group}",
        )
        for group, text in stored.items()
    ]
    trap = ("entity", "tuzak_1", False, stored["g0"], stored["g2"])
    return [*rows, PairRow("pool/g0-tuzak_1", "pool", "g0", *trap)]


def test_retrieval_finds_a_message_shared_by_two_topics() -> None:
    rows = _twin_rows()
    axis = {"Kargom çıktı mı?": 0, "yakın g0": 0, "yakın g1": 0}
    vectors = {t: np.eye(2)[axis.get(t, 1)] for r in rows for t in (r.stored, r.incoming)}
    assert report.retrieval_report(rows, vectors)["yakin"]["1"] == 1.0


def test_served_message_is_compared_by_its_text() -> None:
    rows = _twin_rows()
    served = {
        "pool/g0-yakin": "g1",  # the same stored message: a hit
        "pool/g1-yakin": "g1",
        "pool/g2-yakin": "g0",  # another message: a false hit
        "pool/g0-tuzak_1": "g2",  # an exact repeat of a stored message: not a false hit
    }
    records = [{"key": f"{key}|1|{group}", "score": 1.0} for key, group in served.items()]
    scores = {row.key: 0.5 for row in rows}
    trial = report.end_to_end_report(load_study_config(CONFIG), rows, scores, records, top_k=1)
    point = trial["no_false_hit"]
    assert (point["paraphrase_hits"], point["paraphrases"]) == (2, 3)
    assert (point["false_hits_on_traps"], point["wrong_topic_served"]) == (0, 1)
    assert point["wrong_topic_pairs"] == [["yakın g2", "Kargom çıktı mı?"]]


def test_asking_only_the_nearest_message_loses_hits_and_saves_calls() -> None:
    rows = _twin_rows()
    nearest = {
        "pool/g0-yakin": ["g2", "g0"],  # its own message is only the second one
        "pool/g1-yakin": ["g1", "g2"],
        "pool/g2-yakin": ["g2", "g0"],
        "pool/g0-tuzak_1": ["g0", "g1"],
    }
    accepted = {"pool/g0-yakin|2|g0", "pool/g1-yakin|1|g1", "pool/g2-yakin|1|g2"}
    keys = [f"{q}|{rank}|{g}" for q, groups in nearest.items() for rank, g in enumerate(groups, 1)]
    records = [{"key": key, "score": 1.0 if key in accepted else float("-inf")} for key in keys]
    scores = {row.key: 0.5 for row in rows}
    two, one = (
        report.end_to_end_report(load_study_config(CONFIG), rows, scores, records, top_k=k)
        for k in (2, 1)
    )
    assert (two["no_false_hit"]["paraphrase_hits"], one["no_false_hit"]["paraphrase_hits"]) == (
        3,
        2,
    )
    assert two["no_false_hit"]["calls_per_message"] == 1.5
    assert one["no_false_hit"]["calls_per_message"] == 1.0


def test_border_report_counts_the_pairs_the_blind_check_removed() -> None:
    dropped = [
        {"pair_id": "a", "label": "hard_negative", "blind_answer": "belirsiz"},
        {"pair_id": "b", "label": "hard_negative", "blind_answer": "belirsiz"},
        {"pair_id": "c", "label": "positive", "blind_answer": "hayir"},
    ]
    scores = {"llm_small": {"dropped/a": 2.0, "dropped/b": 0.5, "dropped/c": -1.0}}
    limits = {"llm_small": {"no_false_hit": 2.0, "one_percent": 1.0, "untuned": 0.0}}
    counts = {"no_false_hit": 0, "one_percent": 1, "untuned": 2}
    nothing = {"no_false_hit": 0, "one_percent": 0, "untuned": 0}
    assert report.border_report(dropped, scores, limits) == {
        "llm_small": {
            "hard_negative/belirsiz": {"pairs": 2, **counts},
            "positive/hayir": {"pairs": 1, **nothing},
        }
    }


def test_border_command_applies_the_thresholds_of_the_study(tmp_path: Path) -> None:
    pair = {
        "pair_id": "g1-tuzak_1",
        "source_group_id": "g1",
        "category": "negation",
        "label": "hard_negative",
        "query_a": "Kargom geldi mi?",
        "query_b": "Kargom gelmedi mi?",
        "blind_answer": "belirsiz",
    }
    _jsonl(tmp_path / "dropped.jsonl", [pair])
    record = {"scorer": "llm_small", "key": "dropped/g1-tuzak_1", "score": 0.7, "revision": "m@1"}
    _jsonl(tmp_path / "scores.jsonl", [record])
    points = {"no_false_hit": {"threshold": 1.0}, "one_percent": {"threshold": 0.5}}
    study = json.dumps({"scorers": {"llm_small": points}})
    (tmp_path / "analysis.json").write_text(study, "utf-8")
    out = tmp_path / "border.json"
    names = {
        "--dropped": "dropped.jsonl",
        "--scores": "scores.jsonl",
        "--analysis": "analysis.json",
    }
    arguments = [part for flag, name in names.items() for part in (flag, str(tmp_path / name))]
    assert report.main(["border", *arguments, "--out", str(out)]) == 0
    assert json.loads(out.read_text("utf-8")) == {
        "llm_small": {
            "hard_negative/belirsiz": {
                "pairs": 1,
                "no_false_hit": 0,
                "one_percent": 1,
                "untuned": 1,
            }
        }
    }


def test_refuses_incomplete_or_mixed_scores() -> None:
    rows = _rows(2)
    records = [{"scorer": "s", "key": r.key, "score": 0.1, "revision": "m@1"} for r in rows]
    assert report.scores_by_scorer(records, rows)["s"][rows[0].key] == 0.1
    with pytest.raises(ValueError, match="g001-t"):
        report.scores_by_scorer(records[:-1], rows)
    with pytest.raises(ValueError, match="revision"):
        report.scores_by_scorer([*records[:-1], {**records[-1], "revision": "m@2"}], rows)


GROUPS = 250


def _study(tmp_path: Path) -> tuple[StudyConfig, list[PairRow]]:
    """A pool where only `llm_small` separates the traps, and two outside sources."""
    cfg = load_study_config(CONFIG)
    cfg = cfg.model_copy(
        update={
            "bootstrap": 200,
            "scorers": {k: cfg.scorers[k] for k in ("cos_plain", "rerank_default", "llm_small")},
        }
    )
    rows = []
    for g in range(GROUPS):
        group, stored = f"g{g:03d}", f"Konu {g} hazır."
        for variant, category in (("yakin", "paraphrase"), ("tuzak_1", "negation")):
            text = f"{variant} {g}"
            positive = category == "paraphrase"
            key = f"pool/{group}-{variant}"
            rows.append(PairRow(key, "pool", group, category, variant, positive, stored, text))
        rows.append(
            PairRow(f"pool/{group}-x", "pool", group, "entity", "tuzak_2", False, stored, f"x {g}")
        )
    ascii_row = ("g000", "ascii_mixed", "ascii", True, "Konu 0 hazır.", "konu 0 hazir")
    rows.append(PairRow("pool/g000-ascii", "pool", *ascii_row))
    rows.append(
        PairRow("human/1", "human", "h1", "paraphrase", "paraphrase", True, "Konu 1 hazır.", "h")
    )
    rows.append(
        PairRow("human/2", "human", "h2", "person", "person", False, "Konu 1 hazır.", "x 1")
    )
    lines = []
    for i, row in enumerate(rows):
        for scorer, score in (
            ("cos_plain", 0.9 - i * 1e-6),
            ("rerank_default", 0.8 if row.positive else 0.2),
            ("llm_small", 3.0 if row.positive else -3.0),
        ):
            lines.append({"scorer": scorer, "key": row.key, "score": score, "revision": "m@1"})
    _jsonl(tmp_path / "scores.jsonl", lines)
    rng = np.random.default_rng(1)
    texts = sorted({text for row in rows for text in (row.stored, row.incoming)})
    base = {text: rng.normal(size=8) for text in texts}
    for row in rows:
        base[row.incoming] = base[row.stored] + 0.01 * base[row.incoming]
    vectors = np.stack([base[t] / np.linalg.norm(base[t]) for t in texts]).astype(np.float32)
    np.savez_compressed(tmp_path / "vectors-cos_plain.npz", texts=np.array(texts), vectors=vectors)
    usage = {"tokens_in": 100, "tokens_out": 1, "retries": 0}
    _jsonl(
        tmp_path / "latency.jsonl",
        [
            {"scorer": s, "key": str(i), "latency_ms": ms + i, **usage}
            for s, ms in (("cos_plain", 100), ("rerank_default", 900), ("llm_small", 300))
            for i in range(5)
        ],
    )
    return cfg, rows


def _jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in records), "utf-8")


def test_whole_report_recommends_the_fastest_suitable_verifier(tmp_path: Path) -> None:
    cfg, rows = _study(tmp_path)
    vectors = load_vectors(tmp_path / "vectors-cos_plain.npz")
    candidates = candidate_rows(rows, vectors, k=2)
    assert len(candidates) == 2 * 3 * GROUPS
    good = {row.key: row.positive for row in rows}
    records = [
        {
            "scorer": "llm_small",
            "key": row.key,
            # the first trap is accepted for another topic, everything else is judged correctly
            "score": 3.0
            if (good[row.key.split("|")[0]] and row.key.endswith(f"|{row.group}"))
            or (row.key.startswith("pool/g000-tuzak_1|2"))
            else -3.0,
        }
        for row in candidates
    ]
    _jsonl(tmp_path / "candidates.jsonl", records)
    result = report.analyze(cfg, rows, tmp_path)

    assert result["recommended"] == "llm_small"
    suitable = {name: scorer["suitable"] for name, scorer in result["scorers"].items()}
    assert suitable == {"cos_plain": False, "rerank_default": True, "llm_small": True}
    pool = result["scorers"]["llm_small"]["no_false_hit"]["pool"]
    assert (pool["false_hits"], pool["traps"]) == (0, 2 * GROUPS)
    assert (pool["paraphrase_hits"], pool["paraphrases"]) == (GROUPS, GROUPS)
    assert pool["hits_by_variant"]["ascii"] == {"pairs": 1, "accepted": 1}
    assert pool["paraphrase_hit_rate"] == {"value": 1.0, "low": 1.0, "high": 1.0}
    assert pool["false_hits_by_category"] == {
        "entity": {"pairs": GROUPS, "accepted": 0},
        "negation": {"pairs": GROUPS, "accepted": 0},
    }
    outside = result["scorers"]["llm_small"]["untuned"]["outside"]["human"]
    assert (outside["paraphrase_hits"], outside["false_hits"]) == (1, 0)
    assert result["retrieval"]["cos_plain"]["yakin"]["1"] == 1.0
    trial = result["end_to_end"]["llm_small"]["no_false_hit"]
    assert trial["paraphrase_hits"] == trial["paraphrases"] == GROUPS
    assert (trial["false_hits_on_traps"], trial["wrong_topic_served"]) == (1, 1)
    nearest_only = result["end_to_end_nearest_only"]["llm_small"]["no_false_hit"]
    assert (nearest_only["paraphrase_hits"], nearest_only["calls_per_message"]) == (GROUPS, 1.0)
    assert nearest_only["false_hits_on_traps"] == 0  # the trap was accepted for its second message
    latency = result["latency"]["llm_small"]
    assert latency["p50_ms"] == 302
    assert latency["list_price_cr"] == pytest.approx((100 * 0.378 + 1.285) / 1e6)
    assert latency["with_minimum_charge_cr"] == 0.0001


def test_command_writes_a_new_file_only(tmp_path: Path) -> None:
    out = tmp_path / "size.json"
    assert report.main(["size", "--out", str(out)]) == 0
    assert [row["traps"] for row in json.loads(out.read_text("utf-8"))] == list(report.SIZES)
    assert report.main(["size", "--out", str(out)]) == 1
