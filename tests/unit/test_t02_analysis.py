"""T02 offline-vs-online comparison on synthetic records, without store or network I/O."""

import json
import math
from typing import Any

import pytest
from scripts.t02_analysis import (
    MARGIN,
    analyze,
    macro_factors,
    online_score,
    record_score,
    render_markdown,
    simulate_cascade,
    with_corrected_golds,
)

from sayzek.sim.b0_b1 import RouteItem, TierPricing
from sayzek.store import OutputRecord
from sayzek.telemetry import hash_text

PACKAGES = {
    "extraction": "em_f1",
    "numeric": "numeric",
    "classification": "label",
    "agent": "state_match",
}
PRICES = {
    "small": TierPricing(
        name="s", tier="small", revision="r", price_per_1m_in_usd=1.0, price_per_1m_out_usd=2.0
    ),
    "medium": TierPricing(
        name="m", tier="medium", revision="r", price_per_1m_in_usd=2.0, price_per_1m_out_usd=4.0
    ),
    "large": TierPricing(
        name="l", tier="large", revision="r", price_per_1m_in_usd=10.0, price_per_1m_out_usd=20.0
    ),
}


def item(item_id: str, package: str = "extraction") -> RouteItem:
    return RouteItem(
        item_id=item_id,
        prompt=f"Soru {item_id}",
        gold_answer="7" if package == "numeric" else "cevap",
        package=package,
        scorer_type="em_f1" if package == "agent" else PACKAGES[package],
        template_id=f"t-{item_id}",
        source_group_id=f"s-{item_id}",
    )


def record(
    text: str, *, logprob: float | None = -0.1, tin: int = 10, tout: int = 5
) -> OutputRecord:
    return OutputRecord(
        content_hash="h",
        item_id="i",
        tier="small",
        model_name="m",
        model_revision="r",
        sampling_params_json="{}",
        repeat_idx=0,
        response_text=text,
        tokens_in=tin,
        tokens_out=tout,
        latency_ms=1.0,
        logprobs_json=None if logprob is None else json.dumps({"content": [{"logprob": logprob}]}),
    )


def answer(it: RouteItem) -> str:
    return it.gold_answer


def make_items() -> list[RouteItem]:
    return [item(f"{p[:3]}-{n}", p) for p in PACKAGES for n in range(2)]


def lookup_factory(items: list[RouteItem], wrong: set[tuple[str, str, int]] | None = None) -> Any:
    by_id = {it.item_id: it for it in items}
    wrong = wrong or set()

    def lookup(it: RouteItem, tier: str, rep: int) -> OutputRecord:
        text = "yanlis" if (it.item_id, tier, rep) in wrong else answer(by_id[it.item_id])
        return record(text)

    return lookup


def row(policy: str, it: RouteItem, tiers: list[str], *, text: str | None = None) -> dict[str, Any]:
    hops = [
        {
            "tier": t,
            "tokens_in": 10 if t != "embedding" else 3,
            "tokens_out": 0 if t == "embedding" else 5,
            "cached": 0,
            "weighted": 15.0 if t != "embedding" else 3.0,
        }
        for t in tiers
    ]
    return {
        "policy": policy,
        "item_id": it.item_id,
        "hops": hops,
        "sha": hash_text("user:" + it.prompt),
        "status": 200,
        "message": {"content": answer(it) if text is None else text},
        "tier": tiers[-1],
        "cosine": 0.99 if policy == "B3c" else None,
    }


def all_rows(items: list[RouteItem]) -> list[dict[str, Any]]:
    rows = []
    for it in items:
        rows.append(row("B1", it, ["large"]))
        rows.append(row("B3c", it, ["embedding", "small"]))
        rows.append(row("B4", it, ["small"]))
    return rows


def run(items: list[RouteItem], rows: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
    return analyze(
        rows=rows,
        items=items,
        lookup=kwargs.pop("lookup", lookup_factory(items)),
        decisions={it.item_id: ["small", 0.9] for it in items},
        components={it.item_id: i for i, it in enumerate(items)},
        prices=PRICES,
        run_summary=kwargs.pop("run_summary", {"stop": None, "weighted_tokens": 100.0}),
        n_resamples=200,
        **kwargs,
    )


def test_macro_factors_reweight_packages_to_prereg_mix() -> None:
    items = [item("e1"), item("e2"), item("e3"), item("n1", "numeric")]
    factors = macro_factors(items)
    # extraction 250 and numeric 200 renormalized: 5/9 and 4/9; N=4.
    assert factors["e1"] == pytest.approx(5 / 9 * 4 / 3)
    assert factors["n1"] == pytest.approx(4 / 9 * 4 / 1)
    assert sum(factors.values()) / len(factors) == pytest.approx(1.0)


def test_online_score_matches_stored_record_scoring() -> None:
    it = item("e1")
    assert online_score(it, {"content": "cevap"}) == record_score(it, record("cevap"))
    assert online_score(it, {"content": None}) == record_score(it, record(""))


def test_simulated_cascade_uses_calibrated_temperature_and_threshold() -> None:
    it = item("e1")

    def lookup(conf: dict[str, float | None]) -> Any:
        return lambda _it, tier, _rep: record("x", logprob=conf[tier])

    # exp(-0.1 / 0.5) = 0.82 >= 0.60 stops at small.
    assert [t for t, _ in simulate_cascade(it, 0, lookup({"small": -0.1}))] == ["small"]
    # exp(-0.4 / 0.5) = 0.45 < 0.60 although exp(-0.4) = 0.67 would pass at T=1.
    path = simulate_cascade(it, 0, lookup({"small": -0.4, "medium": -0.1}))
    assert [t for t, _ in path] == ["small", "medium"]
    # Missing logprobs count as zero confidence and escalate to the last tier.
    path = simulate_cascade(it, 0, lookup({"small": None, "medium": None, "large": None}))
    assert [t for t, _ in path] == ["small", "medium", "large"]


def test_simulated_cascade_looks_only_at_the_answer_after_the_thinking() -> None:
    tokens = [
        {"token": t, "logprob": lp} for t, lp in (("hm", -9.0), ("</think>", 0.0), ("x", 0.0))
    ]
    thought = record("x").model_copy(update={"logprobs_json": json.dumps({"content": tokens})})
    path = simulate_cascade(item("e1"), 0, lambda _it, _tier, _rep: thought)
    assert [tier for tier, _ in path] == ["small"]


def test_identical_online_and_offline_scores_agree() -> None:
    items = make_items()
    result = run(items, all_rows(items))
    for policy in ("B1", "B3c", "B4"):
        primary = result["policies"][policy]["primary"]
        assert primary["mean_diff"] == pytest.approx(0.0)
        assert primary["ci_low"] == pytest.approx(0.0)
        assert primary["status"] == "agree"
        assert result["policies"][policy]["n_success"] == len(items)
    assert result["policies"]["B3c"]["decisions"]["agreement"] == len(items)
    assert result["policies"]["B3c"]["decisions"]["cosine_min"] == pytest.approx(0.99)


def test_offline_reference_is_mean_of_three_repeats() -> None:
    items = make_items()
    target = items[0]
    lookup = lookup_factory(items, wrong={(target.item_id, "large", 0)})
    result = run(items, all_rows(items), lookup=lookup)
    b1 = result["policies"]["B1"]
    by_item = {r["item_id"]: r for r in b1["items"]}
    assert by_item[target.item_id]["offline_mean"] == pytest.approx(200 / 3)
    assert by_item[target.item_id]["offline_repeat0"] == pytest.approx(0.0)
    assert by_item[target.item_id]["diff"] == pytest.approx(100 / 3)
    assert b1["sensitivity_repeat0"]["mean_diff"] > b1["primary"]["mean_diff"] > 0


def test_large_online_drop_is_disagreement() -> None:
    items = make_items()
    rows = [
        r if r["policy"] != "B1" else {**r, "message": {"content": "yanlis"}}
        for r in all_rows(items)
    ]
    result = run(items, rows)
    primary = result["policies"]["B1"]["primary"]
    assert primary["mean_diff"] < -MARGIN
    assert primary["status"] == "disagree"


def test_early_stop_is_descriptive_and_missing_package_not_evaluated() -> None:
    items = make_items()
    result = run(items, all_rows(items), run_summary={"stop": "errors", "weighted_tokens": 1.0})
    assert result["policies"]["B1"]["primary"]["status"] == "descriptive"
    rows = [r for r in all_rows(items) if not r["item_id"].startswith("age")]
    result = run(items, rows)
    assert result["policies"]["B1"]["primary"]["status"] == "not_evaluated"
    assert result["policies"]["B1"]["n_missing"] == 2


def test_failed_rows_are_excluded_and_counted() -> None:
    items = make_items()
    rows = all_rows(items)
    failed = {**rows[0], "status": 502}
    failed.pop("message")
    result = run(items, [failed, *rows[1:]])
    assert result["policies"]["B1"]["n_success"] == len(items) - 1
    assert result["policies"]["B1"]["n_failed"] == 1


def test_embedding_failure_fallback_is_counted_separately() -> None:
    items = make_items()
    rows = all_rows(items)
    idx = next(i for i, r in enumerate(rows) if r["policy"] == "B3c")
    rows[idx] = row("B3c", items[0], ["embedding", "large"])
    del rows[idx]["hops"][0]["weighted"]
    rows[idx]["hops"][0]["cancelled"] = True
    rows[idx]["cosine"] = None
    decisions = run(items, rows)["policies"]["B3c"]["decisions"]
    assert decisions["embedding_errors"] == 1
    assert decisions["fallback_successes"] == 1
    assert decisions["agreement"] == len(items) - 1


def test_costs_use_actual_chat_hops_and_keep_embedding_separate() -> None:
    items = make_items()
    cost = run(items, all_rows(items))["policies"]["B3c"]["cost"]
    per_hop = (10 * 1.0 + 5 * 2.0) / 1_000_000
    assert cost["online_cr"] == pytest.approx(len(items) * per_hop)
    assert cost["offline_cr"] == pytest.approx(len(items) * per_hop)
    assert cost["online_chat_weighted_tokens"] == pytest.approx(15.0 * len(items))
    assert cost["online_embedding_weighted_tokens"] == pytest.approx(3.0 * len(items))
    assert cost["embedding_cost"] == "TODO(ölçülecek)"
    # Raw chat tokens ignore the provider's prefix-cache discount (amendment 2026-12-19).
    assert cost["online_chat_raw_tokens"] == 15 * len(items)
    assert cost["offline_raw_tokens"] == pytest.approx(15 * len(items))


def test_raw_tokens_ignore_cache_discount_and_retries_are_reported() -> None:
    items = make_items()
    rows = all_rows(items)
    for r in rows:
        for hop in r["hops"]:
            if hop["tier"] != "embedding":
                hop.update(cached=8, weighted=7.24, capacity_retries=1)
    result = run(
        items,
        rows,
        run_summary={
            "stop": None,
            "weighted_tokens": 1.0,
            "capacity_retries": 3,
            "capacity_wait_s": 45.0,
        },
    )
    cost = result["policies"]["B4"]["cost"]
    assert cost["online_chat_raw_tokens"] == 15 * len(items)
    assert cost["online_chat_weighted_tokens"] == pytest.approx(7.24 * len(items))
    assert result["policies"]["B4"]["capacity_retries"] == len(items)
    assert result["run"]["capacity_retries"] == 3
    assert result["run"]["capacity_wait_s"] == 45.0


def test_b4_reports_offline_and_online_tier_distributions() -> None:
    items = make_items()
    b4 = run(items, all_rows(items))["policies"]["B4"]
    assert b4["tiers"]["online"] == {"small": len(items)}
    assert b4["tiers"]["offline_repeats"] == {"small": 3 * len(items)}
    assert math.isclose(b4["macro"]["offline_own_path"], b4["macro"]["online"])


def test_rejects_duplicate_rows_and_prompt_mismatch() -> None:
    items = make_items()
    rows = all_rows(items)
    with pytest.raises(ValueError, match="Duplicate"):
        run(items, [*rows, rows[0]])
    bad = {**rows[0], "sha": "0" * 64}
    with pytest.raises(ValueError, match="Prompt hash"):
        run(items, [bad, *rows[1:]])


def test_a_run_of_one_policy_reports_only_that_policy() -> None:
    its = make_items()
    rows = [r for r in all_rows(its) if r["policy"] == "B3c"]
    result = run(its, rows, policies=("B3c",))
    assert list(result["policies"]) == ["B3c"]
    assert result["policies"]["B3c"]["n_missing"] == 0
    assert "| B1 |" not in "\n".join(render_markdown(result))


def test_markdown_has_one_row_per_policy() -> None:
    items = make_items()
    lines = render_markdown(run(items, all_rows(items)))
    assert sum(line.startswith("| B") for line in lines) >= 3
    assert any("[-3" in line or "±3" in line for line in lines)


def test_corrected_golds_replace_the_old_ones_and_drop_removed_questions() -> None:
    old = make_items()
    changed = old[0].model_copy(update={"gold_answer": "düzeltilmiş"})
    corrected = [changed, *old[1:-1], item("başka-soru")]
    rows = all_rows(old)

    items, kept = with_corrected_golds(old, rows, corrected)

    assert items == [changed, *old[1:-1]]
    assert kept == [r for r in rows if r["item_id"] != old[-1].item_id]
    result = analyze(
        rows=kept,
        items=items,
        lookup=lookup_factory(old),
        decisions={it.item_id: ["small", 0.9] for it in old},
        components={it.item_id: n for n, it in enumerate(old)},
        prices=PRICES,
        run_summary={},
        n_resamples=50,
    )
    b1 = result["policies"]["B1"]
    assert (b1["n_target"], b1["n_success"]) == (len(old) - 1, len(old) - 1)
    # Both the live and the stored answer still give the old gold of the changed question.
    row_of = {r["item_id"]: r for r in b1["items"]}
    assert (row_of[changed.item_id]["online"], row_of[changed.item_id]["offline_mean"]) == (0, 0)
