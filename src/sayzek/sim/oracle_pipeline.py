"""Faz 1.3 oracle labeling pipeline over the immutable Parquet store (PREREG §2)."""

from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from sayzek.manifest import get_git_state, sha256_file
from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.scoring import SCORER_VERSION, AgentScoringMode
from sayzek.scoring.oracle import (
    MIN_CORRECT,
    REQUIRED_REPEATS,
    UNSOLVABLE,
    is_sufficient,
    oracle_label,
    threshold_for_scorer,
)
from sayzek.sim.b0_b1 import (
    RouteItem,
    TierPricing,
    load_route_items,
    resolve_output_key,
    score_item,
)
from sayzek.sim.baselines import ScoreOverrides, _lookup_record
from sayzek.sim.calibration import ensure_non_test_items
from sayzek.sim.splits import (
    SPLIT_NAMES,
    SplitManifest,
    build_split_manifest,
    split_route_items,
)
from sayzek.store import ImmutableParquetStore, ImmutableWriteError, KeyVersion, OutputRecord

logger = logging.getLogger(__name__)

LabelVariant = Literal["primary", "sensitivity_excl_truncated"]
LABEL_VARIANTS: tuple[LabelVariant, ...] = ("primary", "sensitivity_excl_truncated")
DEFAULT_LABEL_VARIANT: LabelVariant = "primary"
UNDETERMINED = "undetermined"
TierCollectionStatus = Literal["complete", "pending_collection"]
DEFAULT_SPLIT_SOURCE = Path("data/routebench/v1_draft3.jsonl")
DEFAULT_SPLIT_MANIFEST = Path("data/routebench/split_manifest_v1_draft3.json")
DEFAULT_SPLIT_SEED = 42

_AUTO_SCORER_TYPES: frozenset[str] = frozenset({"numeric", "label", "em_f1", "state_match"})
_DEFER_REASON_BY_SCORER: Mapping[str, str] = {
    "rubric": "rubric_scorer_pending",
}


class RepeatQualityFlags(BaseModel):
    """Per-repeat response quality flags captured alongside oracle scores."""

    repeat_idx: int
    finish_reason: str | None = None
    is_truncated: bool
    is_empty: bool
    upstream_fingerprint: str | None = None


class SensitivityLabelResult(BaseModel):
    """Oracle verdict under `sensitivity_excl_truncated` (excluding `finish_reason=='length'`)."""

    oracle_label: str | None = None
    non_monotonic: bool | None = None
    sufficient_by_tier: dict[str, bool | None] = Field(default_factory=dict)
    n_valid_repeats_by_tier: dict[str, int] = Field(default_factory=dict)


class TierCoverageSummary(BaseModel):
    """Per-tier store coverage counts across requested items and repeats."""

    complete_items: int = 0
    pending_collection_items: int = 0
    collected_repeats: int = 0
    expected_repeats: int = 0


class OracleItemLabel(BaseModel):
    """Per-item Faz 1.3 oracle labeling verdict across 3 tiers × 3 repeats."""

    item_id: str
    package: str
    scorer_type: str
    scorer_version: str = SCORER_VERSION
    agent_scoring: AgentScoringMode = "first_step"
    status: Literal["labeled", "deferred", "pending_collection"]
    oracle_label: str | None = None
    non_monotonic: bool | None = None
    defer_reason: str | None = None
    sufficient_by_tier: dict[str, bool] = Field(default_factory=dict)
    repeat_scores_by_tier: dict[str, list[float]] = Field(default_factory=dict)
    content_hashes_by_tier: dict[str, list[str]] = Field(default_factory=dict)
    tier_status_by_tier: dict[str, TierCollectionStatus] = Field(default_factory=dict)
    repeat_flags_by_tier: dict[str, list[RepeatQualityFlags]] = Field(default_factory=dict)
    sensitivity_excl_truncated: SensitivityLabelResult | None = None


class OracleTableSummary(BaseModel):
    """Aggregate Faz 1.3 oracle labeling metrics and overwrite-guard status."""

    total_items: int = 0
    labeled_items: int = 0
    deferred_items: int = 0
    pending_collection_items: int = 0
    unsolvable_count: int = 0
    non_monotonic_count: int = 0
    scorer_version: str = SCORER_VERSION
    agent_scoring: AgentScoringMode = "first_step"
    allow_partial: bool = False
    default_label_variant: LabelVariant = DEFAULT_LABEL_VARIANT
    label_variants: list[LabelVariant] = Field(default_factory=lambda: list(LABEL_VARIANTS))
    overwrite_protection_verified: bool = False
    label_counts: dict[str, int] = Field(default_factory=dict)
    deferred_by_reason: dict[str, int] = Field(default_factory=dict)
    per_package_label_counts: dict[str, dict[str, int]] = Field(default_factory=dict)
    tier_coverage: dict[str, TierCoverageSummary] = Field(default_factory=dict)
    sensitivity_label_counts: dict[str, int] = Field(default_factory=dict)
    sensitivity_unsolvable_count: int = 0
    sensitivity_undetermined_count: int = 0
    sensitivity_non_monotonic_count: int = 0
    variant_changed_items: int = 0
    per_package_sensitivity_label_counts: dict[str, dict[str, int]] = Field(default_factory=dict)


class OracleLabelManifest(BaseModel):
    """Provenance manifest for a Faz 1.3 oracle labeling run."""

    schema_version: str = "1.0"
    created_at: datetime
    git_commit: str
    git_dirty: bool
    config_path: str
    config_sha256: str
    data_path: str
    data_sha256: str
    store_path: str
    scorer_version: str = SCORER_VERSION
    agent_scoring: AgentScoringMode = "first_step"
    collection_scorer_version: str | None = None
    collection_scorer_version_source: Literal["collection_manifest", "config_fallback"] | None = (
        None
    )
    collection_manifest_paths: list[str] = Field(default_factory=list)
    default_label_variant: LabelVariant = DEFAULT_LABEL_VARIANT
    label_variants: list[LabelVariant] = Field(default_factory=lambda: list(LABEL_VARIANTS))
    allow_partial: bool = False
    used_content_hashes_count: int = 0
    used_content_hashes: list[str] = Field(default_factory=list)


def has_tool_calls(tool_calls_json: str | None) -> bool:
    """Return True when `tool_calls_json` encodes at least one non-empty tool call."""
    if tool_calls_json is None:
        return False
    stripped = tool_calls_json.strip()
    if not stripped:
        return False
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return True
    if parsed is None:
        return False
    if isinstance(parsed, list):
        return len(parsed) > 0
    return bool(parsed)


def compute_quality_flags(record: OutputRecord) -> RepeatQualityFlags:
    """Compute per-repeat truncation and emptiness flags from an `OutputRecord`."""
    is_truncated = record.finish_reason == "length"
    is_empty = record.response_text.strip() == "" and not has_tool_calls(record.tool_calls_json)
    return RepeatQualityFlags(
        repeat_idx=record.repeat_idx,
        finish_reason=record.finish_reason,
        is_truncated=is_truncated,
        is_empty=is_empty,
        upstream_fingerprint=record.upstream_fingerprint,
    )


def _is_sufficient_for_valid_repeats(
    repeat_scores: Sequence[float],
    *,
    correct_threshold: float,
) -> bool:
    """Apply the fixed 2/3 sufficiency rule to the non-truncated valid repeats."""
    if len(repeat_scores) == REQUIRED_REPEATS:
        return is_sufficient(repeat_scores, correct_threshold=correct_threshold)
    if not repeat_scores:
        msg = "Cannot evaluate sufficiency with zero valid repeats"
        raise ValueError(msg)
    n_correct = sum(score >= correct_threshold for score in repeat_scores)
    return n_correct * REQUIRED_REPEATS >= MIN_CORRECT * len(repeat_scores)


def _assert_non_test_path(data_path: Path) -> None:
    """Enforce Hard Gate 7 on dataset path components."""
    lower_parts = [part.lower() for part in data_path.parts]
    if "test" in lower_parts or data_path.name.lower() in {"test.jsonl", "test.json"}:
        msg = f"Hard Gate 7 violation: refusing to label test dataset path {data_path.as_posix()!r}"
        raise ValueError(msg)


def load_route_items_non_test(data_path: Path) -> tuple[list[RouteItem], dict[str, str]]:
    """Load RouteItems from JSONL while enforcing Hard Gate 7 (no test split items)."""
    _assert_non_test_path(data_path)
    items: list[RouteItem] = []
    item_splits: dict[str, str] = {}
    with data_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            raw = json.loads(stripped)
            if not isinstance(raw, Mapping):
                msg = f"Expected JSON object line in {data_path}"
                raise ValueError(msg)
            raw_split = raw.get("split")
            split_val = str(raw_split).strip().lower() if raw_split is not None else None
            if split_val == "test":
                msg = (
                    f"Hard Gate 7 violation: test split item {raw.get('item_id')!r} "
                    f"found in {data_path.as_posix()!r}"
                )
                raise ValueError(msg)
            item = RouteItem.model_validate(raw)
            items.append(item)
            if split_val is not None:
                item_splits[item.item_id] = split_val
    return items, item_splits


def verify_non_test_split_membership(
    items: Sequence[RouteItem],
    *,
    split_source: Path = DEFAULT_SPLIT_SOURCE,
    split_manifest: Path = DEFAULT_SPLIT_MANIFEST,
    split_seed: int = DEFAULT_SPLIT_SEED,
) -> SplitManifest:
    """Enforce Hard Gate 7 via canonical split recomputation and manifest hash verification."""
    if not split_source.exists():
        msg = f"Hard Gate 7 split source not found: {split_source}"
        raise FileNotFoundError(msg)
    if not split_manifest.exists():
        msg = f"Hard Gate 7 split manifest not found: {split_manifest}"
        raise FileNotFoundError(msg)

    expected_manifest = SplitManifest.model_validate_json(
        split_manifest.read_text(encoding="utf-8")
    )
    if expected_manifest.seed != split_seed:
        msg = (
            f"Hard Gate 7 split seed mismatch: manifest has {expected_manifest.seed}, "
            f"requested {split_seed}"
        )
        raise ValueError(msg)

    splits = split_route_items(load_route_items(split_source), seed=split_seed)
    actual_manifest = build_split_manifest(
        splits,
        seed=split_seed,
        dataset_sha256=sha256_file(split_source),
    )
    if (
        expected_manifest.dataset_sha256 is not None
        and actual_manifest.dataset_sha256 != expected_manifest.dataset_sha256
    ):
        msg = "Hard Gate 7 split dataset_sha256 mismatch between split_source and split_manifest"
        raise ValueError(msg)

    for split_name in SPLIT_NAMES:
        expected_hash = expected_manifest.membership_sha256.get(split_name)
        actual_hash = actual_manifest.membership_sha256.get(split_name)
        if actual_hash != expected_hash:
            msg = (
                f"Hard Gate 7 membership_sha256 mismatch for split {split_name!r}: "
                f"expected {expected_hash}, got {actual_hash}"
            )
            raise ValueError(msg)

    allowed_ids = {it.item_id for it in splits.train} | {it.item_id for it in splits.val}
    test_ids = {it.item_id for it in splits.test}

    test_hits = sorted({it.item_id for it in items if it.item_id in test_ids})
    if test_hits:
        preview = ", ".join(test_hits[:10])
        msg = (
            f"Hard Gate 7 violation: {len(test_hits)} item(s) belong to the frozen test split "
            f"(item_ids=[{preview}])"
        )
        raise ValueError(msg)

    unknown_ids = sorted({it.item_id for it in items if it.item_id not in allowed_ids})
    if unknown_ids:
        preview = ", ".join(unknown_ids[:10])
        msg = (
            f"Hard Gate 7 violation: {len(unknown_ids)} item(s) outside train ∪ val "
            f"(item_ids=[{preview}])"
        )
        raise ValueError(msg)

    return actual_manifest


def _lookup_record_optional(
    item: RouteItem,
    tier_name: str,
    repeat_idx: int,
    *,
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    sampling_params: Mapping[str, Any],
    tier_sampling_params: Mapping[str, Mapping[str, Any]],
    key_version: KeyVersion = "v0",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
) -> OutputRecord | None:
    """Look up a single store entry by current config content_hash, returning None if absent."""
    tier_info = tiers.get(tier_name)
    if tier_info is None:
        msg = f"Missing registered tier pricing for {tier_name!r}"
        raise KeyError(msg)
    key = resolve_output_key(
        key_version=key_version,
        item=item,
        tier=tier_info,
        model_revision=tier_info.revision,
        sampling_params=sampling_params,
        repeat_idx=repeat_idx,
        tier_sampling_params=tier_sampling_params.get(tier_name),
        default_body=default_body,
        base_seed=base_seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
    )
    return store.get(key)


def verify_store_overwrite_protection(
    store: ImmutableParquetStore,
    sample_key: str,
) -> bool:
    """Verify `sample_key` passes checksum validation and cannot be overwritten in `store`."""
    record = store.get(sample_key)
    if record is None:
        msg = f"Cannot verify overwrite protection: missing key {sample_key!r} in {store.root_dir}"
        raise KeyError(msg)

    shard = store._record_path(sample_key)
    before_sha = hashlib.sha256(shard.read_bytes()).hexdigest()
    try:
        store.put(record)
    except ImmutableWriteError:
        after_sha = hashlib.sha256(shard.read_bytes()).hexdigest()
        return before_sha == after_sha
    msg = f"Store overwrite guard failed: put() succeeded for existing key {sample_key!r}"
    raise RuntimeError(msg)


def _has_all_override_scores(
    item: RouteItem,
    tier_order: Sequence[str],
    repeat_indices: Sequence[int],
    score_overrides: ScoreOverrides | None,
) -> bool:
    if score_overrides is None:
        return False
    return all(
        (item.item_id, tier_name, rep) in score_overrides
        for tier_name in tier_order
        for rep in repeat_indices
    )


def _validate_non_test_inputs(
    items: Sequence[RouteItem],
    *,
    test_items: Sequence[RouteItem] | None,
    item_splits: Mapping[str, str] | None,
) -> None:
    if test_items is not None:
        ensure_non_test_items(items, test_items)
    if item_splits is not None:
        for item in items:
            split_name = str(item_splits.get(item.item_id, "")).strip().lower()
            if split_name == "test":
                msg = (
                    f"Hard Gate 7 violation: item {item.item_id!r} belongs to the test split "
                    "and cannot be oracle-labeled."
                )
                raise ValueError(msg)


def build_oracle_labels(
    items: Sequence[RouteItem],
    store: ImmutableParquetStore,
    tiers: Mapping[str, TierPricing],
    *,
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    repeat_indices: Sequence[int] = (0, 1, 2),
    tier_order: Sequence[str] = DEFAULT_TIER_ORDER,
    score_overrides: ScoreOverrides | None = None,
    scorer_thresholds: Mapping[str, float] | None = None,
    key_version: KeyVersion = "v1",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
    verify_overwrite_guard: bool = True,
    agent_scoring: AgentScoringMode = "first_step",
    allow_partial: bool = False,
    test_items: Sequence[RouteItem] | None = None,
    item_splits: Mapping[str, str] | None = None,
) -> tuple[list[OracleItemLabel], OracleTableSummary]:
    """Label items from immutable store repeats; emit quality flags and sensitivity variant."""
    _validate_non_test_inputs(items, test_items=test_items, item_splits=item_splits)

    per_tier = tier_sampling_params or {}
    labels: list[OracleItemLabel] = []
    label_counts: Counter[str] = Counter()
    deferred_by_reason: Counter[str] = Counter()
    pkg_counts: dict[str, Counter[str]] = defaultdict(Counter)
    sens_label_counts: Counter[str] = Counter()
    pkg_sens_counts: dict[str, Counter[str]] = defaultdict(Counter)
    tier_cov: dict[str, TierCoverageSummary] = {
        tier_name: TierCoverageSummary() for tier_name in tier_order
    }

    pending_collection_items = 0
    unsolvable_count = 0
    non_monotonic_count = 0
    sens_unsolvable_count = 0
    sens_undetermined_count = 0
    sens_non_monotonic_count = 0
    variant_changed_items = 0
    first_key: str | None = None
    expected_per_tier = len(repeat_indices)

    for item in items:
        thresh = threshold_for_scorer(item.scorer_type, scorer_thresholds)
        records_by_tier: dict[str, list[OutputRecord]] = {}
        hashes_by_tier: dict[str, list[str]] = {}
        flags_by_tier: dict[str, list[RepeatQualityFlags]] = {}
        tier_status: dict[str, TierCollectionStatus] = {}

        for tier_name in tier_order:
            tier_recs: list[OutputRecord] = []
            tier_hashes: list[str] = []
            tier_flags: list[RepeatQualityFlags] = []
            for rep in repeat_indices:
                if allow_partial:
                    rec = _lookup_record_optional(
                        item,
                        tier_name,
                        rep,
                        store=store,
                        tiers=tiers,
                        sampling_params=sampling_params,
                        tier_sampling_params=per_tier,
                        key_version=key_version,
                        default_body=default_body,
                        base_seed=base_seed,
                        request_logprobs=request_logprobs,
                        top_logprobs=top_logprobs,
                    )
                    if rec is None:
                        continue
                else:
                    rec = _lookup_record(
                        item,
                        tier_name,
                        rep,
                        store=store,
                        tiers=tiers,
                        sampling_params=sampling_params,
                        tier_sampling_params=per_tier,
                        key_version=key_version,
                        default_body=default_body,
                        base_seed=base_seed,
                        request_logprobs=request_logprobs,
                        top_logprobs=top_logprobs,
                    )
                if first_key is None:
                    first_key = rec.content_hash
                tier_recs.append(rec)
                tier_hashes.append(rec.content_hash)
                tier_flags.append(compute_quality_flags(rec))

            records_by_tier[tier_name] = tier_recs
            hashes_by_tier[tier_name] = tier_hashes
            flags_by_tier[tier_name] = tier_flags

            cov = tier_cov[tier_name]
            cov.collected_repeats += len(tier_recs)
            cov.expected_repeats += expected_per_tier
            if len(tier_recs) == expected_per_tier:
                tier_status[tier_name] = "complete"
                cov.complete_items += 1
            else:
                tier_status[tier_name] = "pending_collection"
                cov.pending_collection_items += 1

        can_score_auto = item.scorer_type in _AUTO_SCORER_TYPES
        has_overrides = _has_all_override_scores(item, tier_order, repeat_indices, score_overrides)
        all_tiers_complete = all(tier_status[t] == "complete" for t in tier_order)

        rep_scores_by_tier: dict[str, list[float]] = {}
        if can_score_auto or has_overrides:
            for tier_name in tier_order:
                tier_scores: list[float] = []
                for rec in records_by_tier[tier_name]:
                    if (
                        score_overrides is not None
                        and (item.item_id, tier_name, rec.repeat_idx) in score_overrides
                    ):
                        raw_sc = float(score_overrides[(item.item_id, tier_name, rec.repeat_idx)])
                    else:
                        raw_sc = score_item(
                            item,
                            rec.response_text,
                            tool_calls_json=rec.tool_calls_json,
                            agent_scoring=agent_scoring,
                        )
                    tier_scores.append(raw_sc)
                rep_scores_by_tier[tier_name] = tier_scores

        n_valid_by_tier = {
            tier_name: sum(not flag.is_truncated for flag in flags_by_tier[tier_name])
            for tier_name in tier_order
        }

        if not all_tiers_complete:
            reason = (
                _DEFER_REASON_BY_SCORER.get(item.scorer_type, f"{item.scorer_type}_scorer_pending")
                if not can_score_auto and not has_overrides
                else None
            )
            pending_collection_items += 1
            pkg_counts[item.package]["pending_collection"] += 1
            labels.append(
                OracleItemLabel(
                    item_id=item.item_id,
                    package=item.package,
                    scorer_type=item.scorer_type,
                    scorer_version=SCORER_VERSION,
                    agent_scoring=agent_scoring,
                    status="pending_collection",
                    defer_reason=reason,
                    repeat_scores_by_tier=rep_scores_by_tier,
                    content_hashes_by_tier=hashes_by_tier,
                    tier_status_by_tier=tier_status,
                    repeat_flags_by_tier=flags_by_tier,
                    sensitivity_excl_truncated=SensitivityLabelResult(
                        n_valid_repeats_by_tier=n_valid_by_tier
                    ),
                )
            )
            continue

        if not can_score_auto and not has_overrides:
            reason = _DEFER_REASON_BY_SCORER.get(
                item.scorer_type, f"{item.scorer_type}_scorer_pending"
            )
            deferred_by_reason[reason] += 1
            pkg_counts[item.package][f"deferred:{reason}"] += 1
            labels.append(
                OracleItemLabel(
                    item_id=item.item_id,
                    package=item.package,
                    scorer_type=item.scorer_type,
                    scorer_version=SCORER_VERSION,
                    agent_scoring=agent_scoring,
                    status="deferred",
                    defer_reason=reason,
                    content_hashes_by_tier=hashes_by_tier,
                    tier_status_by_tier=tier_status,
                    repeat_flags_by_tier=flags_by_tier,
                    sensitivity_excl_truncated=SensitivityLabelResult(
                        n_valid_repeats_by_tier=n_valid_by_tier
                    ),
                )
            )
            continue

        sufficient: dict[str, bool] = {}
        sens_sufficient: dict[str, bool | None] = {}
        for tier_name in tier_order:
            tier_scores = rep_scores_by_tier[tier_name]
            sufficient[tier_name] = is_sufficient(tier_scores, correct_threshold=thresh)

            valid_scores = [
                sc
                for flag, sc in zip(flags_by_tier[tier_name], tier_scores, strict=True)
                if not flag.is_truncated
            ]
            if not valid_scores:
                sens_sufficient[tier_name] = None
            else:
                sens_sufficient[tier_name] = _is_sufficient_for_valid_repeats(
                    valid_scores, correct_threshold=thresh
                )

        verdict = oracle_label(sufficient, tier_order)
        label_counts[verdict.label] += 1
        pkg_counts[item.package][verdict.label] += 1
        if verdict.label == UNSOLVABLE:
            unsolvable_count += 1
        if verdict.non_monotonic:
            non_monotonic_count += 1

        if any(val is None for val in sens_sufficient.values()):
            sens_label = UNDETERMINED
            sens_non_monotonic: bool | None = None
            sens_undetermined_count += 1
        else:
            sens_verdict = oracle_label(
                {tier_name: bool(val) for tier_name, val in sens_sufficient.items()},
                tier_order,
            )
            sens_label = sens_verdict.label
            sens_non_monotonic = sens_verdict.non_monotonic
            if sens_label == UNSOLVABLE:
                sens_unsolvable_count += 1
            if sens_non_monotonic:
                sens_non_monotonic_count += 1

        sens_label_counts[sens_label] += 1
        pkg_sens_counts[item.package][sens_label] += 1
        if sens_label != verdict.label:
            variant_changed_items += 1

        labels.append(
            OracleItemLabel(
                item_id=item.item_id,
                package=item.package,
                scorer_type=item.scorer_type,
                scorer_version=SCORER_VERSION,
                agent_scoring=agent_scoring,
                status="labeled",
                oracle_label=verdict.label,
                non_monotonic=verdict.non_monotonic,
                sufficient_by_tier=sufficient,
                repeat_scores_by_tier=rep_scores_by_tier,
                content_hashes_by_tier=hashes_by_tier,
                tier_status_by_tier=tier_status,
                repeat_flags_by_tier=flags_by_tier,
                sensitivity_excl_truncated=SensitivityLabelResult(
                    oracle_label=sens_label,
                    non_monotonic=sens_non_monotonic,
                    sufficient_by_tier=sens_sufficient,
                    n_valid_repeats_by_tier=n_valid_by_tier,
                ),
            )
        )

    overwrite_ok = (
        verify_store_overwrite_protection(store, first_key)
        if verify_overwrite_guard and not allow_partial and first_key is not None
        else False
    )

    deferred_items = sum(deferred_by_reason.values())
    labeled_items = len(items) - deferred_items - pending_collection_items
    summary = OracleTableSummary(
        total_items=len(items),
        labeled_items=labeled_items,
        deferred_items=deferred_items,
        pending_collection_items=pending_collection_items,
        unsolvable_count=unsolvable_count,
        non_monotonic_count=non_monotonic_count,
        scorer_version=SCORER_VERSION,
        agent_scoring=agent_scoring,
        allow_partial=allow_partial,
        default_label_variant=DEFAULT_LABEL_VARIANT,
        label_variants=list(LABEL_VARIANTS),
        overwrite_protection_verified=overwrite_ok,
        label_counts=dict(sorted(label_counts.items())),
        deferred_by_reason=dict(sorted(deferred_by_reason.items())),
        per_package_label_counts={
            pkg: dict(sorted(cnt.items())) for pkg, cnt in sorted(pkg_counts.items())
        },
        tier_coverage=tier_cov,
        sensitivity_label_counts=dict(sorted(sens_label_counts.items())),
        sensitivity_unsolvable_count=sens_unsolvable_count,
        sensitivity_undetermined_count=sens_undetermined_count,
        sensitivity_non_monotonic_count=sens_non_monotonic_count,
        variant_changed_items=variant_changed_items,
        per_package_sensitivity_label_counts={
            pkg: dict(sorted(cnt.items())) for pkg, cnt in sorted(pkg_sens_counts.items())
        },
    )
    return labels, summary


def resolve_collection_scorer_version(
    *,
    collection_manifest_paths: Sequence[Path] | None = None,
    runs_dir: Path | None = None,
    data_sha256: str | None = None,
    config_scorer_version: str | None = None,
) -> tuple[str | None, Literal["collection_manifest", "config_fallback"] | None, list[str]]:
    """Resolve collection-time `scorer_version` from collection manifest(s) or config fallback."""
    candidates: list[Path] = []
    explicit = bool(collection_manifest_paths)
    if collection_manifest_paths:
        candidates = list(collection_manifest_paths)
    elif runs_dir is not None and runs_dir.exists():
        candidates = sorted(runs_dir.glob("collect-*/manifest.json"))

    found_versions: list[str] = []
    used_paths: list[str] = []
    for manifest_path in candidates:
        if not manifest_path.exists():
            msg = f"Collection manifest not found: {manifest_path}"
            raise FileNotFoundError(msg)
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(raw, Mapping):
            continue
        if not explicit and data_sha256 is not None and raw.get("data_sha256") != data_sha256:
            continue
        raw_ver = raw.get("scorer_version")
        if isinstance(raw_ver, str) and raw_ver.strip():
            found_versions.append(raw_ver.strip())
            used_paths.append(manifest_path.as_posix())

    if found_versions:
        unique_versions = sorted(set(found_versions))
        if len(unique_versions) > 1:
            logger.warning(
                "Multiple collection scorer versions found across manifests: %s",
                unique_versions,
            )
            return ",".join(unique_versions), "collection_manifest", used_paths
        return unique_versions[0], "collection_manifest", used_paths

    if config_scorer_version is not None and config_scorer_version.strip():
        return config_scorer_version.strip(), "config_fallback", []
    return None, None, []


def build_oracle_manifest(
    labels: Sequence[OracleItemLabel],
    *,
    config_path: Path,
    data_path: Path,
    store_dir: Path,
    agent_scoring: AgentScoringMode,
    collection_scorer_version: str | None,
    collection_scorer_version_source: Literal["collection_manifest", "config_fallback"] | None,
    collection_manifest_paths: Sequence[str],
    allow_partial: bool,
    created_at: datetime | None = None,
    git_commit: str | None = None,
    git_dirty: bool | None = None,
) -> OracleLabelManifest:
    """Construct a provenance manifest for oracle labeling outputs."""
    resolved_ts = created_at or datetime.now(UTC)
    if git_commit is None or git_dirty is None:
        detected_commit, detected_dirty = get_git_state()
        resolved_commit = detected_commit if git_commit is None else git_commit
        resolved_dirty = detected_dirty if git_dirty is None else git_dirty
    else:
        resolved_commit = git_commit
        resolved_dirty = git_dirty

    used_hashes = sorted(
        {
            h
            for row in labels
            for tier_hashes in row.content_hashes_by_tier.values()
            for h in tier_hashes
        }
    )
    return OracleLabelManifest(
        created_at=resolved_ts,
        git_commit=resolved_commit,
        git_dirty=resolved_dirty,
        config_path=config_path.as_posix(),
        config_sha256=sha256_file(config_path),
        data_path=data_path.as_posix(),
        data_sha256=sha256_file(data_path),
        store_path=store_dir.as_posix(),
        scorer_version=SCORER_VERSION,
        agent_scoring=agent_scoring,
        collection_scorer_version=collection_scorer_version,
        collection_scorer_version_source=collection_scorer_version_source,
        collection_manifest_paths=list(collection_manifest_paths),
        default_label_variant=DEFAULT_LABEL_VARIANT,
        label_variants=list(LABEL_VARIANTS),
        allow_partial=allow_partial,
        used_content_hashes_count=len(used_hashes),
        used_content_hashes=used_hashes,
    )


def write_oracle_manifest(manifest: OracleLabelManifest, out_dir: Path) -> Path:
    """Write `oracle_manifest.json` with LF line endings."""
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "oracle_manifest.json"
    with manifest_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(manifest.model_dump_json(indent=2) + "\n")
    return manifest_path


def first_expected_key(
    items: Sequence[RouteItem],
    tiers: Mapping[str, TierPricing],
    *,
    sampling_params: dict[str, Any],
    tier_sampling_params: Mapping[str, dict[str, Any]] | None = None,
    key_version: KeyVersion = "v1",
    default_body: Mapping[str, Any] | None = None,
    base_seed: int = 42,
    request_logprobs: bool = True,
    top_logprobs: int = 5,
    tier_name: str = "small",
) -> str | None:
    """Compute the first expected store key without modifying any store files."""
    if not items or tier_name not in tiers:
        return None
    per_tier = (tier_sampling_params or {}).get(tier_name)
    return resolve_output_key(
        key_version=key_version,
        item=items[0],
        tier=tiers[tier_name],
        model_revision=tiers[tier_name].revision,
        sampling_params=sampling_params,
        tier_sampling_params=per_tier,
        default_body=default_body,
        repeat_idx=0,
        base_seed=base_seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
    )


def render_oracle_summary_markdown(summary: OracleTableSummary) -> str:
    """Render a Turkish summary report of Faz 1.3 oracle labels."""
    lines = [
        "# Faz 1.3 — Oracle Etiketleme Özeti",
        "",
        f"- **Puanlayıcı sürümü:** `{summary.scorer_version}` · "
        f"**Ajan puanlama modu:** `{summary.agent_scoring}`",
        f"- **Varsayılan etiket varyantı:** `{summary.default_label_variant}` · "
        f"**Varyantlar:** `{', '.join(summary.label_variants)}`",
        f"- **Toplam öğe:** `{summary.total_items}`",
        f"- **Etiketlenen:** `{summary.labeled_items}` · **Ertelenen (`ADR-010`):** "
        f"`{summary.deferred_items}` · **Toplama bekleyen (`pending_collection`):** "
        f"`{summary.pending_collection_items}`",
        f"- **Çözülemez (`unsolvable`):** `{summary.unsolvable_count}` · "
        f"**Monoton olmayan:** `{summary.non_monotonic_count}`",
        f"- **Duyarlılık (`sensitivity_excl_truncated`) değişen öğe:** "
        f"`{summary.variant_changed_items}` · **Belirsiz (`undetermined`):** "
        f"`{summary.sensitivity_undetermined_count}`",
        f"- **Üzerine yazma koruması (`ImmutableWriteError`):** "
        f"`{'DOĞRULANDI' if summary.overwrite_protection_verified else 'DOĞRULANMADI'}`",
        "",
        "## Katman Kapsama Durumu",
        "",
        "| Katman | Tam | Toplama Bekleyen | Toplanan Tekrar | Beklenen Tekrar |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for tier_name, cov in summary.tier_coverage.items():
        lines.append(
            f"| `{tier_name}` | {cov.complete_items} | {cov.pending_collection_items} | "
            f"{cov.collected_repeats} | {cov.expected_repeats} |"
        )
    if not summary.tier_coverage:
        lines.append("| _(boş)_ | 0 | 0 | 0 | 0 |")

    lines.extend(
        [
            "",
            "## Etiket Dağılımı (`primary` vs `sensitivity_excl_truncated`)",
            "",
            "| Etiket / Durum | `primary` | `sensitivity_excl_truncated` |",
            "| :--- | ---: | ---: |",
        ]
    )
    all_labels = sorted(set(summary.label_counts) | set(summary.sensitivity_label_counts))
    for label in all_labels:
        p_cnt = summary.label_counts.get(label, 0)
        s_cnt = summary.sensitivity_label_counts.get(label, 0)
        lines.append(f"| `{label}` | {p_cnt} | {s_cnt} |")
    for reason, count in sorted(summary.deferred_by_reason.items()):
        lines.append(f"| `deferred:{reason}` | {count} | {count} |")
    if summary.pending_collection_items:
        lines.append(
            f"| `pending_collection` | {summary.pending_collection_items} | "
            f"{summary.pending_collection_items} |"
        )
    if not all_labels and not summary.deferred_by_reason and not summary.pending_collection_items:
        lines.append("| _(boş)_ | 0 | 0 |")

    lines.extend(
        [
            "",
            "## Paket Bazında Kırılım (`primary`)",
            "",
            "| Paket | Etiketler / Durumlar |",
            "| :--- | :--- |",
        ]
    )
    for pkg, counts in sorted(summary.per_package_label_counts.items()):
        detail = ", ".join(f"`{k}`: {v}" for k, v in sorted(counts.items()))
        lines.append(f"| `{pkg}` | {detail} |")
    lines.append("")
    return "\n".join(lines)


def write_oracle_artifacts(
    labels: Sequence[OracleItemLabel],
    summary: OracleTableSummary,
    out_dir: Path,
    *,
    manifest: OracleLabelManifest | None = None,
) -> tuple[Path, Path, Path]:
    """Write `oracle_labels.jsonl`, `oracle_summary.json`, and `oracle_summary.md` with LF."""
    out_dir.mkdir(parents=True, exist_ok=True)
    labels_path = out_dir / "oracle_labels.jsonl"
    summary_json_path = out_dir / "oracle_summary.json"
    summary_md_path = out_dir / "oracle_summary.md"

    jsonl_body = "".join(row.model_dump_json() + "\n" for row in labels)
    with labels_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(jsonl_body)
    with summary_json_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(summary.model_dump_json(indent=2) + "\n")
    with summary_md_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(render_oracle_summary_markdown(summary))
    if manifest is not None:
        write_oracle_manifest(manifest, out_dir)
    return labels_path, summary_json_path, summary_md_path
