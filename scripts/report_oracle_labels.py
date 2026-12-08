"""Read-only reporting CLI over `oracle_labels.jsonl` (Kart R/R2 tables a–f)."""

from __future__ import annotations

import argparse
import json
import logging
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.sim.oracle_pipeline import OracleItemLabel, OracleTableSummary

logger = logging.getLogger(__name__)

ALL_SECTIONS: tuple[str, ...] = ("a", "b", "c", "d", "e", "f")
_AUTO_SCORER_TYPES: frozenset[str] = frozenset({"numeric", "label", "em_f1", "state_match"})


def parse_sections(raw: str) -> tuple[str, ...]:
    """Parse and validate comma-separated section selector (`a,b,c,d,e,f`)."""
    parts = [part.strip().lower() for part in raw.split(",") if part.strip()]
    if not parts:
        msg = "At least one section must be selected from a, b, c, d."
        raise ValueError(msg)
    invalid = [part for part in parts if part not in ALL_SECTIONS]
    if invalid:
        msg = f"Unsupported section(s) {invalid!r}; expected subset of {ALL_SECTIONS!r}."
        raise ValueError(msg)
    seen: list[str] = []
    for part in parts:
        if part not in seen:
            seen.append(part)
    return tuple(seen)


def load_oracle_labels(labels_path: Path) -> list[OracleItemLabel]:
    """Load `OracleItemLabel` rows from `oracle_labels.jsonl` in read-only mode."""
    if not labels_path.exists():
        msg = f"Oracle labels file not found: {labels_path}"
        raise FileNotFoundError(msg)
    labels: list[OracleItemLabel] = []
    with labels_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped:
                labels.append(OracleItemLabel.model_validate_json(stripped))
    return labels


def _ordered_tiers(labels: Sequence[OracleItemLabel]) -> list[str]:
    present: set[str] = set()
    for row in labels:
        present.update(row.repeat_flags_by_tier.keys())
        present.update(row.tier_status_by_tier.keys())
        present.update(row.content_hashes_by_tier.keys())
    ordered = [tier for tier in DEFAULT_TIER_ORDER if tier in present]
    extras = sorted(present - set(ordered))
    return ordered + extras


def compute_quality_flags_table(labels: Sequence[OracleItemLabel]) -> list[dict[str, Any]]:
    """Compute table (a): tier × package counts for n, length, empty, length∧empty."""
    tiers = _ordered_tiers(labels)
    packages = sorted({row.package for row in labels})
    counts: dict[tuple[str, str], dict[str, int]] = {}
    for tier in tiers:
        for pkg in packages:
            counts[(tier, pkg)] = {
                "n": 0,
                "length": 0,
                "empty": 0,
                "length_and_empty": 0,
            }

    for row in labels:
        for tier in tiers:
            flags = row.repeat_flags_by_tier.get(tier, [])
            cell = counts[(tier, row.package)]
            for flag in flags:
                cell["n"] += 1
                if flag.is_truncated:
                    cell["length"] += 1
                if flag.is_empty:
                    cell["empty"] += 1
                if flag.is_truncated and flag.is_empty:
                    cell["length_and_empty"] += 1

    rows: list[dict[str, Any]] = []
    for tier in tiers:
        for pkg in packages:
            cell = counts[(tier, pkg)]
            rows.append({"tier": tier, "package": pkg, **cell})
    return rows


def _effective_variant_labels(row: OracleItemLabel) -> tuple[str, str]:
    if row.status == "labeled":
        p_lbl = row.oracle_label or "unknown"
        s_lbl = (
            row.sensitivity_excl_truncated.oracle_label
            if row.sensitivity_excl_truncated is not None
            else None
        ) or "unknown"
        return p_lbl, s_lbl
    if row.status == "deferred":
        lbl = f"deferred:{row.defer_reason or 'pending'}"
        return lbl, lbl
    return "pending_collection", "pending_collection"


def compute_variants_summary(labels: Sequence[OracleItemLabel]) -> dict[str, Any]:
    """Compute table (b): primary vs sensitivity_excl_truncated counts and item-level shifts."""
    primary_counts: Counter[str] = Counter()
    sensitivity_counts: Counter[str] = Counter()
    transitions: Counter[tuple[str, str]] = Counter()
    changed_items = 0

    for row in labels:
        p_lbl, s_lbl = _effective_variant_labels(row)
        primary_counts[p_lbl] += 1
        sensitivity_counts[s_lbl] += 1
        if row.status == "labeled" and p_lbl != s_lbl:
            changed_items += 1
            transitions[(p_lbl, s_lbl)] += 1

    return {
        "total_items": len(labels),
        "primary_counts": dict(sorted(primary_counts.items())),
        "sensitivity_counts": dict(sorted(sensitivity_counts.items())),
        "changed_items_count": changed_items,
        "transitions": [
            {"primary": p, "sensitivity_excl_truncated": s, "count": cnt}
            for (p, s), cnt in sorted(transitions.items())
        ],
    }


def compute_small_fingerprint_table(labels: Sequence[OracleItemLabel]) -> list[dict[str, Any]]:
    """Compute table (c): small `upstream_fingerprint` × package n and mean auto score."""
    grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
    deferred_counts: Counter[tuple[str, str]] = Counter()

    for row in labels:
        small_flags = row.repeat_flags_by_tier.get("small", [])
        small_scores = row.repeat_scores_by_tier.get("small", [])
        if small_scores and len(small_scores) == len(small_flags):
            for flag, sc in zip(small_flags, small_scores, strict=True):
                fp = flag.upstream_fingerprint or "(none)"
                grouped[(fp, row.package)].append(sc)
        else:
            for flag in small_flags:
                fp = flag.upstream_fingerprint or "(none)"
                deferred_counts[(fp, row.package)] += 1

    keys = sorted(set(grouped.keys()) | set(deferred_counts.keys()))
    rows: list[dict[str, Any]] = []
    for fp, pkg in keys:
        scores = grouped.get((fp, pkg))
        if scores:
            rows.append(
                {
                    "upstream_fingerprint": fp,
                    "package": pkg,
                    "n": len(scores),
                    "mean_score": round(sum(scores) / len(scores), 4),
                    "status": "auto_scored",
                }
            )
        else:
            rows.append(
                {
                    "upstream_fingerprint": fp,
                    "package": pkg,
                    "n": deferred_counts[(fp, pkg)],
                    "mean_score": None,
                    "status": "deferred",
                }
            )
    return rows


def compute_tier_coverage_table(
    labels: Sequence[OracleItemLabel],
    summary: OracleTableSummary | None = None,
) -> list[dict[str, Any]]:
    """Compute table (d): per-tier complete vs pending_collection item and repeat counts."""
    tiers = _ordered_tiers(labels)
    rows: list[dict[str, Any]] = []
    for tier in tiers:
        complete_items = 0
        pending_items = 0
        collected_repeats = 0
        for row in labels:
            collected_repeats += len(row.repeat_flags_by_tier.get(tier, []))
            status = row.tier_status_by_tier.get(tier)
            if status == "complete":
                complete_items += 1
            elif status == "pending_collection":
                pending_items += 1
        expected_repeats = (
            summary.tier_coverage[tier].expected_repeats
            if summary is not None and tier in summary.tier_coverage
            else len(labels) * 3
        )
        rows.append(
            {
                "tier": tier,
                "complete_items": complete_items,
                "pending_collection_items": pending_items,
                "total_items": len(labels),
                "collected_repeats": collected_repeats,
                "expected_repeats": expected_repeats,
            }
        )
    return rows


def compute_valid_repeats_table(labels: Sequence[OracleItemLabel]) -> list[dict[str, Any]]:
    """Compute table (e): tier × n_valid_repeats (3/2/1/0) item counts without label verdicts."""
    tiers = _ordered_tiers(labels)
    rows: list[dict[str, Any]] = []
    for tier in tiers:
        counts: Counter[int] = Counter()
        complete_items = 0
        pending_items = 0
        for row in labels:
            status = row.tier_status_by_tier.get(tier)
            if status == "pending_collection":
                pending_items += 1
                continue
            complete_items += 1
            if (
                row.sensitivity_excl_truncated is not None
                and tier in row.sensitivity_excl_truncated.n_valid_repeats_by_tier
            ):
                n_valid = row.sensitivity_excl_truncated.n_valid_repeats_by_tier[tier]
            else:
                n_valid = sum(
                    not flag.is_truncated for flag in row.repeat_flags_by_tier.get(tier, [])
                )
            counts[n_valid] += 1
        rows.append(
            {
                "tier": tier,
                "complete_items": complete_items,
                "pending_collection_items": pending_items,
                "n_valid_3": counts[3],
                "n_valid_2": counts[2],
                "n_valid_1": counts[1],
                "n_valid_0": counts[0],
            }
        )
    return rows


def compute_truncated_non_empty_auto_table(
    labels: Sequence[OracleItemLabel],
) -> list[dict[str, Any]]:
    """Compute table (f): auto-scored packages tier × package counts for `length ∧ ¬empty`."""
    auto_labels = [row for row in labels if row.scorer_type in _AUTO_SCORER_TYPES]
    tiers = _ordered_tiers(auto_labels)
    packages = sorted({row.package for row in auto_labels})
    counts: dict[tuple[str, str], dict[str, int]] = {
        (tier, pkg): {"n": 0, "truncated_non_empty": 0} for tier in tiers for pkg in packages
    }
    for row in auto_labels:
        for tier in tiers:
            cell = counts[(tier, row.package)]
            for flag in row.repeat_flags_by_tier.get(tier, []):
                cell["n"] += 1
                if flag.is_truncated and not flag.is_empty:
                    cell["truncated_non_empty"] += 1

    return [
        {"tier": tier, "package": pkg, **counts[(tier, pkg)]} for tier in tiers for pkg in packages
    ]


def build_oracle_report(
    labels: Sequence[OracleItemLabel],
    *,
    sections: Sequence[str] = ALL_SECTIONS,
    summary: OracleTableSummary | None = None,
) -> dict[str, Any]:
    """Assemble selected report sections `(a, b, c, d, e, f)` into a JSON-serializable dict."""
    report: dict[str, Any] = {
        "total_items": len(labels),
        "sections": list(sections),
    }
    if "a" in sections:
        report["quality_flags"] = compute_quality_flags_table(labels)
    if "b" in sections:
        report["variants"] = compute_variants_summary(labels)
    if "c" in sections:
        report["small_fingerprint_scores"] = compute_small_fingerprint_table(labels)
    if "d" in sections:
        report["tier_coverage"] = compute_tier_coverage_table(labels, summary=summary)
    if "e" in sections:
        report["valid_repeats_distribution"] = compute_valid_repeats_table(labels)
    if "f" in sections:
        report["truncated_non_empty_auto"] = compute_truncated_non_empty_auto_table(labels)
    return report


def render_oracle_report_markdown(report: Mapping[str, Any]) -> str:
    """Render selected report sections in Turkish Markdown."""
    sections = set(report.get("sections", ()))
    lines: list[str] = [
        "# Oracle Etiketleme Raporu",
        "",
        f"- **Toplam öğe:** `{report.get('total_items', 0)}`",
        f"- **Raporlanan bölümler:** `{', '.join(report.get('sections', []))}`",
        "",
    ]

    if "a" in sections:
        lines.extend(
            [
                "## (a) Katman × Paket Kalite Bayrakları (`n | length | boş | length∧boş`)",
                "",
                "| Katman | Paket | `n` | `length` | `boş` | `length∧boş` |",
                "| :--- | :--- | ---: | ---: | ---: | ---: |",
            ]
        )
        tier_totals: dict[str, dict[str, int]] = defaultdict(
            lambda: {"n": 0, "length": 0, "empty": 0, "length_and_empty": 0}
        )
        for row in report.get("quality_flags", []):
            lines.append(
                f"| `{row['tier']}` | `{row['package']}` | {row['n']} | "
                f"{row['length']} | {row['empty']} | {row['length_and_empty']} |"
            )
            tot = tier_totals[str(row["tier"])]
            tot["n"] += int(row["n"])
            tot["length"] += int(row["length"])
            tot["empty"] += int(row["empty"])
            tot["length_and_empty"] += int(row["length_and_empty"])
        for tier, tot in tier_totals.items():
            lines.append(
                f"| **`{tier}` toplam** | _(tümü)_ | **{tot['n']}** | "
                f"**{tot['length']}** | **{tot['empty']}** | **{tot['length_and_empty']}** |"
            )
        lines.append("")

    if "b" in sections:
        variants = report.get("variants", {})
        p_counts: Mapping[str, int] = variants.get("primary_counts", {})
        s_counts: Mapping[str, int] = variants.get("sensitivity_counts", {})
        all_labels = sorted(set(p_counts) | set(s_counts))
        lines.extend(
            [
                "## (b) `primary` vs `sensitivity_excl_truncated` Etiket Dağılımı",
                "",
                f"- **Varyantlar arası etiketi değişen öğe sayısı:** "
                f"`{variants.get('changed_items_count', 0)}`",
                "",
                "| Etiket / Durum | `primary` | `sensitivity_excl_truncated` |",
                "| :--- | ---: | ---: |",
            ]
        )
        for lbl in all_labels:
            lines.append(f"| `{lbl}` | {p_counts.get(lbl, 0)} | {s_counts.get(lbl, 0)} |")
        transitions = variants.get("transitions", [])
        if transitions:
            lines.extend(
                [
                    "",
                    "| Geçiş (`primary` → `sensitivity_excl_truncated`) | Öğe Sayısı |",
                    "| :--- | ---: |",
                ]
            )
            for tr in transitions:
                lines.append(
                    f"| `{tr['primary']}` → `{tr['sensitivity_excl_truncated']}` | {tr['count']} |"
                )
        lines.append("")

    if "c" in sections:
        lines.extend(
            [
                "## (c) `small` Katmanı `upstream_fingerprint × Paket` Özeti",
                "",
                "| `upstream_fingerprint` | Paket | `n` | Ortalama Skor | Durum |",
                "| :--- | :--- | ---: | ---: | :--- |",
            ]
        )
        for row in report.get("small_fingerprint_scores", []):
            score_str = f"{row['mean_score']:.2f}" if row["mean_score"] is not None else "deferred"
            lines.append(
                f"| `{row['upstream_fingerprint']}` | `{row['package']}` | {row['n']} | "
                f"{score_str} | `{row['status']}` |"
            )
        lines.append("")

    if "d" in sections:
        lines.extend(
            [
                "## (d) Katman Başına Kapsama Durumu",
                "",
                "| Katman | Tam (`complete`) | Toplama Bekleyen (`pending_collection`) | "
                "Toplam Öğe | Toplanan Tekrar | Beklenen Tekrar |",
                "| :--- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in report.get("tier_coverage", []):
            lines.append(
                f"| `{row['tier']}` | {row['complete_items']} | "
                f"{row['pending_collection_items']} | {row['total_items']} | "
                f"{row['collected_repeats']} | {row['expected_repeats']} |"
            )
        lines.append("")

    if "e" in sections:
        lines.extend(
            [
                "## (e) Katman × Geçerli Tekrar Sayısı (`n_valid_repeats`: 3 / 2 / 1 / 0)",
                "",
                "| Katman | `3` | `2` | `1` | `0` | Tam (`complete`) | Toplama Bekleyen |",
                "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in report.get("valid_repeats_distribution", []):
            lines.append(
                f"| `{row['tier']}` | {row['n_valid_3']} | {row['n_valid_2']} | "
                f"{row['n_valid_1']} | {row['n_valid_0']} | {row['complete_items']} | "
                f"{row['pending_collection_items']} |"
            )
        lines.append("")

    if "f" in sections:
        lines.extend(
            [
                "## (f) Otomatik Puanlanan Paketlerde Kesilmiş Ama Boş Olmayan Kayıtlar "
                "(`length ∧ ¬boş`)",
                "",
                "| Katman | Paket | `n` | `length ∧ ¬boş` |",
                "| :--- | :--- | ---: | ---: |",
            ]
        )
        f_totals: dict[str, dict[str, int]] = defaultdict(
            lambda: {"n": 0, "truncated_non_empty": 0}
        )
        for row in report.get("truncated_non_empty_auto", []):
            lines.append(
                f"| `{row['tier']}` | `{row['package']}` | {row['n']} | "
                f"{row['truncated_non_empty']} |"
            )
            ftot = f_totals[str(row["tier"])]
            ftot["n"] += int(row["n"])
            ftot["truncated_non_empty"] += int(row["truncated_non_empty"])
        for tier, ftot in f_totals.items():
            lines.append(
                f"| **`{tier}` toplam** | _(otomatik paketler)_ | **{ftot['n']}** | "
                f"**{ftot['truncated_non_empty']}** |"
            )
        lines.append("")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for read-only oracle label reporting."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--labels-dir",
        type=Path,
        required=True,
        help="Directory containing `oracle_labels.jsonl` (and optional `oracle_summary.json`).",
    )
    parser.add_argument(
        "--sections",
        type=str,
        default="a,b,c,d,e,f",
        help="Comma-separated report sections to emit (subset of a,b,c,d,e,f).",
    )
    parser.add_argument(
        "--out-md",
        type=Path,
        default=None,
        help="Optional output Markdown report path (written with LF).",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output JSON report path (written with LF).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Generate read-only oracle label tables `(a)`–`(d)` from `oracle_labels.jsonl`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    try:
        sections = parse_sections(args.sections)
        labels = load_oracle_labels(args.labels_dir / "oracle_labels.jsonl")
    except (FileNotFoundError, ValueError) as exc:
        logger.error("Failed to generate oracle report: %s", exc)
        return 1

    summary_path = args.labels_dir / "oracle_summary.json"
    summary: OracleTableSummary | None = None
    if summary_path.exists():
        summary = OracleTableSummary.model_validate_json(summary_path.read_text(encoding="utf-8"))

    report = build_oracle_report(labels, sections=sections, summary=summary)
    markdown = render_oracle_report_markdown(report)

    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        with args.out_md.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(markdown)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        with args.out_json.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    if args.out_md is None and args.out_json is None:
        logger.info("\n%s", markdown)
    else:
        logger.info(
            "Oracle report generated (sections=%s) -> md=%s json=%s",
            ",".join(sections),
            args.out_md,
            args.out_json,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
