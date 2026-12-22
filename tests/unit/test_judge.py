"""TDD tests for Kart O: provider-agnostic independent rubric judge and calibration metrics."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
import yaml

from sayzek.sim import RouteItem
from sayzek.sim.b0_b1 import load_tier_pricing, resolve_output_key
from sayzek.store import ImmutableParquetStore, OutputRecord


class _FakeJudgeBackend:
    """Deterministic in-memory JudgeBackend making zero network calls."""

    def __init__(self, responses: dict[str, str] | list[str]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, str]] = []
        self._idx = 0

    async def complete(self, system_prompt: str, user_prompt: str, *, model_id: str):  # type: ignore[no-untyped-def]
        from sayzek.scoring.judge import JudgeRawResponse

        self.calls.append((model_id, system_prompt, user_prompt))
        if isinstance(self.responses, list):
            text = self.responses[self._idx]
            self._idx += 1
        else:
            matched_key = next((k for k in self.responses if k in user_prompt), "")
            text = self.responses[matched_key]
        return JudgeRawResponse(text=text, tokens_in=120, tokens_out=45)


def test_judge_independence_rejects_tier_and_generator_families() -> None:
    """Hard independence guard blocks Google/Gemma, Qwen, ZAI/GLM, and DeepSeek families."""
    from sayzek.scoring.judge import JudgeIndependenceError, assert_independent_judge_model

    forbidden = [
        ("google/gemma-4-31b", None),
        ("gemma-4-31b", None),
        ("qwen/qwen3.8-flash-next", None),
        ("Qwen3.8-Flash", None),
        ("zai/glm-5.3-fp8", None),
        ("glm-5.3", None),
        ("zhipu/glm-4", None),
        ("deepseek-v4.1-flash", None),
        ("deepseek/deepseek-chat", None),
        ("custom-model", "google"),
        ("custom-model", "Qwen-Cloud"),
        ("custom-model", "ZhipuAI"),
    ]
    for model_id, provider in forbidden:
        with pytest.raises(JudgeIndependenceError):
            assert_independent_judge_model(model_id, provider=provider)

    for ok_model, ok_prov in [
        ("anthropic/claude-sonnet-4", "anthropic"),
        ("openai/gpt-4.1-mini", "openai"),
        ("meta-llama/llama-3.3-70b-instruct", "together"),
        ("mistral-large-latest", "mistral"),
    ]:
        assert_independent_judge_model(ok_model, provider=ok_prov)


def test_build_prompt_and_parse_judge_json_weighted_and_errors() -> None:
    """Prompt sets fixed version & anti-verbosity rule; JSON parser validates criteria strictly."""
    from sayzek.scoring.judge import (
        JUDGE_PROMPT_VERSION,
        JudgeInput,
        JudgeParseError,
        build_judge_prompt,
        parse_judge_json,
    )

    item = RouteItem(
        item_id="cmp-1",
        package="comparison",
        prompt="Kaynak 1: A=10.\nKaynak 2: B=20.\n\nSoru: Hangisi büyüktür?",
        gold_answer="B büyüktür.",
        scorer_type="rubric",
        rubric=["B'nin büyük olduğunu belirtir.", "Kaynak 1'i doğrular."],
        template_id="t1",
        source_group_id="g1",
    )
    j_in = JudgeInput(
        item_id=item.item_id,
        question="Hangisi büyüktür?",
        sources="Kaynak 1: A=10.\nKaynak 2: B=20.",
        rubric=list(item.rubric or []),
        response_text="B büyüktür.",
        rubric_weights=[1, 0],
    )
    prompt = build_judge_prompt(j_in)
    assert prompt.prompt_version == JUDGE_PROMPT_VERSION == "judge-v1.0"
    assert "uzun" in prompt.system_prompt.lower()
    assert "ödüllendirme" in prompt.system_prompt.lower()
    assert "1)" in prompt.user_prompt and "2)" in prompt.user_prompt

    # Weighted score uses only weight=1 criterion (criterion 1=1, criterion 2=0 -> 100.0).
    raw_fenced = (
        "```json\n"
        '{"criteria": [{"index": 1, "score": 1, "reason": "doğru"}, '
        '{"index": 2, "score": 0, "reason": "yok"}]}\n'
        "```"
    )
    verdicts, overall = parse_judge_json(raw_fenced, 2, rubric_weights=[1, 0])
    assert len(verdicts) == 2
    assert overall == pytest.approx(100.0)

    # Unweighted average when weights omitted -> 50.0.
    _, unweighted = parse_judge_json(raw_fenced, 2)
    assert unweighted == pytest.approx(50.0)

    for bad_json in [
        "not json",
        '{"criteria": "bad"}',
        '{"criteria": [{"index": 1, "score": 1}]}',  # missing index 2
        '{"criteria": [{"index": 1, "score": 1}, {"index": 1, "score": 0}]}',  # duplicate
        '{"criteria": [{"index": 1, "score": true}, {"index": 2, "score": 0}]}',  # bool
        '{"criteria": [{"index": 1, "score": 2}, {"index": 2, "score": 0}]}',  # out of range
    ]:
        with pytest.raises(JudgeParseError):
            parse_judge_json(bad_json, 2)


async def test_rubric_judge_async_evaluation_with_fake_backend() -> None:
    """RubricJudge evaluates items via any provider-agnostic JudgeBackend without network."""
    from sayzek.scoring.judge import (
        JUDGE_PROMPT_VERSION,
        JudgeIndependenceError,
        JudgeInput,
        RubricJudge,
    )

    backend = _FakeJudgeBackend(
        [
            json.dumps(
                {
                    "criteria": [
                        {"index": 1, "score": 1, "reason": "tam"},
                        {"index": 2, "score": 0, "reason": "eksik"},
                    ]
                }
            )
        ]
    )
    with pytest.raises(JudgeIndependenceError):
        RubricJudge(backend, model_id="qwen/qwen3.8-flash-next")

    judge = RubricJudge(backend, model_id="anthropic/claude-sonnet-4", provider="anthropic")
    res = await judge.evaluate(
        JudgeInput(
            item_id="cmp-1",
            question="Soru?",
            sources="Kaynak 1: X",
            rubric=["M1", "M2"],
            response_text="Yanıt",
        )
    )
    assert res.item_id == "cmp-1"
    assert res.model_id == "anthropic/claude-sonnet-4"
    assert res.prompt_version == JUDGE_PROMPT_VERSION
    assert res.overall_score == pytest.approx(50.0)
    assert res.tokens_in == 120 and res.tokens_out == 45
    assert len(backend.calls) == 1


def test_weighted_kappa_and_spearman_correlation() -> None:
    """Core stats helpers compute weighted Cohen kappa and Spearman rho accurately."""
    from sayzek.stats.agreement import spearman_correlation, weighted_cohen_kappa

    assert weighted_cohen_kappa([0, 1, 2, 2], [0, 1, 2, 2]) == pytest.approx(1.0)
    assert weighted_cohen_kappa([0, 0, 0], [0, 0, 0]) is None
    q_kappa = weighted_cohen_kappa([0, 1, 2, 3, 2, 1], [0, 2, 2, 3, 1, 1], weights="quadratic")
    l_kappa = weighted_cohen_kappa([0, 1, 2, 3, 2, 1], [0, 2, 2, 3, 1, 1], weights="linear")
    assert q_kappa is not None and l_kappa is not None
    assert 0.0 < q_kappa < 1.0 and 0.0 < l_kappa < 1.0

    with pytest.raises(ValueError):
        weighted_cohen_kappa([0, 1], [0])
    with pytest.raises(ValueError):
        weighted_cohen_kappa([0, 1], [0, 1], weights="cubic")  # type: ignore[arg-type]

    assert spearman_correlation([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman_correlation([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)
    # With ties
    rho_ties = spearman_correlation([1, 2, 2, 4], [10, 20, 20, 30])
    assert rho_ties == pytest.approx(1.0)
    # Constant sequence -> None
    assert spearman_correlation([1, 1, 1], [1, 2, 3]) is None


def test_analyze_judge_calibration_and_cost_estimator(tmp_path: Path) -> None:
    """Calibration analyzer computes kappa, Spearman length-score, per-tier bias, and cost est."""
    from scripts.analyze_judge_calibration import (
        analyze_calibration,
        estimate_comparison_judge_cost,
    )

    human_csv = tmp_path / "human.csv"
    key_csv = tmp_path / "key.csv"
    judge_jsonl = tmp_path / "judge.jsonl"

    rows = [
        ("CAL-0001", "cmp-1", "small", "kısa", "100", 100.0),
        ("CAL-0002", "cmp-1", "medium", "orta uzunlukta yanıt", "50", 50.0),
        (
            "CAL-0003",
            "cmp-1",
            "large",
            "çok daha uzun ve detaylı bir model yanıtı burada",
            "100",
            100.0,
        ),
        ("CAL-0004", "cmp-2", "small", "az", "0", 0.0),
        ("CAL-0005", "cmp-2", "medium", "biraz daha uzun", "50", 50.0),
        ("CAL-0006", "cmp-2", "large", "en uzun kapsamlı analiz metni ve maddeleri", "100", 100.0),
    ]
    with human_csv.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["row_id", "item_id", "yanit", "genel_puan", "R1", "R2"])
        w.writeheader()
        for rid, iid, _tier, resp, h_score, _j_score in rows:
            w.writerow(
                {
                    "row_id": rid,
                    "item_id": iid,
                    "yanit": resp,
                    "genel_puan": h_score,
                    "R1": int(int(h_score) >= 50),
                    "R2": int(int(h_score) == 100),
                }
            )

    with key_csv.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["row_id", "item_id", "tier"])
        w.writeheader()
        for rid, iid, tier, _resp, _h_score, _j_score in rows:
            w.writerow({"row_id": rid, "item_id": iid, "tier": tier})

    judge_jsonl.write_text(
        "".join(
            json.dumps(
                {
                    "row_id": rid,
                    "item_id": iid,
                    "overall_score": j_score,
                    "criteria": [
                        {"index": 1, "score": int(j_score >= 50)},
                        {"index": 2, "score": int(j_score == 100)},
                    ],
                }
            )
            + "\n"
            for rid, iid, _tier, _resp, _h_score, j_score in rows
        ),
        encoding="utf-8",
    )

    rep = analyze_calibration(human_csv, judge_jsonl, key_path=key_csv)
    assert rep.n_rows == 6
    assert rep.weighted_kappa_quadratic == pytest.approx(1.0)
    assert rep.weighted_kappa_linear == pytest.approx(1.0)
    assert rep.passes_adr010_kappa is None
    assert rep.pass80_kappa == rep.criterion_kappa == 1.0
    assert set(rep.per_tier_bias.keys()) == {"large", "medium", "small"}
    assert rep.per_tier_bias["large"].bias == pytest.approx(0.0)
    assert rep.length_score_spearman_judge is not None

    # Cost estimator on synthetic store without live calls.
    models_yaml = tmp_path / "models.yaml"
    models_yaml.write_text(
        yaml.safe_dump(
            {
                "defaults": {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
                "tiers": {
                    "small": {"name": "m-s", "revision": "m-s@v"},
                    "medium": {"name": "m-m", "revision": "m-m@v"},
                    "large": {"name": "m-l", "revision": "m-l@v"},
                },
            }
        ),
        encoding="utf-8",
    )
    tiers = load_tier_pricing(models_yaml)
    store = ImmutableParquetStore(tmp_path / "store")
    cmp_item = RouteItem(
        item_id="cmp-1",
        package="comparison",
        prompt="Kaynak 1: A.\n\nSoru: Nedir?",
        gold_answer="A",
        scorer_type="rubric",
        rubric=["M1", "M2"],
        template_id="t1",
        source_group_id="g1",
    )
    ds_path = tmp_path / "ds.jsonl"
    ds_path.write_text(cmp_item.model_dump_json() + "\n", encoding="utf-8")
    sp = {"temperature": 0.7}
    for t_name, tier in tiers.items():
        for rep_idx in range(3):
            key = resolve_output_key(
                key_version="v1",
                item=cmp_item,
                tier=tier,
                model_revision=tier.revision,
                sampling_params=sp,
                repeat_idx=rep_idx,
                base_seed=42,
            )
            store.put(
                OutputRecord(
                    content_hash=key,
                    item_id="cmp-1",
                    tier=t_name,
                    model_name=tier.name,
                    model_revision=tier.revision,
                    sampling_params_json="{}",
                    repeat_idx=rep_idx,
                    response_text="Cevap metni burada yer alıyor.",
                    tokens_in=50,
                    tokens_out=20,
                    latency_ms=10.0,
                    schema_version=2,
                )
            )

    est_todo = estimate_comparison_judge_cost(
        ds_path,
        tmp_path / "store",
        models_yaml,
        sampling_params=sp,
    )
    assert est_todo.evaluated_calls == 9
    assert est_todo.price_per_1m_in_usd == "TODO(proje sahibi)"
    assert est_todo.estimated_cost_usd == "TODO(proje sahibi)"

    est_priced = estimate_comparison_judge_cost(
        ds_path,
        tmp_path / "store",
        models_yaml,
        sampling_params=sp,
        price_per_1m_in_usd=3.0,
        price_per_1m_out_usd=15.0,
    )
    assert isinstance(est_priced.estimated_cost_usd, float)
    assert est_priced.estimated_cost_usd > 0.0
