"""Faz 1.1/1.4/1.5/1.6 offline analysis on TR-RouteBench train/val oracle outputs.

Two subcommands, both reading only the given data file and the immutable output store (no model
calls). The test split comes in only through `scripts/frozen_test.py`, in the place of `val`:

- `routing`: RuleRouter thresholds fitted on `train`; embedding LR/kNN routers fitted on
  cached `train` embeddings; B0-B4/B6 evaluated on `val` (Faz 1.4). Non-large temperatures
  and the cascade threshold calibrated on `train`, checked on `val` (Faz 1.5). Mix cost
  tables and price-ratio curves from that calibration (Faz 1.6).
- `test-size`: the PREREG section 4c `ICC_val` rule on first-repeat small/large `val`
  scores, reported as a recommended test size only (Faz 1.1).

Agent (`state_match`) items are scored with `first_step`, matching the official scorer v1.4
oracle labels; `routing` fails the alignment check loudly in its report if they disagree.
`comparison` (`rubric`) items count as soon as the label file holds their judge scores and
stay deferred until then (ADR-010). Train/val membership is checked
against the pinned split manifest hashes. Output directories are created exclusively.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from sayzek.config import load_yaml_config
from sayzek.gateway.app import load_runtime_config
from sayzek.router import (
    EmbeddingLogisticRouter,
    KnnEmbeddingRouter,
    RuleRouter,
    TwoStageEmbeddingRouter,
)
from sayzek.router.types import DEFAULT_TIER_ORDER, RoutingContext, load_tier_capabilities
from sayzek.scoring.oracle import OracleLabel, threshold_for_scorer
from sayzek.scoring.state_match import AgentScoringMode
from sayzek.sim.b0_b1 import (
    RouteItem,
    TierPricing,
    load_sampling_config,
    load_tier_pricing,
    parse_key_version,
    score_item,
)
from sayzek.sim.baselines import (
    BaselineComparisonReport,
    OfflineEvalResult,
    ScoreOverrides,
    _lookup_record,
    _score_for_item,
    compute_oracle_table,
    evaluate_routed_policy,
    logprob_confidence_from_record,
    run_offline_baselines,
)
from sayzek.sim.calibration import (
    _routing_context_for_item,
    calibrate_non_large_temperatures,
    evaluate_val_with_cost_model,
    policy_cost_tables,
    select_cascade_threshold_on_dev,
    select_rule_router_thresholds_on_dev,
)
from sayzek.sim.sizing import final_test_size_from_val
from sayzek.store import ImmutableParquetStore, KeyVersion, OutputRecord

logger = logging.getLogger(__name__)

ORACLE_SCORER_VERSION = "v1.4"
AGENT_SCORING: AgentScoringMode = "first_step"
REPEATS = (0, 1, 2)
TODO = "TODO(ölçülecek)"
# The router report's B4 row uses a fixed, uncalibrated cascade; the calibrated one is in 1.5.
ROUTER_REPORT_CASCADE_THRESHOLD = 0.70
MARGIN_POINTS = 3.0
TEST_SPLIT = "test"  # `evaluated_split` of the manifest that `frozen_test.py inputs` writes


class CachedParquetStore(ImmutableParquetStore):
    """Read-only store view that memoizes `get`; the same records are read many times."""

    def __init__(self, root_dir: Path) -> None:
        super().__init__(root_dir)
        self._cache: dict[str, OutputRecord | None] = {}

    def get(self, content_hash: str) -> OutputRecord | None:
        if content_hash not in self._cache:
            self._cache[content_hash] = super().get(content_hash)
        return self._cache[content_hash]


@dataclass(frozen=True)
class StoreContext:
    """Everything needed to look up an item's stored output for a tier and repeat."""

    store: ImmutableParquetStore
    tiers: Mapping[str, TierPricing]
    sampling_params: dict[str, Any]
    tier_sampling_params: dict[str, dict[str, Any]]
    key_version: KeyVersion
    default_body: Mapping[str, Any]
    base_seed: int
    request_logprobs: bool
    top_logprobs: int

    def lookup_kwargs(self) -> dict[str, Any]:
        return {
            "sampling_params": self.sampling_params,
            "tier_sampling_params": self.tier_sampling_params,
            "key_version": self.key_version,
            "default_body": self.default_body,
            "base_seed": self.base_seed,
            "request_logprobs": self.request_logprobs,
            "top_logprobs": self.top_logprobs,
        }

    def record(self, item: RouteItem, tier_name: str, repeat_idx: int) -> OutputRecord:
        return _lookup_record(
            item, tier_name, repeat_idx, store=self.store, tiers=self.tiers, **self.lookup_kwargs()
        )


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL file (BOM tolerated), skipping blank lines.

    Not `splitlines`: it also breaks at U+2028 and U+0085, which model texts may hold.
    """
    text = path.read_text(encoding="utf-8-sig")
    return [json.loads(line) for line in text.split("\n") if line.strip()]


def _membership_sha256(ids: set[str]) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode("utf-8")).hexdigest()


def evaluates_test(split_manifest_path: Path) -> bool:
    """Whether the evaluated questions are the opened test split instead of validation."""
    manifest = json.loads(split_manifest_path.read_text(encoding="utf-8"))
    return bool(manifest.get("evaluated_split") == TEST_SPLIT)


def _evaluated_split_line(test_split_read: bool) -> str:
    if test_split_read:
        return '- Değerlendirilen sorular test bölümüdür; "val" adları burada onları gösterir.'
    return "- Test bölümü okunmadı."


def load_trainval_items(
    data_path: Path, release_items_dir: Path, split_manifest_path: Path
) -> tuple[list[RouteItem], list[RouteItem]]:
    """Split the train/val-only data file by the release package's split membership.

    Membership must match the pinned split manifest hashes, and the data file must hold
    exactly the train and val items, so no test item can enter the analysis.
    """
    manifest = json.loads(split_manifest_path.read_text(encoding="utf-8"))
    train_ids = {str(row["item_id"]) for row in read_jsonl(release_items_dir / "train.jsonl")}
    val_ids = {str(row["item_id"]) for row in read_jsonl(release_items_dir / "validation.jsonl")}
    for split_name, ids in (("train", train_ids), ("val", val_ids)):
        if _membership_sha256(ids) != manifest["membership_sha256"][split_name]:
            msg = f"{split_name} membership does not match the pinned split manifest"
            raise ValueError(msg)
    rows = read_jsonl(data_path)
    row_ids = [str(row["item_id"]) for row in rows]
    if len(row_ids) != len(set(row_ids)) or set(row_ids) != train_ids | val_ids:
        msg = "Data file must contain exactly the train/val items, each once"
        raise ValueError(msg)
    train: list[RouteItem] = []
    val: list[RouteItem] = []
    for row in rows:
        item = RouteItem.model_validate(row)
        (train if item.item_id in train_ids else val).append(item)
    return train, val


def load_oracle_labels(path: Path) -> dict[str, OracleLabel]:
    """Load `labeled` rows of an `oracle_labels.jsonl` file keyed by item id."""
    labels: dict[str, OracleLabel] = {}
    for row in read_jsonl(path):
        if row.get("status") == "labeled" and row.get("oracle_label"):
            labels[str(row["item_id"])] = OracleLabel(
                label=str(row["oracle_label"]),
                non_monotonic=bool(row.get("non_monotonic", False)),
            )
    return labels


def load_embedding_cache(
    embeddings_path: Path, manifest_path: Path, items: Sequence[RouteItem]
) -> tuple[dict[str, list[float]], dict[str, Any]]:
    """Load cached prompt embeddings, checking completeness and per-item prompt hashes."""
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not manifest.get("complete") or manifest.get("items_embedded") != len(items):
        msg = "Embedding cache is incomplete"
        raise ValueError(msg)
    expected = {it.item_id: hashlib.sha256(it.prompt.encode("utf-8")).hexdigest() for it in items}
    embeddings: dict[str, list[float]] = {}
    for row in read_jsonl(embeddings_path):
        item_id = str(row["item_id"])
        if expected.get(item_id) != row.get("prompt_sha256"):
            msg = f"Embedding cache prompt hash mismatch for {item_id}"
            raise ValueError(msg)
        embeddings[item_id] = [float(value) for value in row["embedding"]]
    if set(embeddings) != set(expected):
        msg = "Embedding cache item ids do not match the train/val items"
        raise ValueError(msg)
    return embeddings, manifest


def mean_prompt_tokens(manifest: Mapping[str, Any]) -> float:
    """Tokens per embedded prompt; a cache cut down to fewer questions states its old mean."""
    stated = manifest.get("mean_tokens")
    return float(stated or manifest["total_tokens"] / manifest["items_embedded"])


def build_store_context(config_path: Path, models_path: Path, store_path: Path) -> StoreContext:
    """Build the output-key context from the experiment config and model registry."""
    config = load_yaml_config(config_path)
    sampling_params, tier_sampling_params = load_sampling_config(config, config_path)
    collect = config.get("collect", {})
    runtime = load_runtime_config(gateway_yaml=Path("no-gateway.yaml"), models_yaml=models_path)
    return StoreContext(
        store=CachedParquetStore(store_path),
        tiers=load_tier_pricing(models_path),
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        key_version=parse_key_version(config.get("key_version", "v1")),
        default_body=runtime.default_body,
        base_seed=int(config.get("seed", 42)),
        request_logprobs=bool(collect.get("request_logprobs", True)),
        top_logprobs=int(collect.get("top_logprobs", 5)),
    )


def first_step_overrides(items: Sequence[RouteItem], ctx: StoreContext) -> ScoreOverrides:
    """Rescore every `state_match` item/tier/repeat with the official `first_step` rule."""
    overrides: dict[tuple[str, str, int], float] = {}
    for item in items:
        if item.scorer_type != "state_match":
            continue
        for tier_name in DEFAULT_TIER_ORDER:
            for repeat_idx in REPEATS:
                record = ctx.record(item, tier_name, repeat_idx)
                overrides[(item.item_id, tier_name, repeat_idx)] = score_item(
                    item,
                    record.response_text,
                    tool_calls_json=record.tool_calls_json,
                    agent_scoring=AGENT_SCORING,
                )
    return overrides


def judged_scores(labels_path: Path) -> dict[tuple[str, str, int], float]:
    """Judge scores of the comparison questions; empty until the label file holds them."""
    return {
        (str(row["item_id"]), tier_name, repeat_idx): float(score)
        for row in read_jsonl(labels_path)
        if row.get("scorer_type") == "rubric" and row["status"] == "labeled"
        for tier_name, scores in row["repeat_scores_by_tier"].items()
        for repeat_idx, score in enumerate(scores)
    }


def is_scored(item: RouteItem, outside_scores: ScoreOverrides) -> bool:
    """Every question but a comparison question that no judge has scored yet."""
    return (
        item.scorer_type != "rubric"
        or (item.item_id, DEFAULT_TIER_ORDER[0], REPEATS[0]) in outside_scores
    )


def has_judged_comparison(items: Sequence[RouteItem], outside_scores: ScoreOverrides) -> bool:
    """Whether the comparison package counts: a judge has scored at least one of its questions."""
    return any(it.scorer_type == "rubric" and is_scored(it, outside_scores) for it in items)


def _create_out_dirs(out_dir: Path, subdirs: Sequence[str]) -> None:
    if out_dir.exists():
        msg = f"Refusing to reuse existing output directory: {out_dir}"
        raise SystemExit(msg)
    for sub in subdirs:
        (out_dir / sub).mkdir(parents=True)


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _write_text(path: Path, lines: Sequence[str]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def answer_paths(result: OfflineEvalResult) -> dict[str, list[str]]:
    """Tiers that every question was sent to, in order; the last one gave the answer."""
    return {row.item_id: [call.component for call in row.calls] for row in result.item_costs}


def _scenario(
    name: str, n_items: int, n_evaluated: int, result: BaselineComparisonReport
) -> dict[str, Any]:
    return {
        "scenario": name,
        "n_val_items": n_items,
        "n_evaluated": n_evaluated,
        "comparison_deferred": n_items - n_evaluated,
        "quality_cost_auc_0_to_b1_model_cost_only": result.pareto_auc,
        "pareto_frontier": [row.name for row in result.pareto_frontier],
        "oracle_counts": result.oracle_counts,
        "unsolvable_count": result.unsolvable_count,
        "results": [row.model_dump(mode="json") for row in result.results],
    }


def _two_stage_decisions(
    args: argparse.Namespace,
    ctx: StoreContext,
    fit_items: list[RouteItem],
    fit_labels: list[str],
    val: list[RouteItem],
    embeddings: Mapping[str, list[float]],
    overrides: ScoreOverrides,
) -> tuple[dict[str, str], dict[str, float]]:
    """Use the sole frozen finalist (26) or replay its saved, single-look decisions."""
    scored = [it for it in val if is_scored(it, overrides)]
    if args.two_stage_replay is not None:
        replay = json.loads(args.two_stage_replay.read_text(encoding="utf-8"))
        rows = replay["decisions"]
        if replay["id"] != 26 or set(rows) != {it.item_id for it in scored}:
            raise ValueError("Expected candidate 26 decisions on the exact validation membership")
        if any(tier not in DEFAULT_TIER_ORDER or not 0 <= p <= 1 for tier, p in rows.values()):
            raise ValueError("Invalid saved two-stage decision")
        return {k: v[0] for k, v in rows.items()}, {k: v[1] for k, v in rows.items()}

    def context(item: RouteItem) -> RoutingContext:
        return _routing_context_for_item(item).model_copy(
            update={"embedding": embeddings[item.item_id]}
        )

    rates = []
    for it in fit_items:
        threshold = threshold_for_scorer(it.scorer_type)
        hits = 0
        for rep in REPEATS:
            record = ctx.record(it, "small", rep)
            hits += _score_for_item(it, "small", rep, record, overrides) >= threshold
        rates.append(hits / len(REPEATS))
    router = TwoStageEmbeddingRouter(
        load_tier_capabilities(args.models),
        feature_mode="embedding",
        preprocessing="standard",
        small_l2=0.001,
        epochs=600,
        learning_rate=1.0,
    ).fit(
        [it.prompt for it in fit_items],
        fit_labels,
        contexts=[context(it) for it in fit_items],
        small_rates=rates,
    )
    decisions = {it.item_id: router.score(it.prompt, context(it)) for it in scored}
    return (
        {k: d.selected_tier for k, d in decisions.items()},
        {k: d.small_sufficiency_score for k, d in decisions.items()},
    )


def run_routing(args: argparse.Namespace) -> int:
    """Faz 1.4 router evaluation, 1.5 cascade calibration and 1.6 cost tables."""
    _create_out_dirs(args.out_dir, ("router", "calibration", "cost"))
    test_split_read = evaluates_test(args.split_manifest)
    train, val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    all_items = [*train, *val]
    ctx = build_store_context(args.config, args.models, args.store)
    labels = load_oracle_labels(args.labels)
    embeddings, embedding_manifest = load_embedding_cache(
        args.embeddings, args.embedding_manifest, all_items
    )
    lookup = ctx.lookup_kwargs()
    agent_scores = first_step_overrides(all_items, ctx)
    overrides = {**agent_scores, **judged_scores(args.labels)}

    scorable = [it for it in all_items if is_scored(it, overrides)]
    computed = compute_oracle_table(
        scorable, ctx.store, ctx.tiers, score_overrides=overrides, **lookup
    )
    comparable = [it.item_id for it in scorable if it.item_id in labels]
    mismatches = [i for i in comparable if computed[i].label != labels[i].label]
    alignment = {
        "oracle_scorer_version": ORACLE_SCORER_VERSION,
        "agent_scoring": AGENT_SCORING,
        "state_match_override_count": len(agent_scores),
        "oracle_label_comparison_count": len(comparable),
        "oracle_label_mismatch_count": len(mismatches),
        "oracle_label_mismatch_ids": mismatches,
    }

    # Faz 1.4: thresholds on train; val is passed only as the disjointness guard.
    selection = select_rule_router_thresholds_on_dev(
        train,
        ctx.store,
        ctx.tiers,
        oracle_labels=labels,
        models_yaml=args.models,
        margin_points=MARGIN_POINTS,
        score_overrides=overrides,
        test_items=val,
        **lookup,
    )
    _write_json(
        args.out_dir / "router" / "rule_threshold_selection.json",
        selection.model_dump(mode="json"),
    )
    capabilities = load_tier_capabilities(args.models)
    rule_router = RuleRouter(
        capabilities,
        small_threshold=selection.selected_small_threshold,
        medium_threshold=selection.selected_medium_threshold,
        name="rule_router",
    )
    fit_items = [
        it
        for it in train
        if it.item_id in labels and labels[it.item_id].label in DEFAULT_TIER_ORDER
    ]
    fit_labels = [labels[it.item_id].label for it in fit_items]
    fit_vectors = [embeddings[it.item_id] for it in fit_items]
    choices, scores = _two_stage_decisions(
        args, ctx, fit_items, fit_labels, val, embeddings, overrides
    )
    lr_router = EmbeddingLogisticRouter(capabilities, name="embedding_lr").fit(
        fit_vectors, fit_labels
    )
    knn_router = KnnEmbeddingRouter(capabilities, name="knn_embedding").fit(fit_vectors, fit_labels)

    def context_for(item: RouteItem) -> RoutingContext:
        return _routing_context_for_item(item).model_copy(
            update={"embedding": embeddings[item.item_id]}
        )

    def confidence(item: RouteItem, tier: str, record: OutputRecord) -> float:
        return logprob_confidence_from_record(item, tier, record, temperature=1.0)

    def val_scenario(
        name: str, items: list[RouteItem]
    ) -> tuple[dict[str, Any], list[OfflineEvalResult]]:
        eval_items = [it for it in items if is_scored(it, overrides)]
        result = run_offline_baselines(
            items=eval_items,
            store=ctx.store,
            tiers=ctx.tiers,
            routers=[rule_router, lr_router, knn_router],
            context_fn=context_for,
            cascade_confidence_fn=confidence,
            cascade_thresholds=(ROUTER_REPORT_CASCADE_THRESHOLD,),
            score_overrides=overrides,
            tier_order=DEFAULT_TIER_ORDER,
            seed=42,
            **lookup,
        )
        # Keep the published B0–B6 frontier and its AUC on their original policy set.
        extra = evaluate_routed_policy(
            name="B3c_two_stage",
            items=eval_items,
            store=ctx.store,
            tiers=ctx.tiers,
            tier_selector=lambda it: choices[it.item_id],
            small_sufficiency_scores=[scores[it.item_id] for it in eval_items],
            oracle_table=labels,
            score_overrides=overrides,
            **lookup,
        )
        b1 = next(r for r in result.results if r.name == "B1_large")
        extra.quality_delta_vs_b1 = extra.mean_score - b1.mean_score
        if b1.total_cost_usd > 0:
            extra.cost_reduction_pct_vs_b1 = (
                (b1.total_cost_usd - extra.total_cost_usd) / b1.total_cost_usd * 100
            )
        result.results.append(extra)
        return _scenario(name, len(items), len(eval_items), result), result.results

    judged = has_judged_comparison(val, overrides)
    main_scenario, main_results = val_scenario(
        f"comparison_{'included' if judged else 'excluded'}_unsolvable_included", val
    )
    extra_policy = main_results[-1]
    solvable_val = [
        it for it in val if it.item_id in labels and labels[it.item_id].label != "unsolvable"
    ]
    sensitivity, _ = val_scenario(
        "comparison_included_unsolvable_excluded_sensitivity"
        if judged
        else "comparison_and_unsolvable_excluded_sensitivity",
        solvable_val,
    )
    scenarios = [main_scenario, sensitivity]
    router_payload = {
        "scorer_alignment": alignment,
        "source": {
            "train_items": len(train),
            "val_items": len(val),
            "train_router_selection_n": selection.n_evaluated,
            "train_unsolvable_excluded": selection.n_excluded_unsolvable,
            "train_comparison_deferred": selection.n_deferred,
            "embedding_tokens": embedding_manifest.get("total_tokens"),
            "embedding_credits_cr_reported": embedding_manifest.get("credits_cr"),
            "test_split_read": test_split_read,
        },
        "rule_router_selection_on_train": selection.model_dump(mode="json"),
        "embedding_router_training_items": len(fit_items),
        "embedding_tier_counts": dict(sorted(Counter(fit_labels).items())),
        "scenarios": scenarios,
        "comparison_owner_options": []
        if judged
        else [
            "Exclude deferred comparison items and renormalize the remaining package weights "
            "(provisional scenario).",
            "Withhold the global macro score and quality-cost AUC until owner-approved "
            "human/judge labels exist.",
        ],
        "cost_limitations": [
            "Embedding API and router runtime costs are not included in the model-only AUC."
        ],
    }
    _write_json(args.out_dir / "router" / "router_val_metrics.json", router_payload)
    _write_text(
        args.out_dir / "router" / "README.md",
        _router_markdown(
            selection.model_dump(mode="json"), alignment, scenarios, len(val), test_split_read
        ),
    )

    # Faz 1.5: temperatures and B4 threshold on train; val is the held-out check.
    temperatures = calibrate_non_large_temperatures(
        train, ctx.store, ctx.tiers, score_overrides=overrides, test_items=val, **lookup
    )
    temps_by_tier = {tier: rep.selected_temperature for tier, rep in temperatures.items()}
    threshold = select_cascade_threshold_on_dev(
        train,
        ctx.store,
        ctx.tiers,
        temperatures_by_tier=temps_by_tier,
        score_overrides=overrides,
        margin_points=MARGIN_POINTS,
        test_items=val,
        **lookup,
    )
    val_cal = evaluate_val_with_cost_model(
        val,
        ctx.store,
        ctx.tiers,
        models_yaml=args.models,
        temperatures_by_tier=temps_by_tier,
        selected_threshold=threshold.selected_threshold,
        score_overrides=overrides,
        test_items=train,
        **lookup,
    )
    cal_payload = {
        "scorer_alignment": alignment,
        "source": {
            "train_items": len(train),
            "val_items": len(val),
            "val_scored": val_cal.n_evaluated,
            "val_deferred_comparison": val_cal.n_deferred,
            "test_split_read": test_split_read,
        },
        "temperature_calibrations": {
            tier: rep.model_dump(mode="json") for tier, rep in temperatures.items()
        },
        "cascade_threshold_selection": threshold.model_dump(mode="json"),
        "val_evaluation": val_cal.model_dump(mode="json"),
    }
    # The fixed-threshold cascade of the router report gives way to the calibrated one.
    paths = {r.name: answer_paths(r) for r in main_results if not r.name.startswith("B4_")}
    cascade = next(r for r in val_cal.comparison.results if r.name.startswith("B4_"))
    paths["B4_cascade"] = answer_paths(cascade)
    _write_json(args.out_dir / "router" / "val_decisions.json", paths)
    _write_json(args.out_dir / "calibration" / "calibration_report.json", cal_payload)
    _write_text(
        args.out_dir / "calibration" / "README.md", _calibration_markdown(cal_payload, alignment)
    )

    # Faz 1.6: mix cost tables from the calibrated val evaluation.
    val_dump = val_cal.model_dump(mode="json")
    b1 = next(r for r in val_cal.comparison.results if r.name == "B1_large")
    summaries, curves = policy_cost_tables([extra_policy], b1, ctx.tiers)
    val_dump["mix_summaries"][extra_policy.name] = asdict(summaries[extra_policy.name])
    val_dump["price_ratio_curves"][extra_policy.name] = [
        asdict(point) for point in curves[extra_policy.name]
    ]
    embedding_rows = [
        row
        for row in main_scenario["results"]
        if row["name"] in ("B3c_embedding_lr", "B3b_knn_embedding")
    ]
    cost_payload = {
        "scorer_alignment": alignment,
        "val_scored": val_cal.n_evaluated,
        "val_deferred_comparison": val_cal.n_deferred,
        "currency_note": (
            "Values are EVREN CR per 1M token from the model registry; legacy *_usd field "
            "names do not mean a USD conversion was applied."
        ),
        "gpu_seconds_isolated": TODO,
        "gpu_seconds_amortized": TODO,
        "embedding_api_tokens": embedding_manifest.get("total_tokens"),
        "embedding_api_price": TODO,
        "mix_summaries": val_dump["mix_summaries"],
        "price_ratio_curves": val_dump["price_ratio_curves"],
        "embedding_router_model_only_rows": embedding_rows,
        "limitations": [
            "Comparison labels pending; remaining package weights renormalized.",
            "Embedding API and router runtime costs excluded.",
            "No GPU-second estimates.",
        ],
    }
    _write_json(args.out_dir / "cost" / "cost_report.json", cost_payload)
    _write_text(args.out_dir / "cost" / "README.md", _cost_markdown(cost_payload))

    logger.info(
        "routing done: label mismatches=%d/%d rule=(%.2f, %.2f) cascade=%.2f val_auc=%.4f",
        len(mismatches),
        len(comparable),
        selection.selected_small_threshold,
        selection.selected_medium_threshold,
        threshold.selected_threshold,
        val_cal.comparison.pareto_auc,
    )
    return 0


def _router_markdown(
    selection: Mapping[str, Any],
    alignment: Mapping[str, Any],
    scenarios: Sequence[Mapping[str, Any]],
    n_val: int,
    test_split_read: bool,
) -> list[str]:
    main = scenarios[0]
    lines = [
        f"# Faz 1.4 - Offline yönlendirici doğrulama (scorer {ORACLE_SCORER_VERSION} / "
        f"{AGENT_SCORING})",
        "",
        f"- RuleRouter train eşikleri: small `{selection['selected_small_threshold']:.2f}`, "
        f"medium `{selection['selected_medium_threshold']:.2f}`; "
        f"`n={selection['n_evaluated']}`.",
        f"- Resmi oracle etiketiyle uyum: {alignment['oracle_label_comparison_count']} "
        f"karşılaştırmada {alignment['oracle_label_mismatch_count']} uyuşmazlık.",
        f"- Val: {n_val} öğe, {main['comparison_deferred']} comparison ertelendi; "
        f"puanlanabilir öğe {main['n_evaluated']}.",
        f"- B4 bu raporda sabit `{ROUTER_REPORT_CASCADE_THRESHOLD:.2f}` / `T=1.0`; train "
        "kalibrasyonu 1.5 raporundadır.",
        "- AUC ve model maliyeti embedding API ücretini içermez.",
        _evaluated_split_line(test_split_read),
        "",
        "`B3c_two_stage` ek satırdır. Pareto ve AUC önceki politika kümesiyle hesaplanır.",
        "`B2_random` tek bir rastgele çekiliştir ve yalnızca ilk yönlendiricinin katman "
        "paylarını kopyalar; öteki satırların taban çizgisi değildir.",
        "",
        "| Senaryo | Politika | Makro skor | Model maliyeti (CR) | AUC [0,B1] | AUROC | "
        "Paket skorları |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | :--- |",
    ]
    for scenario in scenarios:
        auc = scenario["quality_cost_auc_0_to_b1_model_cost_only"]
        for row in scenario["results"]:
            auroc = row["auroc_small_sufficient"]
            lines.append(
                f"| {scenario['scenario']} | {row['name']} | {row['macro_mean_score']:.3f} | "
                f"{row['total_cost_usd']:.8f} | {auc:.4f} | "
                f"{auroc if auroc is not None else 'TODO'} | {row['per_package_scores']} |"
            )
    return lines


def _calibration_markdown(payload: Mapping[str, Any], alignment: Mapping[str, Any]) -> list[str]:
    threshold = payload["cascade_threshold_selection"]
    val_eval = payload["val_evaluation"]
    lines = [
        f"# Faz 1.5 - Cascade kalibrasyonu (scorer {ORACLE_SCORER_VERSION} / {AGENT_SCORING})",
        "",
    ]
    for tier, rep in payload["temperature_calibrations"].items():
        lines.append(
            f"- {tier}: T={rep['selected_temperature']}, n={rep['n_calibrated']}, eksik "
            f"logprob={rep['n_missing_logprobs']}, ECE {rep['ece_before']:.4f}→"
            f"{rep['ece_after']:.4f}."
        )
    lines.extend(
        [
            f"- Cascade eşiği train'de `{threshold['selected_threshold']:.2f}`; B1 makro "
            f"`{threshold['b1_mean_score']:.2f}`, δ_max `{threshold['margin_points']}`, marj "
            f"sağlandı `{threshold['meets_margin']}`.",
            f"- Val puanlanan {val_eval['n_evaluated']}/{val_eval['n_val_items']}; ertelenen "
            f"comparison {val_eval['n_deferred']}; AUC `[0,B1]` "
            f"`{val_eval['comparison']['pareto_auc']:.4f}`.",
            f"- Resmi oracle etiketiyle uyum: {alignment['oracle_label_comparison_count']} "
            f"öğede {alignment['oracle_label_mismatch_count']} uyuşmazlık.",
            _evaluated_split_line(payload["source"]["test_split_read"]),
        ]
    )
    return lines


def _cost_markdown(payload: Mapping[str, Any]) -> list[str]:
    lines = [
        f"# Faz 1.6 - Maliyet tablosu (scorer {ORACLE_SCORER_VERSION} / {AGENT_SCORING})",
        "",
        "| Politika | Skor | CR/öğe | Token/öğe | CR/1M token | GPU izole | GPU amorti |",
        "| :--- | ---: | ---: | ---: | ---: | :--- | :--- |",
    ]
    for name, row in payload["mix_summaries"].items():
        lines.append(
            f"| {name} | {row['mean_score']:.2f} | {row['cost_per_item_usd']:.8f} | "
            f"{row['tokens_per_item']:.1f} | {row.get('cost_per_1m_tokens_usd', 'TODO')} | "
            f"{TODO} | {TODO} |"
        )
    for row in payload["embedding_router_model_only_rows"]:
        n_items = row["n_items"]
        tokens = (row["total_tokens_in"] + row["total_tokens_out"]) / n_items
        lines.append(
            f"| {row['name']} (yalnız yanıt) | {row['macro_mean_score']:.2f} | "
            f"{row['total_cost_usd'] / n_items:.8f} | {tokens:.1f} | "
            f"{row['cost_per_1m_tokens_usd']:.4f} | {TODO} | {TODO} |"
        )
    lines.extend(
        [
            "",
            "- Kayıt değerleri CR'dir; eski `*_usd` alan adları USD dönüşümü anlamına gelmez.",
            f"- Embedding API kullanımı {payload['embedding_api_tokens']} token; maliyeti "
            f"`{TODO}` ve yalnız-yanıt satırlarına dahil değildir.",
            "- Comparison puanlanamadığından kalan paket ağırlıkları yeniden ölçeklenmiştir; "
            "sahip onayı bekliyor.",
            f"- GPU-saniye sütunları `{TODO}`.",
            "",
            "## Fiyat oranı duyarlılığı",
            "",
        ]
    )
    for name, points in payload["price_ratio_curves"].items():
        lines.extend(
            [
                f"### {name}",
                "",
                "| Oran | Politika CR/öğe | B1 CR/öğe | Azalma (%) |",
                "| ---: | ---: | ---: | ---: |",
            ]
        )
        for point in points:
            reduction = point.get("cost_reduction_pct")
            lines.append(
                f"| {point['ratio']} | {point['policy_cost_per_item_usd']:.8f} | "
                f"{point['baseline_cost_per_item_usd']:.8f} | "
                f"{reduction if reduction is not None else 'TODO'} |"
            )
        lines.append("")
    return lines


def run_test_size(args: argparse.Namespace) -> int:
    """Faz 1.1: PREREG section 4c test size recommendation from first-repeat val scores."""
    if evaluates_test(args.split_manifest):
        msg = "The size of the test is fixed on validation; it cannot come from the test split"
        raise ValueError(msg)
    _create_out_dirs(args.out_dir, ("",))
    _, val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    ctx = build_store_context(args.config, args.models, args.store)
    judged = judged_scores(args.labels) if args.labels is not None else {}
    scored = [it for it in val if is_scored(it, judged)]
    small_scores: list[float] = []
    large_scores: list[float] = []
    for item in scored:
        for tier_name, bucket in (("small", small_scores), ("large", large_scores)):
            if (item.item_id, tier_name, 0) in judged:
                bucket.append(judged[item.item_id, tier_name, 0])
                continue
            record = ctx.record(item, tier_name, 0)
            bucket.append(
                score_item(
                    item,
                    record.response_text,
                    tool_calls_json=record.tool_calls_json,
                    agent_scoring=AGENT_SCORING,
                )
            )
    decision = final_test_size_from_val(scored, small_scores, large_scores)
    payload = {
        "prereg_rule": (
            "PREREG.md §4c; fixed before val/test outcomes: first repeat, delta=3, alpha=0.05, "
            "power=0.80, min test n=400, ICC floor=0.25, test fraction=0.40."
        ),
        "source": {
            "safe_validation_items": len(val),
            "scored_items": len(scored),
            "deferred_comparison_items": len(val) - len(scored),
            "repeat_indices_used": [0],
            "oracle_scorer_version": ORACLE_SCORER_VERSION,
            "state_match_agent_scoring": AGENT_SCORING,
            "test_split_read": False,
            "api_calls": 0,
        },
        "decision": asdict(decision),
        "limitations": [
            *(
                []
                if has_judged_comparison(val, judged)
                else [
                    "Provisional because comparison labels remain deferred; comparison items "
                    "were excluded from val scores."
                ]
            ),
            "This is a recommended test size only; it does not change PREREG.md or freeze a "
            "test set.",
        ],
    }
    _write_json(args.out_dir / "sizing_report.json", payload)
    logger.info(
        "test-size done: val=%d scored=%d ICC_val=%.6f ICC_used=%.2f required=%d total=%d",
        len(val),
        len(scored),
        decision.icc_val,
        decision.icc_used,
        decision.required_test_size,
        decision.total_dataset_size,
    )
    return 0


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--data", type=Path, default=Path("data/routebench/train_val_1768_v1_draft4.jsonl")
    )
    parser.add_argument(
        "--release-items-dir",
        type=Path,
        default=Path("runs/release/tr-routebench-v1-draft4-trainval/items"),
    )
    parser.add_argument(
        "--split-manifest", type=Path, default=Path("data/routebench/split_manifest_v1_draft4.json")
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/experiments/routebench-v1-draft4-trainval-think.yaml"),
    )
    parser.add_argument("--models", type=Path, default=Path("configs/models.yaml"))
    parser.add_argument("--store", type=Path, default=Path("runs/store-v1"))
    parser.add_argument("--out-dir", type=Path, required=True)


def add_routing_inputs(routing: argparse.ArgumentParser) -> None:
    """Register the pinned train/val data, oracle, embedding and store inputs."""
    _add_common(routing)
    routing.add_argument(
        "--labels",
        type=Path,
        default=Path("runs/oracle-labels-v1draft4-scorer14-20261210/oracle_labels.jsonl"),
    )
    routing.add_argument(
        "--embeddings", type=Path, default=Path("runs/faz1.4-router-val-20261217/embeddings.jsonl")
    )
    routing.add_argument(
        "--embedding-manifest",
        type=Path,
        default=Path("runs/faz1.4-router-val-20261217/embedding_manifest.json"),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    sub = parser.add_subparsers(dest="command", required=True)
    routing = sub.add_parser("routing", help="Faz 1.4 routers, 1.5 cascade, 1.6 cost")
    add_routing_inputs(routing)
    routing.add_argument(
        "--two-stage-replay",
        type=Path,
        help="Reuse candidate 26 decisions from the pinned finalist report",
    )
    routing.set_defaults(func=run_routing)
    size = sub.add_parser("test-size", help="Faz 1.1 PREREG §4c test size recommendation")
    _add_common(size)
    size.add_argument("--labels", type=Path, help="Label file with the judge scores, if any")
    size.set_defaults(func=run_test_size)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    result: int = args.func(args)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
