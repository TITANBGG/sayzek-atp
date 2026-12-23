"""Derive the router-analysis inputs of a train/val version that dropped some questions.

The analysis scripts check their data file against a pinned split manifest, the released split
membership and a complete embedding cache. A corrected version without the unanswerable questions
needs its own copies of these inputs. Nothing is recomputed and no question changes its split:
the rows of dropped questions are left out, and every kept question is checked against its
parent version. Saved router decisions are limited to the kept validation questions in the same
way. The test split is not read and is not part of the derived manifest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.faz1_val_analysis import (
    _membership_sha256,
    _write_json,
    mean_prompt_tokens,
    read_jsonl,
)

logger = logging.getLogger(__name__)

SPLIT_FILES = {"train": "train.jsonl", "val": "validation.jsonl"}


def load_splits(
    data_path: Path, release_items_dir: Path, split_manifest_path: Path
) -> dict[str, list[dict[str, Any]]]:
    """Return the data rows by split, after checking them against the pinned parent split."""
    pinned = json.loads(split_manifest_path.read_text(encoding="utf-8"))["membership_sha256"]
    rows: dict[str, dict[str, Any]] = {}
    for row in read_jsonl(data_path):
        if row["item_id"] in rows:
            msg = f"Question occurs twice: {row['item_id']}"
            raise ValueError(msg)
        rows[row["item_id"]] = row
    splits: dict[str, list[dict[str, Any]]] = {}
    known: set[str] = set()
    for split, name in SPLIT_FILES.items():
        ids = {str(row["item_id"]) for row in read_jsonl(release_items_dir / name)}
        if _membership_sha256(ids) != pinned[split]:
            msg = f"{split} membership does not match the pinned parent split"
            raise ValueError(msg)
        known |= ids
        splits[split] = [row for item_id, row in rows.items() if item_id in ids]
    if not set(rows) <= known:
        msg = f"Questions outside the parent train/val split: {sorted(set(rows) - known)[:5]}"
        raise ValueError(msg)
    return splits


def kept_embedding_lines(path: Path, prompts: Mapping[str, str]) -> list[str]:
    """Return the cache lines of the kept questions; their prompts must be unchanged."""
    lines: dict[str, str] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            item_id = row["item_id"]
            if item_id not in prompts:
                continue
            if row["prompt_sha256"] != hashlib.sha256(prompts[item_id].encode()).hexdigest():
                msg = f"Prompt of {item_id} differs from the embedded one"
                raise ValueError(msg)
            lines[item_id] = line
    if set(lines) != set(prompts):
        msg = f"Questions without an embedding: {sorted(set(prompts) - set(lines))[:5]}"
        raise ValueError(msg)
    return list(lines.values())


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint: check everything first, then write new files only."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "release-items-dir", "split-manifest", "embeddings", "embedding-manifest"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--finalist", type=Path, help="Saved router decisions to limit as well")
    parser.add_argument("--manifest-out", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)

    splits = load_splits(args.data, args.release_items_dir, args.split_manifest)
    prompts = {row["item_id"]: row["prompt"] for rows in splits.values() for row in rows}
    lines = kept_embedding_lines(args.embeddings, prompts)
    cache = json.loads(args.embedding_manifest.read_text(encoding="utf-8"))
    data_sha256 = hashlib.sha256(args.data.read_bytes()).hexdigest()

    (args.out_dir / "items").mkdir(parents=True)
    for split, name in SPLIT_FILES.items():
        with (args.out_dir / "items" / name).open("x", encoding="utf-8", newline="\n") as handle:
            handle.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in splits[split])
    with (args.out_dir / "embeddings.jsonl").open("x", encoding="utf-8", newline="\n") as handle:
        handle.writelines(lines)
    _write_json(
        args.out_dir / "embedding_manifest.json",
        {
            **cache,
            "source_path": args.data.as_posix(),
            "source_sha256": data_sha256,
            "item_count": len(lines),
            "items_embedded": len(lines),
            "mean_tokens": mean_prompt_tokens(cache),
            "note": "Subset of an existing cache; the token counts belong to the whole cache.",
        },
    )
    if args.finalist is not None:
        saved = json.loads(args.finalist.read_text(encoding="utf-8"))
        kept = [row["item_id"] for row in splits["val"] if row["item_id"] in saved["decisions"]]
        _write_json(
            args.out_dir / "finalist.json",
            {"id": saved["id"], "decisions": {key: saved["decisions"][key] for key in kept}},
        )
    _write_json(
        args.manifest_out,
        {
            "seed": json.loads(args.split_manifest.read_text(encoding="utf-8"))["seed"],
            "parent_manifest": args.split_manifest.name,
            "data_sha256": data_sha256,
            "counts": {split: len(rows) for split, rows in splits.items()},
            "membership_sha256": {
                split: _membership_sha256({str(row["item_id"]) for row in rows})
                for split, rows in splits.items()
            },
        },
    )
    logger.info("Derived inputs for %d questions in %s", len(lines), args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
