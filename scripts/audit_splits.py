"""CLI for T03 50/10/40 group-aware splitting and automated leakage auditing."""

import argparse
import hashlib
import logging
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from sayzek.cache.embedder import extract_embedding_usage
from sayzek.sim import (
    RouteItem,
    SplitDataset,
    audit_splits,
    render_audit_markdown,
    split_route_items,
)
from sayzek.sim.b0_b1 import load_route_items
from sayzek.sim.cache_splits import (
    CachePair,
    CacheSplitDataset,
    audit_cache_splits,
    build_cache_split_manifest,
    load_cache_pairs,
    render_cache_audit_markdown,
    split_cache_pairs,
)
from sayzek.sim.collect import RETRYABLE_STATUS, _parse_retry_hint
from sayzek.sim.routebench import resolve_evren_credentials
from sayzek.sim.splits import build_split_manifest

logger = logging.getLogger(__name__)

DEFAULT_EMBED_MODEL = "qwen3-embedding-8b"


def _write_jsonl(path: Path, items: Sequence[RouteItem] | Sequence[CachePair]) -> None:
    content = "".join(item.model_dump_json() + "\n" for item in items)
    path.write_text(content, encoding="utf-8")


def _load_split_if_exists(path: Path) -> list[RouteItem]:
    if not path.exists():
        return []
    return load_route_items(path)


def _embed_single_batch(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    model: str,
    batch: Sequence[str],
    *,
    max_retries: int,
    base_delay_s: float,
    timeout_s: float,
    sleep_fn: Callable[[float], None],
) -> tuple[list[list[float]], int, int, float]:
    payload: dict[str, Any] = {"model": model, "input": list(batch)}
    for attempt in range(max_retries + 1):
        try:
            resp = client.post(url, headers=headers, json=payload, timeout=timeout_s)
        except httpx.HTTPError as exc:
            if attempt >= max_retries:
                raise RuntimeError(f"EVREN embedding error ({type(exc).__name__}): {exc}") from exc
            sleep_fn(min(30.0, base_delay_s * (2**attempt)))
            continue

        if resp.status_code == 200:
            body = resp.json()
            raw_data = body.get("data")
            if not isinstance(raw_data, list) or len(raw_data) != len(batch):
                msg = (
                    f"Expected {len(batch)} embeddings, got "
                    f"{len(raw_data) if isinstance(raw_data, list) else type(raw_data).__name__}"
                )
                raise RuntimeError(msg)
            ordered = sorted(raw_data, key=lambda row: int(row["index"]))
            vectors = [[float(x) for x in row["embedding"]] for row in ordered]
            prompt_tokens, total_tokens, credits_cr = extract_embedding_usage(body)
            return vectors, prompt_tokens, total_tokens, credits_cr

        if resp.status_code in RETRYABLE_STATUS and attempt < max_retries:
            retry_after, _ = _parse_retry_hint(resp, datetime.now(UTC))
            delay = min(
                30.0,
                retry_after if retry_after is not None else base_delay_s * (2**attempt),
            )
            sleep_fn(delay)
            continue

        raise RuntimeError(f"EVREN embedding HTTP {resp.status_code}: {resp.text[:300]}")

    raise RuntimeError("Exhausted retries calling EVREN /embeddings")


def evren_embed_texts(
    texts: Sequence[str],
    *,
    base_url: str,
    api_key: str,
    model: str = DEFAULT_EMBED_MODEL,
    batch_size: int = 64,
    client: httpx.Client | None = None,
    max_retries: int = 5,
    base_delay_s: float = 1.0,
    timeout_s: float = 60.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[list[float]]:
    """Embed `texts` in deterministic order via an OpenAI-compatible `/embeddings` endpoint."""
    if not texts:
        return []
    if batch_size < 1:
        msg = "batch_size must be >= 1"
        raise ValueError(msg)

    url = f"{base_url.rstrip('/')}/embeddings"
    headers = {"Authorization": f"Bearer {api_key}"}
    all_vecs: list[list[float]] = []
    total_prompt_tokens = 0
    total_total_tokens = 0
    total_credits_cr = 0.0

    owns_client = client is None
    http_client = client or httpx.Client()
    total_batches = (len(texts) + batch_size - 1) // batch_size
    try:
        for batch_idx, start in enumerate(range(0, len(texts), batch_size), start=1):
            batch = texts[start : start + batch_size]
            vecs, p_tok, t_tok, credits = _embed_single_batch(
                http_client,
                url,
                headers,
                model,
                batch,
                max_retries=max_retries,
                base_delay_s=base_delay_s,
                timeout_s=timeout_s,
                sleep_fn=sleep_fn,
            )
            all_vecs.extend(vecs)
            total_prompt_tokens += p_tok
            total_total_tokens += t_tok
            total_credits_cr += credits
            if batch_idx % 10 == 0 or batch_idx == total_batches:
                logger.info(
                    "evren_embed_progress batches=%d/%d prompt_tokens=%d credits_cr=%.6f",
                    batch_idx,
                    total_batches,
                    total_prompt_tokens,
                    total_credits_cr,
                )
    finally:
        if owns_client:
            http_client.close()
    logger.info(
        "evren_embed_usage model=%s texts=%d batches=%d "
        "prompt_tokens=%d total_tokens=%d credits_cr=%.6f",
        model,
        len(texts),
        total_batches,
        total_prompt_tokens,
        total_total_tokens,
        total_credits_cr,
    )
    return all_vecs


def _load_cache_split_if_exists(path: Path) -> list[CachePair]:
    return load_cache_pairs(path) if path.exists() else []


def _main_cache(
    args: argparse.Namespace,
    embed_fn: Callable[[Sequence[str]], Sequence[Sequence[float]]] | None,
) -> int:
    """CacheBench branch: split pairs into dev/val/test and/or audit them (Faz 2.7)."""
    if args.split_input is not None:
        split_input: Path = args.split_input
        out_dir: Path = args.out_dir or (split_input.parent / "splits")
        out_dir.mkdir(parents=True, exist_ok=True)
        splits = split_cache_pairs(load_cache_pairs(split_input), seed=args.seed)
        for name, pairs in splits.by_name().items():
            _write_jsonl(out_dir / f"{name}.jsonl", pairs)
        manifest = build_cache_split_manifest(
            splits,
            seed=args.seed,
            dataset_sha256=hashlib.sha256(split_input.read_bytes()).hexdigest(),
        )
        (out_dir / "split_manifest.json").write_text(
            manifest.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
    else:
        audit_dir: Path = args.audit_dir
        out_dir = args.out_dir or audit_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        splits = CacheSplitDataset(
            dev=_load_cache_split_if_exists(audit_dir / "dev.jsonl"),
            val=_load_cache_split_if_exists(audit_dir / "val.jsonl"),
            test=_load_cache_split_if_exists(audit_dir / "test.jsonl"),
        )

    report = audit_cache_splits(
        splits,
        mode=args.mode,
        max_ratio_deviation=args.max_ratio_deviation,
        char_ngram_threshold=args.char_threshold,
        embed_fn=embed_fn,
        embedding_threshold=args.embedding_threshold,
    )
    (out_dir / "split_audit_report.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "split_audit_report.md").write_text(
        render_cache_audit_markdown(report), encoding="utf-8"
    )
    logger.info(
        "T03 cache split audit mode=%s passed=%s counts=%s violations=%d warnings=%d",
        report.mode,
        report.passed,
        report.counts,
        len(report.balance_violations),
        len(report.warnings),
    )
    return 0 if report.passed else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Split a JSONL dataset or audit an existing split directory; exit 1 on any leakage."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="T03 50/10/40 splitter and leakage auditor.")
    parser.add_argument(
        "--kind",
        choices=["route", "cache"],
        default="route",
        help="Dataset kind: RouteBench items (train/val/test) or CacheBench pairs (dev/val/test).",
    )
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
    parser.add_argument(
        "--embed-evren",
        action="store_true",
        help="Run ADR-003 EVREN /embeddings cross-split near-duplicate audit.",
    )
    parser.add_argument("--embed-model", default=DEFAULT_EMBED_MODEL)
    parser.add_argument("--embedding-threshold", type=float, default=0.90)
    parser.add_argument("--embed-batch-size", type=int, default=64)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args(argv)

    embed_fn: Callable[[Sequence[str]], Sequence[Sequence[float]]] | None = None
    if args.embed_evren:
        base_url, api_key = resolve_evren_credentials(args.env_file)

        def _run_embed(texts: Sequence[str]) -> Sequence[Sequence[float]]:
            return evren_embed_texts(
                texts,
                base_url=base_url,
                api_key=api_key,
                model=args.embed_model,
                batch_size=args.embed_batch_size,
            )

        embed_fn = _run_embed

    if args.kind == "cache":
        return _main_cache(args, embed_fn)

    if args.split_input is not None:
        out_dir = args.out_dir or (args.split_input.parent / "splits")
        out_dir.mkdir(parents=True, exist_ok=True)
        items = load_route_items(args.split_input)
        splits = split_route_items(items, seed=args.seed)
        _write_jsonl(out_dir / "train.jsonl", splits.train)
        _write_jsonl(out_dir / "val.jsonl", splits.val)
        _write_jsonl(out_dir / "test.jsonl", splits.test)
        manifest = build_split_manifest(
            splits,
            seed=args.seed,
            dataset_sha256=hashlib.sha256(args.split_input.read_bytes()).hexdigest(),
        )
        (out_dir / "split_manifest.json").write_text(
            manifest.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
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
        embed_fn=embed_fn,
        embedding_threshold=args.embedding_threshold,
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
