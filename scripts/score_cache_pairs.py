"""Score cache pairs with embeddings, a reranker and small chat models (stage 07).

`score` rates every pair, `latency` times single calls one after another, and `candidates` rates
the nearest stored messages of each incoming message. The scorers and their texts are fixed in
`configs/experiments/cache-verifiers-1.yaml`; nothing here decides what counts as a hit.
"""

import argparse
import asyncio
import json
import logging
import math
import random
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, NamedTuple

import numpy as np
import yaml
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict

from sayzek.normalize.turkish import normalize_turkish, turkish_casefold
from sayzek.sim.routebench import resolve_evren_credentials

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.evren_calls import EvrenCaller, Reply, revision_of, usage_of  # noqa: E402
from scripts.independent_negatives import CSV_CATEGORY_CODES  # noqa: E402

logger = logging.getLogger(__name__)

type Vector = NDArray[np.float64]

_HUMAN_POSITIVES = {"yeniden_ifade": "paraphrase", "yazim_farki": "ascii_mixed"}
_FOLD_I = str.maketrans("ı", "i")


class ScorerConfig(BaseModel):
    """One fixed scorer."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["embedding", "rerank", "chat"]
    model: str
    template: str = "{text}"
    instruction: str | None = None
    prompt: str = ""
    price_in: float
    price_out: float = 0.0


class ChatConfig(BaseModel):
    """Request settings shared by the chat scorers."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    temperature: float
    max_tokens: int
    top_logprobs: int
    extra_body: dict[str, Any]


class StudyConfig(BaseModel):
    """Settings fixed before scoring."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    experiment_id: str
    seed: int
    folds: int
    bootstrap: int
    latency_pairs: int
    end_to_end_top_k: int
    scorers: dict[str, ScorerConfig]
    chat: ChatConfig


class PairRow(NamedTuple):
    """A pair from any source: a stored message and the incoming one."""

    key: str
    source: str
    group: str
    category: str
    variant: str
    positive: bool
    stored: str
    incoming: str


def load_study_config(path: Path) -> StudyConfig:
    """Read the study settings."""
    return StudyConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def read_records(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL file; a missing file is empty."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def load_pairs(source: str, path: Path) -> list[PairRow]:
    """Read CacheBench-style pairs or the D1/D2 pairs into one shape."""
    rows = []
    for raw in read_records(path):
        pair_id = raw["pair_id"]
        if "cumle_1" in raw:
            positive = raw["tur"] == "ayni_anlam"
            codes = _HUMAN_POSITIVES if positive else CSV_CATEGORY_CODES
            category, group, variant = codes[raw["kategori"]], pair_id, codes[raw["kategori"]]
            stored, incoming = raw["cumle_1"], raw["cumle_2"]
        else:
            positive = raw["label"] == "positive"
            category, group = raw["category"], raw["source_group_id"]
            variant = pair_id.removeprefix(f"{group}-") if source == "pool" else category
            stored, incoming = raw["query_a"], raw["query_b"]
        rows.append(
            PairRow(
                f"{source}/{pair_id}", source, group, category, variant, positive, stored, incoming
            )
        )
    return rows


def yes_no_log_odds(body: Mapping[str, Any]) -> float:
    """Return log P("evet") - log P("hayır") from the first answer token."""
    listed = body["choices"][0]["logprobs"]["content"][0]["top_logprobs"]
    sides: dict[str, list[float]] = {"evet": [], "hayir": []}
    for entry in listed:
        token = turkish_casefold(entry["token"]).translate(_FOLD_I).strip()
        for word, values in sides.items():
            if token and (word.startswith(token) or token.startswith(word)):
                values.append(entry["logprob"])
    if not sides["evet"] and not sides["hayir"]:
        raise ValueError("neither answer is among the listed tokens")
    floor = min(entry["logprob"] for entry in listed)  # an unlisted token is at most this likely
    yes, no = (
        math.log(sum(map(math.exp, values))) if values else floor for values in sides.values()
    )
    return yes - no


def build_request(
    cfg: StudyConfig, scorer: str, stored: str, incoming: str
) -> tuple[str, dict[str, Any]]:
    """Return the endpoint and payload that rate one pair (raw text, ADR-009)."""
    spec = cfg.scorers[scorer]
    if spec.kind == "rerank":
        payload: dict[str, Any] = {"model": spec.model, "query": incoming, "documents": [stored]}
        if spec.instruction:
            payload["instruction"] = spec.instruction
        return "rerank", payload
    content = spec.prompt.format(stored=stored, incoming=incoming)
    return "chat/completions", {
        "model": spec.model,
        "messages": [{"role": "user", "content": content}],
        "temperature": cfg.chat.temperature,
        "max_tokens": cfg.chat.max_tokens,
        "logprobs": True,
        "top_logprobs": cfg.chat.top_logprobs,
        **cfg.chat.extra_body,
    }


def _record(cfg: StudyConfig, scorer: str, key: str, score: float, reply: Reply) -> dict[str, Any]:
    tokens_in, tokens_out, credits_cr = usage_of(reply.body)
    return {
        "scorer": scorer,
        "key": key,
        "score": score,
        "latency_ms": round(reply.latency_ms, 1),
        "retries": reply.retries,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "credits_cr": credits_cr,
        "revision": revision_of(reply.body, cfg.scorers[scorer].model),
    }


def _append(path: Path, record: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


async def _rate(caller: EvrenCaller, cfg: StudyConfig, scorer: str, row: PairRow) -> dict[str, Any]:
    path, payload = build_request(cfg, scorer, row.stored, row.incoming)
    reply = await caller.post(path, payload)
    if cfg.scorers[scorer].kind == "rerank":
        score = float(reply.body["results"][0]["relevance_score"])
    else:
        score = yes_no_log_odds(reply.body)
    return _record(cfg, scorer, row.key, score, reply)


async def score_rows(
    caller: EvrenCaller, cfg: StudyConfig, scorer: str, rows: Sequence[PairRow], journal: Path
) -> None:
    """Rate every pair that the journal does not have yet."""
    done = {r["key"] for r in read_records(journal) if r["scorer"] == scorer}

    async def one(row: PairRow) -> None:
        _append(journal, await _rate(caller, cfg, scorer, row))

    await asyncio.gather(*(one(row) for row in rows if row.key not in done))


async def embed_texts(
    caller: EvrenCaller, cfg: StudyConfig, scorer: str, texts: Sequence[str], *, batch: int = 16
) -> tuple[dict[str, Vector], str]:
    """Return a unit vector per distinct text, prepared the way the cache prepares it."""
    spec = cfg.scorers[scorer]
    unique = list(dict.fromkeys(texts))
    chunks = [unique[i : i + batch] for i in range(0, len(unique), batch)]
    revisions: set[str] = set()
    vectors: dict[str, Vector] = {}

    async def one(chunk: list[str]) -> None:
        prepared = [spec.template.format(text=normalize_turkish(text)) for text in chunk]
        reply = await caller.post("embeddings", {"model": spec.model, "input": prepared})
        revisions.add(revision_of(reply.body, spec.model))
        data = sorted(reply.body["data"], key=lambda entry: entry["index"])
        for text, entry in zip(chunk, data, strict=True):
            vector = np.asarray(entry["embedding"], dtype=np.float64)
            vectors[text] = vector / np.linalg.norm(vector)

    await asyncio.gather(*(one(chunk) for chunk in chunks))
    if len(revisions) != 1:
        raise RuntimeError(f"{scorer}: more than one revision: {sorted(revisions)}")
    return vectors, revisions.pop()


def nearest(
    query: str, stored: Sequence[str], vectors: Mapping[str, Vector], *, k: int
) -> list[str]:
    """Return the k stored messages closest to the query, best first."""
    similarity = np.stack([vectors[text] for text in stored]) @ vectors[query]
    order = np.argsort(-similarity, kind="stable")[:k]
    return [stored[i] for i in order]


def _save_vectors(path: Path, vectors: Mapping[str, Vector]) -> None:
    matrix = np.stack(list(vectors.values())).astype(np.float32)
    np.savez_compressed(path, texts=np.array(list(vectors)), vectors=matrix)


def load_vectors(path: Path) -> dict[str, Vector]:
    """Read the vectors written by `score`."""
    with np.load(path) as archive:
        texts, matrix = archive["texts"], archive["vectors"].astype(np.float64)
    return dict(zip(map(str, texts), matrix, strict=True))


async def _score(args: argparse.Namespace, cfg: StudyConfig, caller: EvrenCaller) -> None:
    rows = _all_pairs(args.pairs)
    journal = args.out_dir / "scores.jsonl"
    for scorer in args.scorers or list(cfg.scorers):
        if cfg.scorers[scorer].kind == "embedding":
            target = args.out_dir / f"vectors-{scorer}.npz"
            if target.exists():
                continue
            texts = [text for row in rows for text in (row.stored, row.incoming)]
            vectors, revision = await embed_texts(caller, cfg, scorer, texts)
            _save_vectors(target, vectors)
            for row in rows:
                similarity = float(vectors[row.stored] @ vectors[row.incoming])
                _append(
                    journal,
                    {"scorer": scorer, "key": row.key, "score": similarity, "revision": revision},
                )
        else:
            await score_rows(caller, cfg, scorer, rows, journal)
        logger.info("%s done", scorer)


async def _latency(args: argparse.Namespace, cfg: StudyConfig, caller: EvrenCaller) -> None:
    rows = [row for row in _all_pairs(args.pairs) if row.source == "pool"]
    sample = random.Random(cfg.seed).sample(rows, cfg.latency_pairs)
    journal = args.out_dir / "latency.jsonl"
    done = {(r["scorer"], r["key"]) for r in read_records(journal)}
    for row in sample:
        for scorer, spec in cfg.scorers.items():
            if (scorer, row.key) in done:
                continue
            if spec.kind == "embedding":
                text = spec.template.format(text=normalize_turkish(row.incoming))
                reply = await caller.post("embeddings", {"model": spec.model, "input": text})
                record = _record(cfg, scorer, row.key, 0.0, reply)
            else:
                record = await _rate(caller, cfg, scorer, row)
            _append(journal, record)


def candidate_rows(
    rows: Sequence[PairRow], vectors: Mapping[str, Vector], *, k: int
) -> list[PairRow]:
    """Pair each incoming pool message with its k nearest stored messages of the whole pool."""
    stored = {row.stored: row.group for row in rows if row.source == "pool"}
    result = []
    for row in rows:
        if row.source != "pool" or row.category == "ascii_mixed":
            continue
        for rank, text in enumerate(nearest(row.incoming, list(stored), vectors, k=k), 1):
            key = f"{row.key}|{rank}|{stored[text]}"
            result.append(row._replace(key=key, stored=text))
    return result


async def _candidates(args: argparse.Namespace, cfg: StudyConfig, caller: EvrenCaller) -> None:
    vectors = load_vectors(args.out_dir / "vectors-cos_plain.npz")
    rows = candidate_rows(_all_pairs(args.pairs), vectors, k=cfg.end_to_end_top_k)
    for scorer in args.scorers:
        await score_rows(caller, cfg, scorer, rows, args.out_dir / "candidates.jsonl")


def _all_pairs(named: Sequence[str]) -> list[PairRow]:
    rows = []
    for item in named:
        source, _, path = item.partition("=")
        rows.extend(load_pairs(source, Path(path)))
    if len({row.key for row in rows}) != len(rows):
        raise ValueError("Duplicate pair ids")
    return rows


async def _run(args: argparse.Namespace, cfg: StudyConfig) -> None:
    base_url, api_key = resolve_evren_credentials(args.env_file)
    concurrency = 1 if args.command == "latency" else 2
    steps = {"score": _score, "latency": _latency, "candidates": _candidates}
    args.out_dir.mkdir(parents=True, exist_ok=True)
    async with EvrenCaller(base_url, api_key, concurrency=concurrency) as caller:
        await steps[args.command](args, cfg, caller)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=("score", "latency", "candidates"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--pairs", nargs="+", required=True, metavar="SOURCE=PATH")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--scorers", nargs="+", default=[])
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args(argv)
    try:
        asyncio.run(_run(args, load_study_config(args.config)))
    except (OSError, RuntimeError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
