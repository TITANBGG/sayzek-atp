"""Offline GPU-free B0/B1 baseline simulator over the immutable output store."""

import copy
import csv
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, Field

from sayzek.config import deep_merge_dicts, load_yaml_config
from sayzek.manifest import (
    CostSummary,
    ModelEntry,
    build_run_id,
    create_manifest,
    sha256_file,
    write_manifest,
)
from sayzek.scoring import (
    SCORER_VERSION,
    AgentScoringMode,
    exact_label_score,
    first_step_match_score,
    numbered_options_from_prompt,
    numeric_tolerance_score,
    state_match_score,
    turkish_token_f1,
)
from sayzek.scoring.content_rule import content_match, split_extraction_prompt
from sayzek.scoring.oracle import threshold_for_scorer
from sayzek.scoring.state_match import first_step_accepts, gold_trace, parse_step
from sayzek.store import (
    ImmutableParquetStore,
    KeyVersion,
    compute_output_key_v0,
    compute_output_key_v1,
)
from sayzek.telemetry import (
    CostRecord,
    JsonlTelemetryWriter,
    StageTimings,
    TelemetryRecord,
    hash_text,
)

logger = logging.getLogger(__name__)


class RouteItem(BaseModel):
    """Evaluation item schema enforcing template_id and source_group_id (Hard Gate 4)."""

    item_id: str = Field(min_length=1)
    package: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    gold_answer: str
    scorer_type: Literal["em_f1", "numeric", "label", "rubric", "state_match"]
    template_id: str = Field(min_length=1)
    source_group_id: str = Field(min_length=1)
    difficulty: Literal["easy", "medium", "hard"] | None = None
    sampling_params: dict[str, Any] = Field(default_factory=dict)
    repeat_idx: int = Field(default=0, ge=0)
    rubric: list[str] | None = None
    # Left out of dumps when absent, so that data files written before `draft5` keep their bytes.
    accepted_answers: list[str] | None = Field(
        default=None, min_length=1, exclude_if=lambda value: value is None
    )
    agent_spec: dict[str, Any] | None = None
    generator_model: str | None = None
    review_status: Literal["draft", "verified", "rejected"] | None = None


class TierPricing(BaseModel):
    """Registered tier metadata and token pricing for offline cost calculation."""

    tier: str
    name: str
    revision: str
    quantization: str = "4-bit"
    server: str = "vllm"
    price_per_1m_in_usd: float = Field(default=0.0, ge=0.0)
    price_per_1m_out_usd: float = Field(default=0.0, ge=0.0)
    extra_body: dict[str, Any] = Field(default_factory=dict)


class BaselineSummary(BaseModel):
    """Aggregate offline quality and two-view cost summary (ADR-005)."""

    baseline: str
    tier: str
    n_items: int
    mean_score: float
    total_tokens_in: int
    total_tokens_out: int
    total_cost_usd: float
    cost_per_1m_tokens_usd: float
    gpu_seconds_isolated: float | None
    gpu_seconds_amortized: float | None


def effective_sampling_params(
    base: dict[str, Any], item: RouteItem, tier_params: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Merge sampling params: experiment defaults < per-tier overrides < per-item overrides."""
    return {**base, **(tier_params or {}), **item.sampling_params}


def repeat_seed(base_seed: int, repeat_idx: int) -> int:
    """Deterministic per-repeat sampling seed."""
    return base_seed * 1000 + repeat_idx


def parse_key_version(raw: object) -> KeyVersion:
    """Validate and narrow a store/manifest `key_version` string (`v0` or `v1`)."""
    text = str(raw)
    if text not in ("v0", "v1"):
        msg = f"Unsupported key_version {raw!r}; expected 'v0' or 'v1'."
        raise ValueError(msg)
    return cast(KeyVersion, text)


def extract_item_tools(item: RouteItem) -> list[dict[str, Any]] | None:
    """Extract normalized OpenAI `tools` definitions from `item.agent_spec`, if declared."""
    if not isinstance(item.agent_spec, Mapping):
        return None
    raw_tools = item.agent_spec.get("tools")
    if not isinstance(raw_tools, list) or not raw_tools:
        return None
    normalized: list[dict[str, Any]] = []
    for entry in raw_tools:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("type") == "function" and isinstance(entry.get("function"), Mapping):
            normalized.append(copy.deepcopy(dict(entry)))
        elif "name" in entry:
            fn_spec = {str(k): copy.deepcopy(v) for k, v in entry.items() if k != "type"}
            normalized.append({"type": "function", "function": fn_spec})
    return normalized or None


def build_effective_request_body(
    *,
    item: RouteItem,
    tier: TierPricing,
    sampling_params: Mapping[str, Any],
    tier_sampling_params: Mapping[str, Any] | None = None,
    default_body: Mapping[str, Any] | None = None,
    seed: int | None = None,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
    include_tools: bool = True,
) -> dict[str, Any]:
    """Build the single canonical chat-completion request body used for sending and v1 hashing."""
    tier_defaults = deep_merge_dicts(default_body or {}, tier.extra_body)
    exp_merged = deep_merge_dicts(tier_defaults, sampling_params)
    tier_merged = deep_merge_dicts(exp_merged, tier_sampling_params or {})
    merged_params = deep_merge_dicts(tier_merged, item.sampling_params)

    body: dict[str, Any] = {
        "model": tier.name,
        "messages": [{"role": "user", "content": item.prompt}],
        **merged_params,
    }
    if seed is not None and "seed" not in body:
        body["seed"] = seed
    if request_logprobs:
        body.setdefault("logprobs", True)
        body.setdefault("top_logprobs", top_logprobs)
    if include_tools:
        tools = extract_item_tools(item)
        if tools:
            body.setdefault("tools", tools)
        if isinstance(item.agent_spec, Mapping) and "tool_choice" in item.agent_spec:
            body.setdefault("tool_choice", copy.deepcopy(item.agent_spec["tool_choice"]))
    return body


def resolve_output_key(
    *,
    key_version: KeyVersion,
    item: RouteItem,
    tier: TierPricing,
    model_revision: str,
    sampling_params: Mapping[str, Any],
    repeat_idx: int,
    tier_sampling_params: Mapping[str, Any] | None = None,
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
) -> str:
    """Resolve the single store key for `key_version` without cross-version fallback."""
    if key_version == "v0":
        return compute_output_key_v0(
            prompt=item.prompt,
            model_revision=model_revision,
            sampling_params=effective_sampling_params(
                dict(sampling_params),
                item,
                dict(tier_sampling_params) if tier_sampling_params else None,
            ),
            repeat_idx=repeat_idx,
        )
    if key_version == "v1":
        request_body = build_effective_request_body(
            item=item,
            tier=tier,
            sampling_params=sampling_params,
            tier_sampling_params=tier_sampling_params,
            default_body=default_body,
            seed=repeat_seed(base_seed, repeat_idx),
            request_logprobs=request_logprobs,
            top_logprobs=top_logprobs,
            include_tools=True,
        )
        return compute_output_key_v1(
            request_body=request_body,
            model_revision=model_revision,
            repeat_idx=repeat_idx,
        )
    msg = f"Unsupported key_version {key_version!r}; expected 'v0' or 'v1'."
    raise ValueError(msg)


def _str_mapping(value: object, what: str, config_path: Path) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        msg = f"`{what}` must be a mapping in {config_path}"
        raise ValueError(msg)
    return {str(k): v for k, v in value.items()}


def load_sampling_config(
    cfg: dict[str, Any], config_path: Path
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Return (`sampling_params`, `tier_sampling_params`) from an experiment config."""
    base = _str_mapping(cfg.get("sampling_params"), "sampling_params", config_path)
    raw_tiers = _str_mapping(cfg.get("tier_sampling_params"), "tier_sampling_params", config_path)
    per_tier = {
        tier: _str_mapping(params, f"tier_sampling_params.{tier}", config_path)
        for tier, params in raw_tiers.items()
    }
    return base, per_tier


def _accepts(
    item: RouteItem, accepted: Sequence[str], prediction: str, tool_calls_json: str | None
) -> bool:
    """Whether the prediction is one of the accepted answers of its package."""
    if item.scorer_type == "em_f1":
        passage, question = split_extraction_prompt(item.prompt)
        return any(
            turkish_token_f1(prediction, gold) >= threshold_for_scorer("em_f1")
            or content_match(passage=passage, question=question, gold=gold, answer=prediction)
            for gold in accepted
        )
    if item.scorer_type == "numeric":
        return any(numeric_tolerance_score(prediction, gold) == 100.0 for gold in accepted)
    if item.scorer_type == "label":
        options = numbered_options_from_prompt(item.prompt)
        return any(exact_label_score(prediction, gold, options=options) == 100 for gold in accepted)
    if item.scorer_type == "state_match":
        return first_step_accepts(
            tool_calls_json,
            accepted=[parse_step(step) for step in accepted],
            trace=gold_trace(item.gold_answer),
            tools=extract_item_tools(item) or [],
        )
    msg = f"accepted_answers does not apply to {item.scorer_type!r}"
    raise ValueError(msg)


def score_item(
    item: RouteItem,
    prediction: str,
    *,
    tool_calls_json: str | None = None,
    agent_scoring: AgentScoringMode = "full_trace",
) -> float:
    """Score a prediction on a 0–100 scale.

    Questions with `accepted_answers` (data version `draft5`) are right or wrong: any listed answer
    counts, extraction follows the content rule and agent calls the tolerant first-step rule.
    """
    if item.accepted_answers is not None:
        right = _accepts(item, item.accepted_answers, prediction, tool_calls_json)
        return 100.0 if right else 0.0
    if item.scorer_type == "em_f1":
        return turkish_token_f1(prediction, item.gold_answer)
    if item.scorer_type == "numeric":
        return numeric_tolerance_score(prediction, item.gold_answer)
    if item.scorer_type == "label":
        return exact_label_score(
            prediction, item.gold_answer, options=numbered_options_from_prompt(item.prompt)
        )
    if item.scorer_type == "state_match":
        scorer_fn = first_step_match_score if agent_scoring == "first_step" else state_match_score
        return scorer_fn(
            prediction,
            item.gold_answer,
            tools=extract_item_tools(item),
            tool_calls_json=tool_calls_json,
        )
    msg = (
        f"Offline scorer for scorer_type={item.scorer_type!r} is not implemented "
        "(requires Phase 1 rubric judge)."
    )
    raise NotImplementedError(msg)


def load_route_items(data_path: Path) -> list[RouteItem]:
    """Load and validate JSONL evaluation items from disk."""
    items: list[RouteItem] = []
    with data_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped:
                items.append(RouteItem.model_validate_json(stripped))
    return items


def load_tier_pricing(models_yaml: Path) -> dict[str, TierPricing]:
    """Load tier metadata, token pricing, and merged `extra_body` from `configs/models.yaml`."""
    raw = load_yaml_config(models_yaml)
    defaults_raw = raw.get("defaults", {})
    defaults_extra_raw = (
        defaults_raw.get("extra_body", {}) if isinstance(defaults_raw, dict) else {}
    )
    defaults_extra = (
        {str(k): v for k, v in defaults_extra_raw.items()}
        if isinstance(defaults_extra_raw, Mapping)
        else {}
    )
    tiers_raw = raw.get("tiers", {})
    if not isinstance(tiers_raw, dict):
        msg = f"Expected `tiers` mapping in {models_yaml}"
        raise ValueError(msg)
    tiers: dict[str, TierPricing] = {}
    for tier_name, spec in tiers_raw.items():
        if not isinstance(spec, dict):
            continue
        name = str(spec.get("name", tier_name))
        raw_rev_val = spec.get("revision")
        raw_rev = str(raw_rev_val).strip() if raw_rev_val is not None else ""
        src_val = spec.get("source_model")
        source_model = str(src_val).strip() if src_val is not None else ""
        if raw_rev and not raw_rev.startswith("TODO"):
            revision = raw_rev
        elif source_model:
            revision = f"{name}@{source_model}"
        else:
            revision = raw_rev or "TODO(ölçülecek)"
        tier_extra_raw = spec.get("extra_body", {})
        tier_extra = (
            {str(k): v for k, v in tier_extra_raw.items()}
            if isinstance(tier_extra_raw, Mapping)
            else {}
        )
        tiers[str(tier_name)] = TierPricing(
            tier=str(tier_name),
            name=name,
            revision=revision,
            quantization=str(spec.get("quantization", "4-bit")),
            server=str(spec.get("server", "vllm")),
            price_per_1m_in_usd=float(spec.get("price_per_1m_in_usd", 0.0)),
            price_per_1m_out_usd=float(spec.get("price_per_1m_out_usd", 0.0)),
            extra_body=deep_merge_dicts(defaults_extra, tier_extra),
        )
    return tiers


def simulate_b0_b1(
    items: list[RouteItem],
    store: ImmutableParquetStore,
    tiers: dict[str, TierPricing],
    *,
    sampling_params: dict[str, Any] | None = None,
    tier_sampling_params: dict[str, dict[str, Any]] | None = None,
    key_version: KeyVersion = "v0",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
) -> tuple[list[BaselineSummary], list[TelemetryRecord]]:
    """Simulate B0 (always-small) and B1 (always-large) offline from the immutable store.

    `sampling_params` are the experiment-level defaults, `tier_sampling_params` per-tier
    overrides; per-item params override both.
    """
    base_params = sampling_params or {}
    per_tier = tier_sampling_params or {}
    baseline_to_tier = [("B0", "small"), ("B1", "large")]
    summaries: list[BaselineSummary] = []
    telemetry_records: list[TelemetryRecord] = []

    for baseline, tier_name in baseline_to_tier:
        tier_info = tiers.get(tier_name)
        if tier_info is None:
            msg = f"Missing required tier {tier_name!r} for baseline {baseline}"
            raise KeyError(msg)

        scores: list[float] = []
        total_in = 0
        total_out = 0
        total_usd = 0.0
        iso_values: list[float] = []
        amo_values: list[float] = []

        for item in items:
            key = resolve_output_key(
                key_version=key_version,
                item=item,
                tier=tier_info,
                model_revision=tier_info.revision,
                sampling_params=base_params,
                repeat_idx=item.repeat_idx,
                tier_sampling_params=per_tier.get(tier_name),
                default_body=default_body,
                base_seed=base_seed,
                request_logprobs=request_logprobs,
                top_logprobs=top_logprobs,
            )
            output = store.get(key)
            if output is None:
                msg = (
                    f"Missing immutable store entry for item={item.item_id!r}, "
                    f"tier={tier_name!r}, revision={tier_info.revision!r}"
                )
                raise KeyError(msg)

            item_score = score_item(
                item, output.response_text, tool_calls_json=output.tool_calls_json
            )
            scores.append(item_score)
            total_in += output.tokens_in
            total_out += output.tokens_out

            item_usd = (output.tokens_in / 1_000_000.0) * tier_info.price_per_1m_in_usd + (
                output.tokens_out / 1_000_000.0
            ) * tier_info.price_per_1m_out_usd
            total_usd += item_usd
            if output.gpu_seconds_isolated is not None:
                iso_values.append(output.gpu_seconds_isolated)
            if output.gpu_seconds_amortized is not None:
                amo_values.append(output.gpu_seconds_amortized)

            telemetry_records.append(
                TelemetryRecord(
                    request_id=f"{baseline.lower()}-{item.item_id}",
                    tenant="offline-sim",
                    route_decision=baseline,
                    scores={"score": item_score},
                    tier=tier_name,
                    model_revision=tier_info.revision,
                    tokens_in=output.tokens_in,
                    tokens_out=output.tokens_out,
                    stage_ms=StageTimings(upstream=output.latency_ms, total=output.latency_ms),
                    cost=CostRecord(
                        usd=item_usd,
                        gpu_seconds_isolated=output.gpu_seconds_isolated,
                        gpu_seconds_amortized=output.gpu_seconds_amortized,
                    ),
                    redacted=True,
                    prompt_sha256=hash_text(item.prompt),
                )
            )

        total_tokens = total_in + total_out
        cost_per_1m = (total_usd * 1_000_000.0 / total_tokens) if total_tokens > 0 else 0.0
        summaries.append(
            BaselineSummary(
                baseline=baseline,
                tier=tier_name,
                n_items=len(items),
                mean_score=(sum(scores) / len(scores)) if scores else 0.0,
                total_tokens_in=total_in,
                total_tokens_out=total_out,
                total_cost_usd=total_usd,
                cost_per_1m_tokens_usd=cost_per_1m,
                gpu_seconds_isolated=sum(iso_values) if iso_values else None,
                gpu_seconds_amortized=sum(amo_values) if amo_values else None,
            )
        )

    return summaries, telemetry_records


def _write_summary_tables(summaries: list[BaselineSummary], tables_dir: Path) -> list[str]:
    """Write CSV and Markdown B0/B1 summary tables and return relative paths."""
    tables_dir.mkdir(parents=True, exist_ok=True)
    csv_path = tables_dir / "b0_b1_summary.csv"
    md_path = tables_dir / "b0_b1_summary.md"

    headers = [
        "baseline",
        "tier",
        "n_items",
        "mean_score",
        "total_tokens_in",
        "total_tokens_out",
        "total_cost_usd",
        "cost_per_1m_tokens_usd",
        "gpu_seconds_isolated",
        "gpu_seconds_amortized",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        for s in summaries:
            writer.writerow(
                [
                    s.baseline,
                    s.tier,
                    s.n_items,
                    f"{s.mean_score:.4f}",
                    s.total_tokens_in,
                    s.total_tokens_out,
                    f"{s.total_cost_usd:.8f}",
                    f"{s.cost_per_1m_tokens_usd:.4f}",
                    (
                        f"{s.gpu_seconds_isolated:.6f}"
                        if s.gpu_seconds_isolated is not None
                        else "TODO(ölçülecek)"
                    ),
                    (
                        f"{s.gpu_seconds_amortized:.6f}"
                        if s.gpu_seconds_amortized is not None
                        else "TODO(ölçülecek)"
                    ),
                ]
            )

    md_lines = [
        "| Baseline | Tier | N | Mean Score | $/1M Tokens | GPU-s (Isolated) | GPU-s (Amortized) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in summaries:
        iso_str = (
            f"{s.gpu_seconds_isolated:.4f}"
            if s.gpu_seconds_isolated is not None
            else "TODO(ölçülecek)"
        )
        amo_str = (
            f"{s.gpu_seconds_amortized:.4f}"
            if s.gpu_seconds_amortized is not None
            else "TODO(ölçülecek)"
        )
        md_lines.append(
            f"| {s.baseline} | {s.tier} | {s.n_items} | {s.mean_score:.2f} | "
            f"{s.cost_per_1m_tokens_usd:.4f} | {iso_str} | {amo_str} |"
        )
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return ["tables/b0_b1_summary.csv", "tables/b0_b1_summary.md"]


def run_experiment_from_config(config_path: Path) -> Path:
    """Execute an offline B0/B1 experiment YAML config and persist run artifacts."""
    cfg = load_yaml_config(config_path)
    data_path = Path(str(cfg["data_path"]))
    models_path = Path(str(cfg["models_config"]))
    store_dir = Path(str(cfg["output_store_dir"]))
    runs_dir = Path(str(cfg.get("runs_dir", "runs")))
    data_version = str(cfg.get("data_version", "pilot-v0"))
    prompt_version = str(cfg.get("prompt_version", "v0.1"))
    scorer_version = str(cfg.get("scorer_version", SCORER_VERSION))
    seed = int(cfg.get("seed", 42))
    key_version = parse_key_version(cfg.get("key_version", "v0"))
    raw_collect = cfg.get("collect") or {}
    collect_cfg = raw_collect if isinstance(raw_collect, Mapping) else {}
    request_logprobs = bool(collect_cfg.get("request_logprobs", True))
    top_logprobs = int(collect_cfg.get("top_logprobs", 5))

    items = load_route_items(data_path)
    tiers = load_tier_pricing(models_path)
    store = ImmutableParquetStore(store_dir)
    sampling_params, tier_sampling_params = load_sampling_config(cfg, config_path)
    summaries, telemetry_records = simulate_b0_b1(
        items,
        store,
        tiers,
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        key_version=key_version,
        base_seed=seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
    )

    model_entries = [
        ModelEntry(
            tier=t.tier,
            name=t.name,
            revision=t.revision,
            quantization=t.quantization,
            server=t.server,
            price_per_1m_in_usd=t.price_per_1m_in_usd,
            price_per_1m_out_usd=t.price_per_1m_out_usd,
            currency="CR",
        )
        for t in tiers.values()
    ]
    total_in = sum(s.total_tokens_in for s in summaries)
    total_out = sum(s.total_tokens_out for s in summaries)
    total_usd = sum(s.total_cost_usd for s in summaries)
    iso_parts = [s.gpu_seconds_isolated for s in summaries if s.gpu_seconds_isolated is not None]
    amo_parts = [s.gpu_seconds_amortized for s in summaries if s.gpu_seconds_amortized is not None]
    cost_summary = CostSummary(
        tokens_in=total_in,
        tokens_out=total_out,
        usd=total_usd,
        gpu_seconds_isolated=sum(iso_parts) if iso_parts else None,
        gpu_seconds_amortized=sum(amo_parts) if amo_parts else None,
    )

    prelim_manifest = create_manifest(
        config_path=config_path,
        models_yaml_sha256=sha256_file(models_path),
        data_version=data_version,
        data_path=data_path,
        key_version=key_version,
        store_path=store_dir.as_posix(),
        models=model_entries,
        prompt_version=prompt_version,
        scorer_version=scorer_version,
        seed=seed,
        cost=cost_summary,
    )
    run_id = build_run_id(prelim_manifest.created_at, sha256_file(config_path))
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    writer = JsonlTelemetryWriter(run_dir / "telemetry.jsonl")
    for record in telemetry_records:
        writer.write_sync(record)

    output_files = _write_summary_tables(summaries, run_dir / "tables")
    final_manifest = prelim_manifest.model_copy(update={"run_id": run_id, "outputs": output_files})
    write_manifest(final_manifest, run_dir / "manifest.json")
    logger.info("Completed experiment run_id=%s in %s", run_id, run_dir)
    return run_dir
