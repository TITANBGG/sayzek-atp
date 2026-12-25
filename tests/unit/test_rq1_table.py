"""Tests for the RQ1 comparison table (`scripts/rq1_table.py`)."""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml
from scripts.rq1_table import (
    cheapest_arms,
    cheapest_threshold,
    compare,
    cost_views,
    difference,
    embedding_cost,
    expected_random,
    fit_rule,
    follow,
    frontier,
    gpu_seconds,
    load_win_rates,
    needed_ratio,
    replica_gpus,
    search_rows,
    summarise,
    thinking_rows,
    write_csv,
)
from tests.unit.test_faz1_val_analysis import (
    _FIRST_STEP_ONLY,
    Fixture,
    _build,
    judge_comparison,
)

from sayzek.router.types import TierCapabilities
from sayzek.sim import RouteItem
from sayzek.sim.b0_b1 import resolve_output_key
from sayzek.store import OutputRecord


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


def test_difference_from_b1_is_repeated_without_cut_off_answers() -> None:
    policies = {
        "B0_small": {it.item_id: ["small"] for it in ITEMS},
        "B1_large": {it.item_id: ["large"] for it in ITEMS},
        "task_type_rule": {"a": ["large"], "b": ["large"], "c": ["small"], "d": ["small"]},
    }
    # The answer of B1 to question c, worth 0 points, stopped at the token limit.
    result = compare(ITEMS, policies, SCORES, {("c", "large"), ("a", "small")})
    small, rule = result["B0_small"], result["task_type_rule"]
    # Numeric weighs 200, agent 100; per package the differences are 50 and -50 points.
    assert small["b1_minus_policy"]["mean"] == pytest.approx(50 / 3)
    # Questions a and c leave, so the packages hold b and d with no difference at all.
    assert small["b1_minus_policy_untruncated"]["mean"] == pytest.approx(0.0)
    # The rule does not use the small answer to question a, so only question c leaves.
    assert rule["b1_minus_policy"]["mean"] == pytest.approx(-50 / 3)
    assert rule["b1_minus_policy_untruncated"]["mean"] == pytest.approx(0.0)
    # The registered margin of 3 points holds for both readings, not a gain above zero.
    assert rule["b1_minus_policy_untruncated"]["holds"] is True
    assert "b1_minus_policy_untruncated" not in result["B1_large"]


def test_every_policy_is_compared_with_the_thinking_small_model() -> None:
    policies = {
        "B1_large": {key: ["large"] for key in "abcd"},
        "always_medium": {key: ["small"] for key in "abcd"},
        "task_type_rule": {key: [tier] for key, tier in CHOICES.items()},
    }
    result = compare(ITEMS, policies, SCORES, set(), small_on="always_medium")
    gains = {name: rows.get("policy_minus_small_on") for name, rows in result.items()}
    assert gains["always_medium"] is None
    # Large is right on question a and wrong on c; numeric weighs 200 and agent 100.
    assert gains["B1_large"]["mean"] == pytest.approx(50.0 * 2 / 3 - 50.0 / 3)
    assert gains["task_type_rule"]["mean"] == pytest.approx(50.0 * 2 / 3)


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
    assert load_win_rates([path], items) == {"a": 0.4}

    path.write_text(json.dumps({**good, "prompt_sha256": "0" * 64}) + "\n", "utf-8")
    with pytest.raises(ValueError, match="prompt"):
        load_win_rates([path], items)
    path.write_text("", "utf-8")
    with pytest.raises(ValueError, match="a"):
        load_win_rates([path], items)


def test_win_rates_of_train_and_test_may_come_in_two_files(tmp_path: Path) -> None:
    items = [_item("a", "numeric"), _item("b", "numeric")]
    paths = []
    for number, it in enumerate(items):
        digest = hashlib.sha256(it.prompt.encode()).hexdigest()
        row = {"item_id": it.item_id, "prompt_sha256": digest, "win_rate": 0.1 * (number + 1)}
        paths.append(tmp_path / f"{it.item_id}.jsonl")
        paths[-1].write_text(json.dumps(row) + "\n", "utf-8")
    assert load_win_rates(paths, items) == {"a": 0.1, "b": 0.2}


def test_frontier_leaves_out_the_oracle_and_dominated_policies() -> None:
    rows = {
        "B0_small": {"macro": 60.0, "cost_cr": 1.0, "embedding_cr": 0.0},
        # As good as the next one but dearer once its embedding calls are paid.
        "B3c_two_stage": {"macro": 80.0, "cost_cr": 2.0, "embedding_cr": 0.5},
        "task_type_rule": {"macro": 80.0, "cost_cr": 2.2, "embedding_cr": 0.0},
        "B1_large": {"macro": 90.0, "cost_cr": 10.0, "embedding_cr": 0.0},
        "B6_oracle": {"macro": 95.0, "cost_cr": 3.0, "embedding_cr": 0.0},
    }
    names, auc = frontier(
        rows, {k: row["cost_cr"] + row["embedding_cr"] for k, row in rows.items()}
    )
    assert names == ["B0_small", "task_type_rule", "B1_large"]
    # Nothing below cost 1, then two trapezoids up to the cost of the large model.
    assert auc == pytest.approx((70.0 * 1.2 + 85.0 * 7.8) / 10.0)


def _answer(
    tokens_in: int, tokens_out: int, seconds: float, signature: str | None, model: str = "small"
) -> OutputRecord:
    return OutputRecord.model_construct(
        model_revision=model,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        latency_ms=1000.0 * seconds,
        upstream_fingerprint=signature,
    )


# The small tier writes 100 tokens in a second on two GPUs, the large one 900 in ten on eight.
ANSWERS = {
    (question, tier): answer
    for question in ("a", "b")
    for tier, answer in {
        "small": _answer(100, 100, 1.0, "vllm-0.28.0-tp2-5ac704fc"),
        "medium": _answer(100, 90, 2.0, "vllm-0.31.0-tp4-ep-2dcbbedd", "medium"),
        "large": _answer(100, 900, 10.0, "vllm-0.28.1rc1.dev580+g385dce36b-tp8-ep-1f", "large"),
    }.items()
}
ONE_EACH = {"a": ["small"], "b": ["large"]}


def test_server_signature_tells_the_gpus_of_a_replica() -> None:
    assert replica_gpus("vllm-0.28.0-tp2-5ac704fc") == 2
    assert replica_gpus("vllm-0.28.0-1bc396dd") == 1
    assert replica_gpus("vllm-0.28.1rc1.dev580+g385dce36b-tp8-ep-1fdba6cd") == 8
    assert replica_gpus("vllm-0.31.0-tp4-pp2-0a1b2c3d") == 8
    assert replica_gpus(None) is None


def test_gpu_seconds_count_every_call() -> None:
    assert gpu_seconds(ONE_EACH, ANSWERS) == pytest.approx(2.0 + 80.0)
    assert gpu_seconds({"a": ["small", "medium"]}, ANSWERS) == pytest.approx(2.0 + 8.0)
    # An unknown replica would make the sum too small.
    unknown = {**ANSWERS, ("a", "small"): _answer(100, 100, 1.0, None)}
    assert gpu_seconds(ONE_EACH, unknown) is None


def test_needed_ratio_says_from_when_a_policy_saves_enough() -> None:
    # Of the 1,800 tokens of B1, 60% may still be paid; 900 of them are spent on question b.
    ratio, most = needed_ratio(ONE_EACH, ANSWERS, input_share=0.0)
    assert ratio == pytest.approx(100 / (0.6 * 1800 - 900))
    assert most == pytest.approx(50.0)
    # Input that costs as much as output, and 100 prompt tokens for the embedding model.
    ratio, most = needed_ratio(ONE_EACH, ANSWERS, input_share=1.0, helper_tokens=100.0)
    assert ratio == pytest.approx((200 + 100) / (0.6 * 2000 - 1000))
    assert most == pytest.approx(50.0)
    # The price of the medium tier is unknown here, so it counts as dear as the large one.
    ratio, most = needed_ratio({"a": ["small", "medium"], "b": ["small"]}, ANSWERS, 0.0)
    assert ratio == pytest.approx(200 / (0.6 * 1800 - 90))
    assert most == pytest.approx(95.0)
    # No ratio is enough for a policy that spends more than 60% on the large tier.
    assert needed_ratio({"a": ["small", "large"], "b": ["large"]}, ANSWERS, 0.0) == (None, 0.0)


def test_needed_ratio_knows_a_middle_tier_that_is_the_small_model() -> None:
    """Owner decision 12, option A: one model answers without and with thinking."""
    thinking = {
        key: answer.model_copy(update={"model_revision": "small"}) if key[1] == "medium" else answer
        for key, answer in ANSWERS.items()
    }
    ratio, most = needed_ratio({"a": ["small", "medium"], "b": ["small"]}, thinking, 0.0)
    assert ratio == pytest.approx((200 + 90) / (0.6 * 1800))
    assert most == pytest.approx(100.0)


def test_cost_views_leave_the_gpu_part_empty_without_signatures() -> None:
    policies = {
        "B0_small": {"a": ["small"], "b": ["small"]},
        "B1_large": dict.fromkeys("ab", ["large"]),
    }
    rows = {"B0_small": {"macro": 60.0}, "B1_large": {"macro": 90.0}}
    views, area = cost_views(rows, policies, ANSWERS, {})
    assert [row["policy"] for row in views] == ["B0_small", "B1_large"]
    assert views[0]["gpu_s_per_question"] == pytest.approx(2.0)
    assert views[0]["gpu_saving_vs_b1_pct"] == pytest.approx(97.5)
    assert views[0]["on_gpu_frontier"] is True
    assert views[0]["needed_ratio_output_only"] == pytest.approx(200 / 1080)
    assert area is not None and 0.0 < area < 100.0

    blind = {
        key: answer.model_copy(update={"upstream_fingerprint": None})
        for key, answer in ANSWERS.items()
    }
    views, area = cost_views(rows, policies, blind, {})
    assert area is None
    assert {views[0][name] for name in views[0] if "gpu" in name} == {None}
    assert views[0]["needed_ratio_output_only"] == pytest.approx(200 / 1080)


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
    router = fit_rule(train, vectors, {"numeric": "large", "agent": "small"}, tiers)
    choices, small = follow(router, val, vectors)
    assert choices == {"v1": "small", "v2": "large"}
    assert small["v1"] > 0.5 > small["v2"]


@pytest.mark.parametrize(
    ("small_on", "numeric_arm"), [(100.0, "small/on"), (97.0, "small/on"), (96.9, "large")]
)
def test_rule_over_all_arms_takes_the_cheapest_one_within_the_margin(
    small_on: float, numeric_arm: str
) -> None:
    """The same rule as over the tiers, but a thinking mode can be chosen as well."""
    arms = {"small": 1.0, "small/on": 2.0, "large": 9.0}
    by_arm = {"small": 50.0, "small/on": small_on, "large": 100.0}
    scores = {
        (it.item_id, arm): by_arm[arm] if it.package == "numeric" else 100.0
        for it in ITEMS
        for arm in arms
    }
    costs = {(it.item_id, arm): cost for it in ITEMS for arm, cost in arms.items()}

    chosen = cheapest_arms(ITEMS, scores, costs, tuple(arms))

    assert chosen == {"agent": "small", "numeric": numeric_arm}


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


def _flipped_run(
    fx: Fixture,
    *,
    judged: bool = False,
    tiers: Sequence[str] = ("large",),
    limit: int | None = None,
    tokens_out: int = 5,
) -> Path:
    """Store one short answer per tier and validation question; every third question is wrong."""
    from scripts.faz1_val_analysis import build_store_context

    config = yaml.safe_load(fx.config.read_text("utf-8"))
    settings = config["tier_sampling_params"]
    for tier in tiers:
        if settings.pop(tier, None) is None:
            settings[tier] = {"max_tokens": 4096}
        if limit is not None:
            settings[tier] = {"max_tokens": limit}
    path = fx.config.with_name(f"flip-{limit}.yaml")
    path.write_text(yaml.safe_dump(config, sort_keys=False), "utf-8")
    current = build_store_context(fx.config, fx.models, fx.store)
    flipped = build_store_context(path, fx.models, fx.store)
    # The rule over all arms is learned on train, so it needs the training answers of every tier.
    questions = [*fx.val, *(fx.train if len(tiers) == 3 else [])]
    for number, item in enumerate(it for it in questions if judged or it.scorer_type != "rubric"):
        right = number % 3 != 0
        changes: dict[str, Any] = {"tokens_out": tokens_out, "tool_calls_json": None}
        if item.scorer_type == "state_match":
            changes |= {"response_text": "", "tool_calls_json": _FIRST_STEP_ONLY if right else None}
        else:
            changes |= {"response_text": item.gold_answer if right else "YANLIŞ"}
        for tier in tiers:
            changes["content_hash"] = resolve_output_key(
                item=item,
                tier=flipped.tiers[tier],
                model_revision=flipped.tiers[tier].revision,
                repeat_idx=0,
                **{
                    **flipped.lookup_kwargs(),
                    "tier_sampling_params": flipped.tier_sampling_params.get(tier),
                },
            )
            flipped.store.put(current.record(item, tier, 0).model_copy(update=changes))
    return path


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

    assert {row["truncated_pct"] for row in policies.values()} == {"0.0"}
    whole = {row["policy"] for row in differences if row["comparison"].endswith("_untruncated")}
    assert whole == set(policies) - {"B1_large"}

    assert policies["B0_small"]["on_frontier"] == "yes"
    assert policies["B6_oracle"]["on_frontier"] == ""
    assert {row["on_frontier"] for row in policies.values()} == {"yes", "no", ""}

    # Every answer took 0.1 s and 60 + 20 tokens; the replicas have 2, 4 and 8 GPUs.
    views = {row["policy"]: row for row in _cells(out / "cost_views.csv")}
    assert list(views) == list(policies)
    small, large = views["B0_small"], views["B1_large"]
    assert (small["gpu_s_per_question"], small["gpu_saving_vs_b1_pct"]) == ("0.20", "75.00")
    assert (large["gpu_s_per_question"], large["gpu_saving_vs_b1_pct"]) == ("0.80", "0.00")
    assert views["always_medium"]["gpu_s_per_question"] == "0.40"
    assert small["on_gpu_frontier"] == "yes"
    assert views["B6_oracle"]["on_gpu_frontier"] == ""
    needed = [small[f"needed_ratio_{share}"] for share in ("output_only", "price_list", "equal")]
    assert needed == ["1.67", "1.67", "1.67"]
    assert (large["needed_ratio_price_list"], large["max_saving_pct"]) == ("", "0.00")

    # Two of the ten questions share a source; no question here is unsolvable.
    packages = _cells(out / "packages.csv")
    assert [row["package"] for row in packages] == ["numeric", "agent", "all"]
    assert packages[0] == {
        "package": "numeric",
        "questions": "9",
        "components": "5",
        "small": "3",
        "medium": "3",
        "large": "3",
        "unsolvable": "0",
    }
    summary = {row["quantity"]: row["value"] for row in _cells(out / "summary.csv")}
    assert (summary["questions"], summary["components"]) == ("10", "6")
    assert 0.0 < float(summary["quality_cost_auc"]) < 100.0
    assert 0.0 < float(summary["quality_gpu_auc"]) < 100.0

    # Without the flipped run there is no second reference.
    assert {row["saving_vs_b1_off_pct"] for row in policies.values()} == {""}
    assert "b1_off_minus_policy" not in {row["comparison"] for row in differences}
    assert not (out / "thinking_arms.csv").exists()

    table = json.loads((out / "rq1_table.json").read_text("utf-8"))
    assert table["test_split_read"] is False
    assert table["task_type_rule"] == {"agent": "medium", "numeric": "large"}
    assert 0.0 <= table["predicted_rule_agreement_pct"]["val"] <= 100.0


def test_three_answer_tables_are_written_only_on_request(tmp_path: Path) -> None:
    from scripts.faz1_val_analysis import main as routing_main
    from scripts.rq1_table import main

    fx = _build(tmp_path)
    _with_repeat_scores(fx)
    routing = tmp_path / "routing"
    assert routing_main(fx.routing_args(routing)) == 0
    # Only the later answers of large on validation get worse, so the first answers do not change.
    val = {it.item_id for it in fx.val}
    rows = [json.loads(line) for line in fx.labels.read_text("utf-8").splitlines()]
    for row in rows:
        if row["item_id"] in val and row["status"] == "labeled":
            row["repeat_scores_by_tier"]["large"] = [100.0, 0.0, 100.0]
    fx.labels.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")

    outs = {name: tmp_path / name for name in ("first", "both")}
    for name, extra in (("first", []), ("both", ["--three-answers"])):
        args = [*fx.routing_args(outs[name])[1:], "--routing-dir", str(routing), *extra]
        assert main(args) == 0

    # The registered tables stay the same to the byte; the new ones come next to them.
    registered = {path.name for path in outs["first"].iterdir()}
    added = {path.name for path in outs["both"].iterdir()} - registered
    assert added == {"policies_three_answers.csv", "differences_three_answers.csv"}
    for name in registered - {"rq1_table.json"}:
        assert (outs["both"] / name).read_bytes() == (outs["first"] / name).read_bytes()

    policies = {row["policy"]: row for row in _cells(outs["both"] / "policies_three_answers.csv")}
    assert policies["B1_large"]["macro"] == "66.67"
    # The path of the cascade depends on the text of the first answer.
    assert "B4_cascade" not in policies
    # The stored answers all have the same tokens, so the mean cost is the first cost.
    first = {row["policy"]: row for row in _cells(outs["both"] / "policies.csv")}
    assert set(policies) == set(first) - {"B4_cascade"}
    for name, row in policies.items():
        assert row["saving_vs_b1_pct"] == first[name]["saving_vs_b1_pct"]
    differences = _cells(outs["both"] / "differences_three_answers.csv")
    small = next(
        row
        for row in differences
        if (row["policy"], row["comparison"]) == ("B0_small", "b1_minus_policy")
    )
    expected = 200.0 / 3.0 - float(policies["B0_small"]["macro"])
    assert float(small["mean"]) == pytest.approx(expected, abs=0.011)


def test_judged_comparison_questions_get_their_own_column(tmp_path: Path) -> None:
    from scripts.faz1_val_analysis import main as routing_main
    from scripts.rq1_table import main

    fx = _build(tmp_path)
    _with_repeat_scores(fx)
    judge_comparison(fx)
    flip = _flipped_run(fx, judged=True)
    routing = tmp_path / "routing"
    assert routing_main(fx.routing_args(routing)) == 0

    args = [*fx.routing_args(tmp_path / "table")[1:], "--routing-dir", str(routing)]
    assert main(args) == 0
    policies = {row["policy"]: row for row in _cells(tmp_path / "table" / "policies.csv")}
    assert policies["B0_small"]["comparison"] == "80.00"
    assert policies["B1_large"]["comparison"] == "90.00"
    assert float(policies["B1_large"]["macro"]) == pytest.approx(96.0)
    table = json.loads((tmp_path / "table" / "rq1_table.json").read_text("utf-8"))
    assert table["n_items"] == len(fx.val)
    assert table["task_type_rule"]["comparison"] == "large"

    # No scorer can grade the second reference on these questions; the judge has to.
    args = [*fx.routing_args(tmp_path / "flip")[1:], "--routing-dir", str(routing)]
    args += ["--flip-config", str(flip)]
    with pytest.raises(ValueError, match="cmp-01.*no judge score"):
        main(args)
    judged = [{"item_id": "cmp-01", "tier": "large", "repeat_idx": 0, "score": 70.0}]
    (tmp_path / "judged.json").write_text(json.dumps(judged), "utf-8")
    assert main([*args, "--flip-scores", str(tmp_path / "judged.json")]) == 0
    policies = {row["policy"]: row for row in _cells(tmp_path / "flip" / "policies.csv")}
    assert policies["B1_large_thinking_off"]["comparison"] == "70.00"

    # A comparison answer needs more room than a number or a label: it may have its own run.
    longer = _flipped_run(fx, judged=True, limit=1024, tokens_out=50)
    args[args.index("--out-dir") + 1] = str(tmp_path / "longer")
    args += ["--flip-comparison-config", str(longer)]
    assert main([*args, "--flip-scores", str(tmp_path / "judged.json")]) == 0
    short, long = (
        json.loads((tmp_path / name / "rq1_table.json").read_text("utf-8"))["policies"]
        for name in ("flip", "longer")
    )
    added = long["B1_large_thinking_off"]["cost_cr"] - short["B1_large_thinking_off"]["cost_cr"]
    n_comparison = sum(it.scorer_type == "rubric" for it in fx.val)
    assert added == pytest.approx(n_comparison * (50 - 5) * 16.635 / 1_000_000)


THINKING_REPORT: dict[str, Any] = {
    "n_questions": {"pooled": 3, "val": 1, "train": 2},
    "arms": {
        "small/on": {
            "val": {
                "score": 80.0,
                "packages": {"agent": 70.0, "numeric": 90.0},
                "format_upper_bound": {"numeric": 95.0},
                "cost_cr": 0.0012345,
                "tokens_out_mean": 812.5,
                "latency_ms": {"p50": 7000.0, "p95": 21000.0},
                "n_answers": 1,
                "empty": 0,
                "truncated": 1,
            }
        }
    },
    "contrasts": {
        "small/on - large/on": {
            "val": {
                "diff": -1.5,
                "ci_low": -4.0,
                "ci_high": 1.0,
                "n_clusters": 52,
                "n_questions": 60,
                "packages": {"agent": 2.0, "numeric": -3.0},
            }
        }
    },
}
THINKING_REPORT["untruncated_contrasts"] = {
    "small/on - large/on": {
        "val": {
            **THINKING_REPORT["contrasts"]["small/on - large/on"]["val"],
            "diff": -2.5,
            "n_questions": 58,
        }
    }
}


def test_thinking_rows_keep_the_arms_and_contrasts_of_every_group() -> None:
    arms, contrasts = thinking_rows(THINKING_REPORT)
    assert arms == [
        {
            "arm": "small/on",
            "group": "val",
            "questions": 1,
            "score": 80.0,
            "extraction": None,
            "numeric": 90.0,
            "classification": None,
            "agent": 70.0,
            "numeric_upper_bound": 95.0,
            "classification_upper_bound": None,
            "cr_per_1000_requests": pytest.approx(1.2345),
            "tokens_out": 812.5,
            "latency_p50_s": 7.0,
            "latency_p95_s": 21.0,
            "answers": 1,
            "empty": 0,
            "truncated": 1,
        }
    ]
    every = {
        "contrast": "small/on - large/on",
        "answers": "all",
        "group": "val",
        "questions": 60,
        "difference": -1.5,
        "ci_low": -4.0,
        "ci_high": 1.0,
        "components": 52,
        "extraction": None,
        "numeric": -3.0,
        "classification": None,
        "agent": 2.0,
    }
    whole = every | {"answers": "untruncated", "questions": 58, "difference": -2.5}
    assert contrasts == [every, whole]


def test_large_without_thinking_is_a_second_reference(tmp_path: Path) -> None:
    from scripts.faz1_val_analysis import main as routing_main
    from scripts.rq1_table import main

    fx = _build(tmp_path)
    _with_repeat_scores(fx)
    routing = tmp_path / "routing"
    assert routing_main(fx.routing_args(routing)) == 0
    flip = _flipped_run(fx)
    report = tmp_path / "thinking.json"
    report.write_text(json.dumps(THINKING_REPORT), "utf-8")

    out = tmp_path / "table"
    args = [*fx.routing_args(out)[1:], "--routing-dir", str(routing)]
    assert main([*args, "--flip-config", str(flip), "--thinking-report", str(report)]) == 0

    policies = {row["policy"]: row for row in _cells(out / "policies.csv")}
    assert list(policies)[2:4] == ["B1_large", "B1_large_thinking_off"]
    off = policies["B1_large_thinking_off"]
    # Nine numeric questions with three wrong answers; the agent question is number nine: wrong.
    assert (off["numeric"], off["agent"]) == ("66.67", "0.00")
    assert (off["small_pct"], off["medium_pct"], off["large_pct"]) == ("0.0", "0.0", "100.0")
    assert off["auroc"] == ""

    exact = json.loads((out / "rq1_table.json").read_text("utf-8"))["policies"]
    off_cost = exact["B1_large_thinking_off"]["cost_cr"]
    assert 0.0 < off_cost < exact["B1_large"]["cost_cr"]
    assert off["saving_vs_b1_off_pct"] == "0.00"
    views = {row["policy"]: row for row in _cells(out / "cost_views.csv")}
    # Five tokens instead of twenty, but the stored answers took as long.
    assert views["B1_large_thinking_off"]["max_saving_pct"] == "39.47"
    assert views["B1_large_thinking_off"]["gpu_s_per_question"] == "0.80"
    for name, row in exact.items():
        saving = 100.0 * (1.0 - (row["cost_cr"] + row["embedding_cr"]) / off_cost)
        assert float(policies[name]["saving_vs_b1_off_pct"]) == pytest.approx(saving, abs=0.006)

    means = {
        (row["policy"], row["comparison"]): float(row["mean"])
        for row in _cells(out / "differences.csv")
    }
    lost = exact["B1_large"]["macro"] - exact["B1_large_thinking_off"]["macro"]
    assert means["B1_large_thinking_off", "b1_minus_policy"] == pytest.approx(lost, abs=0.006)
    second = {policy for policy, comparison in means if comparison == "b1_off_minus_policy"}
    assert second == set(policies) - {"B1_large", "B1_large_thinking_off"}
    small = exact["B1_large_thinking_off"]["macro"] - exact["B0_small"]["macro"]
    assert means["B0_small", "b1_off_minus_policy"] == pytest.approx(small, abs=0.006)

    assert [row["arm"] for row in _cells(out / "thinking_arms.csv")] == ["small/on"]
    assert _cells(out / "thinking_contrasts.csv")[0]["difference"] == "-1.50"


def test_every_tier_can_get_a_row_in_its_other_thinking_mode(tmp_path: Path) -> None:
    """If the small model is good enough with thinking on, no router is needed."""
    from scripts.faz1_val_analysis import main as routing_main
    from scripts.rq1_table import main

    fx = _build(tmp_path)
    _with_repeat_scores(fx)
    routing = tmp_path / "routing"
    assert routing_main(fx.routing_args(routing)) == 0
    flip = _flipped_run(fx, tiers=("small", "medium", "large"))

    out = tmp_path / "table"
    args = [*fx.routing_args(out)[1:], "--routing-dir", str(routing)]
    args += ["--flip-config", str(flip), "--flip-tiers", "small,medium,large"]
    assert main(args) == 0

    policies = {row["policy"]: row for row in _cells(out / "policies.csv")}
    assert list(policies)[:6] == [
        "B0_small",
        "B0_small_thinking_on",
        "always_medium",
        "always_medium_thinking_on",
        "B1_large",
        "B1_large_thinking_off",
    ]
    small_on = policies["B0_small_thinking_on"]
    assert (small_on["numeric"], small_on["agent"]) == ("66.67", "0.00")
    assert (small_on["small_pct"], small_on["large_pct"]) == ("100.0", "0.0")

    # On train the flipped arms miss a third of the numeric questions but no agent question.
    table = json.loads((out / "rq1_table.json").read_text("utf-8"))
    assert table["task_type_rule_with_modes"] == {"agent": "small/on", "numeric": "large"}
    with_modes, rule = policies["task_type_rule_with_modes"], policies["task_type_rule"]
    assert (with_modes["numeric"], with_modes["agent"]) == (rule["numeric"], small_on["agent"])
    assert with_modes["auroc"] == ""

    # Every other policy is compared with it on the same questions.
    exact = json.loads((out / "rq1_table.json").read_text("utf-8"))["policies"]
    gains = {
        row["policy"]: float(row["mean"])
        for row in _cells(out / "differences.csv")
        if row["comparison"] == "policy_minus_small_on"
    }
    assert set(gains) == set(policies) - {"B0_small_thinking_on"}
    for name, gain in gains.items():
        expected = exact[name]["macro"] - exact["B0_small_thinking_on"]["macro"]
        assert gain == pytest.approx(expected, abs=0.006)

    # It runs on the two GPUs of the small tier, and its tokens cost what small tokens cost:
    # 5 of them against 60% of the 20 tokens of the large tier.
    views = {row["policy"]: row for row in _cells(out / "cost_views.csv")}
    assert views["B0_small_thinking_on"]["gpu_s_per_question"] == "0.20"
    assert views["B0_small_thinking_on"]["needed_ratio_output_only"] == "0.42"
    assert views["always_medium_thinking_on"]["needed_ratio_output_only"] == "0.00"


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
