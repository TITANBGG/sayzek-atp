"""Faz 1.3 oracle labeling pipeline over the immutable Parquet store (PREREG §2)."""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.scoring import SCORER_VERSION, AgentScoringMode
from sayzek.scoring.oracle import (
    UNSOLVABLE,
    is_sufficient,
    oracle_label,
    threshold_for_scorer,
)
from sayzek.sim.b0_b1 import RouteItem, TierPricing, resolve_output_key, score_item
from sayzek.sim.baselines import ScoreOverrides, _lookup_record
from sayzek.store import ImmutableParquetStore, ImmutableWriteError, KeyVersion, OutputRecord

_AUTO_SCORER_TYPES: frozenset[str] = frozenset({"numeric", "label", "em_f1", "state_match"})
_DEFER_REASON_BY_SCORER: Mapping[str, str] = {
    "rubric": "rubric_scorer_pending",
}


class OracleItemLabel(BaseModel):
    """Per-item Faz 1.3 oracle labeling verdict across 3 tiers × 3 repeats."""

    item_id: str
    package: str
    scorer_type: str
    scorer_version: str = SCORER_VERSION
    agent_scoring: AgentScoringMode = "first_step"
    status: Literal["labeled", "deferred"]
    oracle_label: str | None = None
    non_monotonic: bool | None = None
    defer_reason: str | None = None
    sufficient_by_tier: dict[str, bool] = Field(default_factory=dict)
    repeat_scores_by_tier: dict[str, list[float]] = Field(default_factory=dict)
    content_hashes_by_tier: dict[str, list[str]] = Field(default_factory=dict)


class OracleTableSummary(BaseModel):
    """Aggregate Faz 1.3 oracle labeling metrics and overwrite-guard status."""

    total_items: int = 0
    labeled_items: int = 0
    deferred_items: int = 0
    unsolvable_count: int = 0
    non_monotonic_count: int = 0
    scorer_version: str = SCORER_VERSION
    agent_scoring: AgentScoringMode = "first_step"
    overwrite_protection_verified: bool = False
    label_counts: dict[str, int] = Field(default_factory=dict)
    deferred_by_reason: dict[str, int] = Field(default_factory=dict)
    per_package_label_counts: dict[str, dict[str, int]] = Field(default_factory=dict)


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
) -> tuple[list[OracleItemLabel], OracleTableSummary]:
    """Label items from immutable store repeats; defer pending scorers cleanly."""
    per_tier = tier_sampling_params or {}
    labels: list[OracleItemLabel] = []
    label_counts: Counter[str] = Counter()
    deferred_by_reason: Counter[str] = Counter()
    pkg_counts: dict[str, Counter[str]] = defaultdict(Counter)
    unsolvable_count = 0
    non_monotonic_count = 0
    first_key: str | None = None

    for item in items:
        thresh = threshold_for_scorer(item.scorer_type, scorer_thresholds)
        records_by_tier: dict[str, list[OutputRecord]] = {}
        hashes_by_tier: dict[str, list[str]] = {}
        for tier_name in tier_order:
            tier_recs: list[OutputRecord] = []
            tier_hashes: list[str] = []
            for rep in repeat_indices:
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
            records_by_tier[tier_name] = tier_recs
            hashes_by_tier[tier_name] = tier_hashes

        can_score_auto = item.scorer_type in _AUTO_SCORER_TYPES
        has_overrides = _has_all_override_scores(item, tier_order, repeat_indices, score_overrides)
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
                )
            )
            continue

        rep_scores_by_tier: dict[str, list[float]] = {}
        sufficient: dict[str, bool] = {}
        for tier_name in tier_order:
            tier_scores: list[float] = []
            for rep, rec in zip(repeat_indices, records_by_tier[tier_name], strict=True):
                if (
                    score_overrides is not None
                    and (item.item_id, tier_name, rep) in score_overrides
                ):
                    sc = float(score_overrides[(item.item_id, tier_name, rep)])
                else:
                    sc = score_item(
                        item,
                        rec.response_text,
                        tool_calls_json=rec.tool_calls_json,
                        agent_scoring=agent_scoring,
                    )
                tier_scores.append(sc)
            rep_scores_by_tier[tier_name] = tier_scores
            sufficient[tier_name] = is_sufficient(tier_scores, correct_threshold=thresh)

        verdict = oracle_label(sufficient, tier_order)
        label_counts[verdict.label] += 1
        pkg_counts[item.package][verdict.label] += 1
        if verdict.label == UNSOLVABLE:
            unsolvable_count += 1
        if verdict.non_monotonic:
            non_monotonic_count += 1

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
            )
        )

    overwrite_ok = (
        verify_store_overwrite_protection(store, first_key)
        if verify_overwrite_guard and first_key is not None
        else False
    )

    labeled_items = len(items) - sum(deferred_by_reason.values())
    summary = OracleTableSummary(
        total_items=len(items),
        labeled_items=labeled_items,
        deferred_items=sum(deferred_by_reason.values()),
        unsolvable_count=unsolvable_count,
        non_monotonic_count=non_monotonic_count,
        scorer_version=SCORER_VERSION,
        agent_scoring=agent_scoring,
        overwrite_protection_verified=overwrite_ok,
        label_counts=dict(sorted(label_counts.items())),
        deferred_by_reason=dict(sorted(deferred_by_reason.items())),
        per_package_label_counts={
            pkg: dict(sorted(cnt.items())) for pkg, cnt in sorted(pkg_counts.items())
        },
    )
    return labels, summary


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
        f"- **Toplam öğe:** `{summary.total_items}`",
        f"- **Etiketlenen:** `{summary.labeled_items}` · **Ertelenen (`ADR-010`):** "
        f"`{summary.deferred_items}`",
        f"- **Çözülemez (`unsolvable`):** `{summary.unsolvable_count}` · "
        f"**Monoton olmayan:** `{summary.non_monotonic_count}`",
        f"- **Üzerine yazma koruması (`ImmutableWriteError`):** "
        f"`{'DOĞRULANDI' if summary.overwrite_protection_verified else 'DOĞRULANMADI'}`",
        "",
        "## Etiket Dağılımı",
        "",
        "| Etiket / Durum | Sayı |",
        "| :--- | ---: |",
    ]
    for label, count in sorted(summary.label_counts.items()):
        lines.append(f"| `{label}` | {count} |")
    for reason, count in sorted(summary.deferred_by_reason.items()):
        lines.append(f"| `deferred:{reason}` | {count} |")
    if not summary.label_counts and not summary.deferred_by_reason:
        lines.append("| _(boş)_ | 0 |")

    lines.extend(
        [
            "",
            "## Paket Bazında Kırılım",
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
    return labels_path, summary_json_path, summary_md_path
