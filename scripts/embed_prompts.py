"""Embed the prompts of question files for the embedding routers, through the EVREN API.

All files go into one cache from one run, because routers compare the vectors: two runs may use two
revisions of the embedding model. No answer or gold is sent and nothing is scored.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.evren_calls import EvrenCaller, revision_of, usage_of
from scripts.faz1_val_analysis import _write_json, read_jsonl

from sayzek.sim.routebench import resolve_evren_credentials

logger = logging.getLogger(__name__)

MODEL = "qwen3-embedding-8b"


async def embed(
    caller: EvrenCaller, prompts: Sequence[str], batch_size: int
) -> tuple[dict[str, list[float]], dict[str, Any]]:
    """Return the vector of every prompt and what the calls used."""

    async def one(batch: Sequence[str]) -> tuple[list[list[float]], Mapping[str, Any]]:
        reply = await caller.post("embeddings", {"model": MODEL, "input": list(batch)})
        rows = sorted(reply.body["data"], key=lambda row: int(row["index"]))
        if [int(row["index"]) for row in rows] != list(range(len(batch))):
            msg = f"Incomplete answer: {len(batch)} prompts, {len(rows)} vectors"
            raise ValueError(msg)
        return [row["embedding"] for row in rows], reply.body

    batches = [prompts[at : at + batch_size] for at in range(0, len(prompts), batch_size)]
    replies = await asyncio.gather(*(one(batch) for batch in batches))
    vectors = [vector for found, _ in replies for vector in found]
    usage = [usage_of(body) for _, body in replies]
    used = {
        "revisions": sorted({revision_of(body, MODEL) for _, body in replies}),
        "total_tokens": sum(tokens for tokens, _, _ in usage),
        "credits_cr": sum(credits_cr for _, _, credits_cr in usage),
        "batches": len(batches),
    }
    return dict(zip(prompts, vectors, strict=True)), used


async def _run(args: argparse.Namespace) -> None:
    if args.out_dir.exists():
        raise FileExistsError(args.out_dir)
    prompts: dict[str, str] = {}
    for path in args.data:
        for row in read_jsonl(path):
            if row["item_id"] in prompts:
                msg = f"Question occurs twice: {row['item_id']}"
                raise ValueError(msg)
            prompts[row["item_id"]] = row["prompt"]
    unique = list(dict.fromkeys(prompts.values()))
    async with EvrenCaller(*resolve_evren_credentials(args.env_file)) as caller:
        vectors, used = await embed(caller, unique, args.batch_size)
    if len(used["revisions"]) != 1:
        msg = f"The embedding model changed during the run: {used['revisions']}"
        raise ValueError(msg)

    args.out_dir.mkdir(parents=True)
    with (args.out_dir / "embeddings.jsonl").open("x", encoding="utf-8", newline="\n") as handle:
        for item_id, prompt in prompts.items():
            row = {
                "item_id": item_id,
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                "model": MODEL,
                "embedding": vectors[prompt],
            }
            handle.write(json.dumps(row, separators=(",", ":")) + "\n")
    _write_json(
        args.out_dir / "embedding_manifest.json",
        {
            "model": MODEL,
            "sources": {
                str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in args.data
            },
            "items_embedded": len(prompts),
            "complete": True,
            "mean_tokens": used["total_tokens"] / len(unique),
            **used,
        },
    )
    logger.info("Embedded %d questions: %s", len(prompts), used)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--data", type=Path, nargs="+", required=True, help="Question files")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--batch-size", type=int, default=32)
    asyncio.run(_run(parser.parse_args(argv)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
