"""CLI for T03 50/10/40 group-aware splitting and automated leakage auditing."""

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path

from sayzek.sim import (
    RouteItem,
    SplitDataset,
    audit_splits,
    load_route_items,
    render_audit_markdown,
    split_route_items,
)

logger = logging.getLogger(__name__)


def _write_jsonl(path: Path, items: Sequence[RouteItem]) -> None:
    content = "".join(item.model_dump_json() + "\n" for item in items)
    path.write_text(content, encoding="utf-8")


def _load_split_if_exists(path: Path) -> list[RouteItem]:
    if not path.exists():
        return []
    return load_route_items(path)


def main(argv: Sequence[str] | None = None) -> int:
    """Split a JSONL dataset or audit an existing split directory; exit 1 on any leakage."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="T03 50/10/40 splitter and leakage auditor.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--split-input",
        type=Path,
        help="Input RouteItem JSONL file to split into train/val/test.",
    )
    mode.add_argument(
        "--audit-dir",
        type=Path,
        help="Directory containing existing train.jsonl, val.jsonl, and test.jsonl.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for splits and/or audit reports.",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--char-threshold", type=float, default=0.85)
    parser.add_argument("--mode", choices=["strict", "pilot"], default="strict")
    parser.add_argument("--min-components", type=int, default=25)
    parser.add_argument("--max-component-share", type=float, default=0.08)
    parser.add_argument("--max-ratio-deviation", type=float, default=0.03)
    args = parser.parse_args(argv)

    if args.split_input is not None:
        out_dir = args.out_dir or (args.split_input.parent / "splits")
        out_dir.mkdir(parents=True, exist_ok=True)
        items = load_route_items(args.split_input)
        splits = split_route_items(items, seed=args.seed)
        _write_jsonl(out_dir / "train.jsonl", splits.train)
        _write_jsonl(out_dir / "val.jsonl", splits.val)
        _write_jsonl(out_dir / "test.jsonl", splits.test)
    else:
        audit_dir: Path = args.audit_dir
        out_dir = args.out_dir or audit_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        splits = SplitDataset(
            train=_load_split_if_exists(audit_dir / "train.jsonl"),
            val=_load_split_if_exists(audit_dir / "val.jsonl"),
            test=_load_split_if_exists(audit_dir / "test.jsonl"),
        )

    report = audit_splits(
        splits,
        mode=args.mode,
        min_components_per_package=args.min_components,
        max_component_share=args.max_component_share,
        max_ratio_deviation=args.max_ratio_deviation,
        char_ngram_threshold=args.char_threshold,
    )
    (out_dir / "split_audit_report.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "split_audit_report.md").write_text(render_audit_markdown(report), encoding="utf-8")

    logger.info(
        "T03 split audit mode=%s passed=%s counts=%s violations=%d warnings=%d",
        report.mode,
        report.passed,
        report.counts,
        len(report.balance_violations),
        len(report.warnings),
    )
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
