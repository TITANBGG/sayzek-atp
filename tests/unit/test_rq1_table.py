"""Tests for the RQ1 comparison table (`scripts/rq1_table.py`)."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from scripts.rq1_table import (
    cheapest_threshold,
    difference,
    embedding_cost,
    expected_random,
    load_win_rates,
    predict_rule,
    search_rows,
    summarise,
    write_csv,
)
from tests.unit.test_faz1_val_analysis import Fixture, _build

from sayzek.router.types import TierCapabilities
from sayzek.sim import RouteItem


def _item(item_id: str, package: str, group: str | None = None) -> RouteItem:
    return RouteItem(
        item_id=item_id,
        package=package,
        prompt=f"Soru {item_id}",
        gold_answer="1",
        scorer_type="numeric",
        template_id=f"tpl-{group or item_id}",
        source_group_id=f"src-{group or item_id}",
    )


ITEMS = [_item("a", "numeric"), _item("b", "numeric"), _item("c", "agent"), _item("d", "agent")]
SCORES = {
    ("a", "small"): 0.0,
    ("a", "large"): 100.0,
    ("b", "small"): 100.0,
    ("b", "large"): 100.0,
    ("c", "small"): 100.0,
    ("c", "large"): 0.0,
    ("d", "small"): 100.0,
    ("d", "large"): 100.0,
}
CHOICES = {"a": "large", "b": "small", "c": "small", "d": "small"}


def test_random_baseline_deals_the_policy_shares_over_all_questions() -> None:
    # One of four questions goes to large, so every question gets 0.25 large + 0.75 small.
    assert expected_random(ITEMS, SCORES, CHOICES, per_package=False) == pytest.approx(
        [25.0, 100.0, 75.0, 100.0]
    )


def test_package_random_baseline_keeps_the_shares_of_every_package() -> None:
    # Numeric: half large, half small. Agent: always small, as in the policy itself.
    assert expected_random(ITEMS, SCORES, CHOICES, per_package=True) == pytest.approx(
        [50.0, 100.0, 100.0, 100.0]
    )


def test_a_policy_that_only_knows_the_task_type_equals_its_package_random_baseline() -> None:
    by_type = {"a": "large", "b": "large", "c": "small", "d": "small"}
    policy = [SCORES[it.item_id, by_type[it.item_id]] for it in ITEMS]
    assert expected_random(ITEMS, SCORES, by_type, per_package=True) == pytest.approx(policy)


def test_summary_pays_for_every_tier_that_was_tried() -> None:
    costs = {(i, t): c for i in "abcd" for t, c in (("small", 1.0), ("medium", 2.0), ("large", 7))}
    scores = {**SCORES, **{(i, "medium"): 0.0 for i in "abcd"}}
    paths = {"a": ["small", "medium", "large"], "b": ["small"], "c": ["small"], "d": ["small"]}
    row = summarise(ITEMS, paths, scores, costs)
    assert row["cost_cr"] == pytest.approx(10 + 1 + 1 + 1)
    assert row["tier_pct"] == {"small": 75.0, "medium": 0.0, "large": 25.0}
    assert row["packages"] == {"agent": 100.0, "numeric": 100.0}
    assert row["macro"] == pytest.approx(100.0)


def test_embedding_cost_is_added_only_for_policies_that_embed_the_prompt() -> None:
    whole = {"total_tokens": 3_000, "items_embedded": 10}
    subset = {"total_tokens": 3_000, "items_embedded": 5, "mean_tokens": 300.0}
    expected = 1_000 * 300 * 0.037 / 1e6
    assert embedding_cost("B3c_two_stage", 1_000, whole) == pytest.approx(expected)
    assert embedding_cost("task_type_rule_predicted", 1_000, subset) == pytest.approx(expected)
    for name in ("B1_large", "B3a_routellm_bert", "B3c_rule_router", "task_type_rule"):
        assert embedding_cost(name, 1_000, whole) == 0.0


def test_difference_reports_both_intervals_and_skips_t_for_a_single_component() -> None:
    items = [_item(f"i{n}", "numeric") for n in range(8)]
    result = difference(items, [100.0, 0.0] * 4, [0.0] * 8, n_resamples=200)
    assert result["mean"] == pytest.approx(50.0)
    assert result["ci_low"] < 50.0 < result["ci_high"]
    assert result["t_low"] < 50.0 < result["t_high"]

    one_component = [_item(f"i{n}", "numeric", group="g") for n in range(3)]
    result = difference(one_component, [1.0] * 3, [0.0] * 3, n_resamples=20)
    assert result["t_low"] is None and result["t_high"] is None


def test_cheapest_threshold_keeps_the_loss_against_large_within_the_margin() -> None:
    items = [_item(f"i{n}", "numeric") for n in range(4)]
    win_rates = {"i0": 0.1, "i1": 0.2, "i2": 0.3, "i3": 0.9}
    costs = {(it.item_id, t): c for it in items for t, c in (("small", 1.0), ("large", 10.0))}
    # Small fails on i2 only, so i0 and i1 may stay small.
    scores = {(it.item_id, "large"): 100.0 for it in items}
    scores |= {(it.item_id, "small"): 0.0 if it.item_id == "i2" else 100.0 for it in items}
    assert cheapest_threshold(items, win_rates, scores, costs) == 0.3
    # Without any failure every question may go to small.
    scores["i2", "small"] = 100.0
    assert cheapest_threshold(items, win_rates, scores, costs) == float("inf")
    # When small always fails, everything goes to large.
    scores |= {(it.item_id, "small"): 0.0 for it in items}
    assert cheapest_threshold(items, win_rates, scores, costs) == 0.1


def test_questions_with_equal_win_rates_are_never_split() -> None:
    items = [_item(f"i{n}", "numeric") for n in range(3)]
    win_rates = {"i0": 0.2, "i1": 0.2, "i2": 0.8}
    costs = {(it.item_id, t): c for it in items for t, c in (("small", 1.0), ("large", 10.0))}
    scores = {(it.item_id, "large"): 100.0 for it in items}
    scores |= {("i0", "small"): 100.0, ("i1", "small"): 0.0, ("i2", "small"): 0.0}
    assert cheapest_threshold(items, win_rates, scores, costs) == 0.2


def test_win_rates_must_belong_to_the_same_prompts(tmp_path: Path) -> None:
    items = [_item("a", "numeric")]
    path = tmp_path / "scores.jsonl"
    good = {"item_id": "a", "win_rate": 0.4}
    good["prompt_sha256"] = hashlib.sha256(items[0].prompt.encode()).hexdigest()
    path.write_text(json.dumps(good) + "\n", "utf-8")
    assert load_win_rates(path, items) == {"a": 0.4}

    path.write_text(json.dumps({**good, "prompt_sha256": "0" * 64}) + "\n", "utf-8")
    with pytest.raises(ValueError, match="prompt"):
        load_win_rates(path, items)
    path.write_text("", "utf-8")
    with pytest.raises(ValueError, match="a"):
        load_win_rates(path, items)


def test_predicted_rule_learns_the_tier_of_the_task_type() -> None:
    tiers = {
        t: TierCapabilities(tier=t, name=t, context_window=10_000)
        for t in ("small", "medium", "large")
    }
    train = [_item(f"n{i}", "numeric") for i in range(6)]
    train += [_item(f"a{i}", "agent") for i in range(6)]
    vectors = {it.item_id: [3.0, 0.0] if it.package == "numeric" else [0.0, 3.0] for it in train}
    val = [_item("v1", "agent"), _item("v2", "numeric")]
    vectors |= {"v1": [0.1, 2.9], "v2": [2.8, 0.2]}
    choices, small = predict_rule(
        train, val, vectors, {"numeric": "large", "agent": "small"}, tiers
    )
    assert choices == {"v1": "small", "v2": "large"}
    assert small["v1"] > 0.5 > small["v2"]


def test_search_rows_describe_every_candidate_by_its_settings() -> None:
    results = [
        {"id": n, "auroc": 0.7, "mean": 0.71, "sd": 0.02, "macro": 88.0, "cr": 2.5}
        for n in range(1, 41)
    ]
    rows = search_rows({"results": results})
    assert len(rows) == 40
    assert rows[25][:5] == ["26", "yes", "standard", "0.001", ""]
    with pytest.raises(ValueError, match="40"):
        search_rows({"results": results[:-1]})


def test_csv_has_stable_cells_and_line_ends(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    write_csv(path, ["a", "b", "c"], [["x", -0.0001, None], ["y", 1.005, True]])
    assert path.read_bytes() == b"a,b,c\nx,0.00,\ny,1.00,yes\n"


def _with_repeat_scores(fx: Fixture) -> None:
    """The analysis fixture keeps labels only; the table also needs the repeat scores."""
    rows: list[dict[str, Any]] = []
    for line in fx.labels.read_text("utf-8").splitlines():
        row = json.loads(line)
        if row["status"] == "labeled":
            first = ["small", "medium", "large"].index(row["oracle_label"])
            row["repeat_scores_by_tier"] = {
                tier: [100.0 if rank >= first else 0.0] * 3
                for rank, tier in enumerate(("small", "medium", "large"))
            }
        rows.append(row)
    fx.labels.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")


def _cells(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_table_covers_every_policy_and_matches_the_router_report(tmp_path: Path) -> None:
    from scripts.faz1_val_analysis import main as routing_main
    from scripts.rq1_table import main

    fx = _build(tmp_path)
    _with_repeat_scores(fx)
    routing = tmp_path / "routing"
    assert routing_main(fx.routing_args(routing)) == 0

    out = tmp_path / "table"
    args = [*fx.routing_args(out)[1:], "--routing-dir", str(routing)]
    assert main(args) == 0

    policies = {row["policy"]: row for row in _cells(out / "policies.csv")}
    assert list(policies) == [
        "B0_small",
        "always_medium",
        "B1_large",
        "B3b_knn_embedding",
        "B3c_rule_router",
        "B3c_embedding_lr",
        "B3c_two_stage",
        "task_type_rule",
        "task_type_rule_predicted",
        "B4_cascade",
        "B6_oracle",
    ]
    report = json.loads((routing / "router" / "router_val_metrics.json").read_text("utf-8"))
    for row in report["scenarios"][0]["results"]:
        if row["name"] in policies:
            assert float(policies[row["name"]]["macro"]) == pytest.approx(
                row["macro_mean_score"], abs=0.006
            )

    # The saving counts the embedding call next to the answers.
    exact = json.loads((out / "rq1_table.json").read_text("utf-8"))["policies"]
    b1_cost = exact["B1_large"]["cost_cr"]
    for name, row in exact.items():
        embeds = name in {"B3b_knn_embedding", "B3c_embedding_lr", "B3c_two_stage"} or (
            name == "task_type_rule_predicted"
        )
        assert (row["embedding_cr"] > 0.0) == embeds
        saving = 100.0 * (1.0 - (row["cost_cr"] + row["embedding_cr"]) / b1_cost)
        assert float(policies[name]["saving_vs_b1_pct"]) == pytest.approx(saving, abs=0.006)

    differences = _cells(out / "differences.csv")
    b1 = [row for row in differences if row["comparison"] == "b1_minus_policy"]
    assert "B1_large" not in {row["policy"] for row in b1}
    # A policy with a single tier has no random counterpart.
    random_rows = {
        row["policy"] for row in differences if row["comparison"] == "policy_minus_random"
    }
    assert not random_rows & {"B0_small", "always_medium", "B1_large"}

    table = json.loads((out / "rq1_table.json").read_text("utf-8"))
    assert table["test_split_read"] is False
    assert table["task_type_rule"] == {"agent": "medium", "numeric": "large"}
    assert 0.0 <= table["predicted_rule_agreement_pct"]["val"] <= 100.0


def test_table_refuses_a_router_report_with_other_scores(tmp_path: Path) -> None:
    from scripts.faz1_val_analysis import main as routing_main
    from scripts.rq1_table import main

    fx = _build(tmp_path)
    _with_repeat_scores(fx)
    routing = tmp_path / "routing"
    assert routing_main(fx.routing_args(routing)) == 0
    metrics = routing / "router" / "router_val_metrics.json"
    report = json.loads(metrics.read_text("utf-8"))
    report["scenarios"][0]["results"][0]["macro_mean_score"] += 1.0
    metrics.write_text(json.dumps(report), "utf-8")

    with pytest.raises(ValueError, match="B0_small"):
        main([*fx.routing_args(tmp_path / "table")[1:], "--routing-dir", str(routing)])
