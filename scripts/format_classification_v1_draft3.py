"""Deterministically convert classification `Seçenekler:` lines to numbered lists (v1_draft3)."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sayzek.sim import split_route_items
from sayzek.sim.b0_b1 import load_route_items
from sayzek.sim.splits import SplitManifest, build_split_manifest

logger = logging.getLogger(__name__)

_OPTION_PREFIX = "Seçenekler:"
_NUMBERED_ITEM_RE = re.compile(r"(?:^|\s{2,})(\d+)\)\s+")


def parse_classification_options(secenekler_line: str) -> list[str]:
    """Parse a comma + trailing `veya` `Seçenekler:` line into ordered option labels."""
    if not secenekler_line.startswith(_OPTION_PREFIX):
        msg = f"Expected line starting with {_OPTION_PREFIX!r}, got {secenekler_line!r}"
        raise ValueError(msg)
    body = secenekler_line[len(_OPTION_PREFIX) :].strip()
    if body.endswith("."):
        body = body[:-1].strip()
    if not body:
        msg = "Empty Seçenekler line"
        raise ValueError(msg)

    comma_parts = [part.strip() for part in body.split(",")]
    if any(not part for part in comma_parts):
        msg = f"Malformed comma-separated options in {secenekler_line!r}"
        raise ValueError(msg)
    if any(" veya " in part for part in comma_parts[:-1]):
        msg = f"Unexpected non-final ' veya ' delimiter in {secenekler_line!r}"
        raise ValueError(msg)

    options = list(comma_parts[:-1])
    last = comma_parts[-1]
    if " veya " in last:
        veya_parts = [part.strip() for part in last.split(" veya ")]
        if len(veya_parts) != 2 or any(not part for part in veya_parts):
            msg = f"Ambiguous trailing ' veya ' clause in {secenekler_line!r}"
            raise ValueError(msg)
        options.extend(veya_parts)
    else:
        options.append(last)
    return options


def parse_numbered_options(secenekler_line: str) -> list[str]:
    """Parse a numbered `Seçenekler: 1) ...  2) ...` line back into ordered labels."""
    if not secenekler_line.startswith(_OPTION_PREFIX):
        msg = f"Expected line starting with {_OPTION_PREFIX!r}, got {secenekler_line!r}"
        raise ValueError(msg)
    body = secenekler_line[len(_OPTION_PREFIX) :].strip()
    matches = list(_NUMBERED_ITEM_RE.finditer(body))
    if not matches:
        msg = f"No numbered options found in {secenekler_line!r}"
        raise ValueError(msg)
    labels: list[str] = []
    for idx, match in enumerate(matches):
        if int(match.group(1)) != idx + 1:
            msg = f"Non-sequential option index {match.group(1)} in {secenekler_line!r}"
            raise ValueError(msg)
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        label = body[start:end].strip()
        if not label:
            msg = f"Empty option label at index {idx + 1} in {secenekler_line!r}"
            raise ValueError(msg)
        labels.append(label)
    return labels


def format_classification_prompt(prompt: str, gold_answer: str) -> tuple[str, list[str]]:
    """Rewrite only the `Seçenekler:` line in `prompt` as `1) ...  2) ...` and check gold."""
    lines = prompt.splitlines()
    sec_indices = [idx for idx, line in enumerate(lines) if line.startswith(_OPTION_PREFIX)]
    if len(sec_indices) != 1:
        msg = f"Expected exactly 1 {_OPTION_PREFIX!r} line in prompt, found {len(sec_indices)}"
        raise ValueError(msg)

    sec_idx = sec_indices[0]
    options = parse_classification_options(lines[sec_idx])
    if gold_answer not in options:
        msg = f"gold_answer {gold_answer!r} missing verbatim from parsed options {options!r}"
        raise ValueError(msg)

    numbered = "  ".join(f"{idx}) {opt}" for idx, opt in enumerate(options, start=1))
    updated_lines = list(lines)
    updated_lines[sec_idx] = f"{_OPTION_PREFIX} {numbered}"
    return "\n".join(updated_lines), options


def transform_dataset_to_v1_draft3(src_path: Path, dst_path: Path) -> dict[str, Any]:
    """Create `dst_path` from `src_path`, formatting only `classification` `Seçenekler:` lines."""
    if src_path.resolve() == dst_path.resolve():
        msg = f"Refusing in-place overwrite of archived dataset {src_path}"
        raise ValueError(msg)

    raw_lines = src_path.read_text(encoding="utf-8").splitlines()
    out_lines: list[str] = []
    cls_transformed = 0
    non_cls_preserved = 0

    for line in raw_lines:
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("package") != "classification":
            out_lines.append(line)
            non_cls_preserved += 1
            continue

        new_prompt, _ = format_classification_prompt(
            str(record["prompt"]),
            str(record["gold_answer"]),
        )
        record["prompt"] = new_prompt
        out_lines.append(json.dumps(record, ensure_ascii=False))
        cls_transformed += 1

    payload = ("\n".join(out_lines) + "\n").encode("utf-8")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    return {
        "src_path": src_path.as_posix(),
        "dst_path": dst_path.as_posix(),
        "total_items": cls_transformed + non_cls_preserved,
        "classification_transformed": cls_transformed,
        "non_classification_preserved": non_cls_preserved,
        "sha256": digest,
    }


def build_train_val_subset_and_manifest(
    dataset_path: Path,
    train_val_out: Path,
    manifest_out: Path,
    *,
    reference_manifest_path: Path,
    seed: int = 42,
) -> dict[str, Any]:
    """Verify split identity against reference manifest and write train+val JSONL/manifest."""
    items = load_route_items(dataset_path)
    splits = split_route_items(items, seed=seed)
    dataset_sha256 = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    manifest = build_split_manifest(splits, seed=seed, dataset_sha256=dataset_sha256)
    ref_manifest = SplitManifest.model_validate(
        json.loads(reference_manifest_path.read_text(encoding="utf-8"))
    )
    if manifest.counts != ref_manifest.counts:
        msg = f"Split counts changed: {manifest.counts} != {ref_manifest.counts}"
        raise ValueError(msg)
    if manifest.membership_sha256 != ref_manifest.membership_sha256:
        msg = (
            "Split membership_sha256 changed: "
            f"{manifest.membership_sha256} != {ref_manifest.membership_sha256}"
        )
        raise ValueError(msg)

    manifest_out.parent.mkdir(parents=True, exist_ok=True)
    manifest_out.write_bytes((manifest.model_dump_json(indent=2) + "\n").encode("utf-8"))

    train_val_items = sorted([*splits.train, *splits.val], key=lambda it: it.item_id)
    tv_payload = "".join(it.model_dump_json() + "\n" for it in train_val_items).encode("utf-8")
    train_val_out.parent.mkdir(parents=True, exist_ok=True)
    train_val_out.write_bytes(tv_payload)
    tv_sha256 = hashlib.sha256(tv_payload).hexdigest()
    return {
        "dataset_sha256": dataset_sha256,
        "train_val_count": len(train_val_items),
        "train_val_sha256": tv_sha256,
        "counts": dict(manifest.counts),
        "membership_sha256": dict(manifest.membership_sha256),
    }


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for `v1_draft3` classification formatting."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, default=Path("data/routebench/v1_draft2.jsonl"))
    parser.add_argument("--dst", type=Path, default=Path("data/routebench/v1_draft3.jsonl"))
    parser.add_argument(
        "--train-val-out",
        type=Path,
        default=Path("data/routebench/train_val_1768_v1_draft3.jsonl"),
    )
    parser.add_argument(
        "--manifest-out",
        type=Path,
        default=Path("data/routebench/split_manifest_v1_draft3.json"),
    )
    parser.add_argument(
        "--ref-manifest",
        type=Path,
        default=Path("data/routebench/split_manifest_v1_draft2.json"),
    )
    parser.add_argument("--seed", type=int, default=42)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Generate `v1_draft3.jsonl`, `train_val_1768_v1_draft3.jsonl`, and split manifest."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    tx_info = transform_dataset_to_v1_draft3(args.src, args.dst)
    split_info = build_train_val_subset_and_manifest(
        args.dst,
        args.train_val_out,
        args.manifest_out,
        reference_manifest_path=args.ref_manifest,
        seed=args.seed,
    )
    logger.info(
        "Generated %s (%d classification formatted, %d preserved, sha256=%s)",
        args.dst,
        tx_info["classification_transformed"],
        tx_info["non_classification_preserved"],
        tx_info["sha256"],
    )
    logger.info(
        "Generated %s (%d items, sha256=%s) with preserved split membership=%s",
        args.train_val_out,
        split_info["train_val_count"],
        split_info["train_val_sha256"],
        split_info["membership_sha256"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
