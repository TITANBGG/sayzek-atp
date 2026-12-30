"""Draft and check a pool of cache pairs: development (stage 07) or RQ2 test (task 2.1).

`draft` asks the K10 drafting model for one message family per topic, `pairs` writes the unchecked
pairs for the T03 audit, `sheet` hides ids, labels
and categories for a blind check, and `build` keeps only the pairs whose blind answer matches the
intended label. Protocols: docs/superpowers/specs/2026-12-23-cache-paraphrase-design.md and
2026-12-30-cachebench-test-pool-design.md. Only counts are logged, never the messages.
"""

import argparse
import asyncio
import hashlib
import json
import logging
import random
import re
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from itertools import product
from pathlib import Path
from typing import Any, NamedTuple

import yaml
from pydantic import BaseModel, ConfigDict

from sayzek.normalize.turkish import turkish_casefold
from sayzek.sim.cache_splits import CacheLeakageAuditReport, CachePair, load_cache_pairs
from sayzek.sim.routebench import resolve_evren_credentials
from sayzek.sim.splits import _char_ngram_tfidf_vectors, find_sparse_cosine_pairs

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.evren_calls import EvrenCaller, revision_of, usage_of  # noqa: E402

logger = logging.getLogger(__name__)

MESSAGES = ("temel", "yakin", "uzak", "tuzak_1", "tuzak_2")
ANSWERS = ("evet", "hayir", "belirsiz")
EXTERNAL_OVERLAP = 0.85
_MAX_CHARS = 200
_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


class Category(BaseModel):
    """Definition of one trap category."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: str
    example: str


class PoolConfig(BaseModel):
    """Settings fixed before drafting."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pool_id: str
    model: str
    seed: int
    temperature: float
    top_p: float
    max_tokens: int
    max_attempts: int
    ascii_groups: int
    compare_with: list[str] = []
    use: str = "development only"
    complete_answers: bool = False
    extra_body: dict[str, Any]
    system_prompt: str
    prompt: str
    situations: list[str]
    categories: dict[str, Category]
    domains: list[str]


class Topic(NamedTuple):
    """One source group: a domain, a situation and its two trap categories."""

    topic_id: str
    domain: str
    situation: str
    categories: tuple[str, str]


def load_pool_config(path: Path) -> PoolConfig:
    """Read the pool settings."""
    return PoolConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def build_topics(cfg: PoolConfig) -> list[Topic]:
    """Shuffle the domain-situation grid, then deal two different categories to each topic."""
    grid = list(product(cfg.domains, cfg.situations))
    random.Random(cfg.seed).shuffle(grid)
    names = list(cfg.categories)
    n = len(names)
    topics = []
    for i, (domain, situation) in enumerate(grid):
        first = i % n
        second = (first + 1 + (i // n) % (n - 1)) % n
        topics.append(
            Topic(f"{cfg.pool_id}-{i + 1:03d}", domain, situation, (names[first], names[second]))
        )
    return topics


def build_prompt(cfg: PoolConfig, topic: Topic) -> str:
    """Fill the fixed drafting prompt for one topic."""
    first, second = (cfg.categories[name] for name in topic.categories)
    return cfg.prompt.format(
        domain=topic.domain,
        situation=topic.situation,
        rule_1=first.rule,
        example_1=first.example,
        rule_2=second.rule,
        example_2=second.example,
    )


def _letters(text: str) -> str:
    return " ".join(re.findall(r"\w+", turkish_casefold(text)))


def parse_family(text: str) -> dict[str, str]:
    """Return the five messages or raise ValueError with a reason the model can act on."""
    raw = json.loads(_FENCE.sub("", text.strip()))
    if not isinstance(raw, dict):
        raise ValueError("the answer is not a JSON object")
    family: dict[str, str] = {}
    for name in MESSAGES:
        value = raw.get(name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} is missing or empty")
        value = value.strip()
        if "\n" in value:
            raise ValueError(f"{name} has more than one line")
        if len(value) > _MAX_CHARS:
            raise ValueError(f"{name} is too long")
        if re.search(r"\d{7}", value.replace(" ", "")):
            raise ValueError(f"{name} has a long run of digits")
        family[name] = value
    if len({_letters(value) for value in family.values()}) < len(MESSAGES):
        raise ValueError("two messages are the same apart from punctuation")
    return family


def ascii_variant(text: str) -> str:
    """Write a message the way it is typed without a Turkish keyboard."""
    return turkish_casefold(text).translate(_FOLD).rstrip(" .!?…")


def family_pairs(topic: Topic, family: Mapping[str, str], *, with_ascii: bool) -> list[CachePair]:
    """Pair every variant of a family with its base message."""
    first, second = topic.categories
    variants = [
        ("yakin", "paraphrase", family["yakin"]),
        ("uzak", "paraphrase", family["uzak"]),
        ("tuzak_1", first, family["tuzak_1"]),
        ("tuzak_2", second, family["tuzak_2"]),
    ]
    if with_ascii:
        variants.append(("ascii", "ascii_mixed", ascii_variant(family["temel"])))
    return [
        CachePair(
            pair_id=f"{topic.topic_id}-{name}",
            category=category,
            label="hard_negative" if name.startswith("tuzak") else "positive",
            query_a=family["temel"],
            query_b=text,
            template_id=topic.topic_id,
            source_group_id=topic.topic_id,
            provenance="llm_taslak",
        )
        for name, category, text in variants
    ]


def overlapping_topics(
    families: Mapping[str, Mapping[str, str]], outside: Sequence[str], *, threshold: float
) -> set[str]:
    """Return topics with a message that nearly repeats a sentence of another source."""
    keys = [topic_id for topic_id, family in families.items() for _ in family]
    texts = [_letters(text) for family in families.values() for text in family.values()]
    vectors = _char_ngram_tfidf_vectors([*texts, *(_letters(text) for text in outside)])
    groups = [*("pool" for _ in texts), *("outside" for _ in outside)]
    matches = find_sparse_cosine_pairs(vectors, group_keys=groups, threshold=threshold)
    return {keys[min(a, b)] for a, b, _ in matches}


def blind_rows(pairs: Sequence[CachePair], *, seed: int) -> tuple[list[str], list[str]]:
    """Return shuffled `row, message, message` lines and the pair id behind each row."""
    rows = [p for p in pairs if p.category != "ascii_mixed"]
    random.Random(seed).shuffle(rows)
    sheet = [f"{i}\t{p.query_a}\t{p.query_b}" for i, p in enumerate(rows, 1)]
    return sheet, [p.pair_id for p in rows]


def apply_answers(
    pairs: Sequence[CachePair], answers: Mapping[str, str]
) -> tuple[list[CachePair], dict[str, dict[str, int]]]:
    """Keep pairs whose blind answer matches the intended label and count the rest."""
    kept: list[CachePair] = []
    report: dict[str, Counter[str]] = {}
    for pair in pairs:
        counts = report.setdefault(pair.category, Counter(drafted=0, kept=0))
        counts["drafted"] += 1
        expected = "evet" if pair.label == "positive" else "hayir"
        if pair.category == "ascii_mixed":
            answer = expected  # same text written by code
        elif pair.pair_id not in answers:
            raise ValueError(f"No blind answer for {pair.pair_id}")
        else:
            answer = answers[pair.pair_id]
        if answer not in ANSWERS:
            raise ValueError(f"Unknown answer {answer!r} for {pair.pair_id}")
        if answer == expected:
            kept.append(pair)
            counts["kept"] += 1
        else:
            counts[answer] += 1
    return kept, {name: dict(counts) for name, counts in report.items()}


def _records(journal: Path) -> list[dict[str, Any]]:
    if not journal.exists():
        return []
    return [json.loads(line) for line in journal.read_text(encoding="utf-8").split("\n") if line]


def load_drafts(journal: Path) -> dict[str, dict[str, str]]:
    """Return the usable family of each drafted topic, ordered by topic id."""
    families = {r["topic_id"]: r["family"] for r in _records(journal) if r["family"]}
    return dict(sorted(families.items()))


async def draft_topics(
    caller: EvrenCaller, cfg: PoolConfig, topics: Sequence[Topic], journal: Path
) -> None:
    """Draft every topic that has no usable family yet; each attempt is one journal line."""
    attempts = Counter(r["topic_id"] for r in _records(journal))
    done = load_drafts(journal)
    journal.parent.mkdir(parents=True, exist_ok=True)

    async def one(topic: Topic) -> None:
        reason = ""
        for attempt in range(attempts[topic.topic_id], cfg.max_attempts):
            note = f"\nÖnceki yanıtın kullanılamadı: {reason}" if reason else ""
            reply = await caller.post(
                "chat/completions",
                {
                    "model": cfg.model,
                    "messages": [
                        {"role": "system", "content": cfg.system_prompt},
                        {"role": "user", "content": build_prompt(cfg, topic) + note},
                    ],
                    "temperature": cfg.temperature,
                    "top_p": cfg.top_p,
                    "max_tokens": cfg.max_tokens,
                    "seed": cfg.seed * 1000 + int(topic.topic_id.rsplit("-", 1)[1]) + attempt,
                    "response_format": {"type": "json_object"},
                    **cfg.extra_body,
                },
            )
            text = str(reply.body["choices"][0]["message"].get("content") or "")
            family: dict[str, str] | None = None
            try:
                family = parse_family(text)
                reason = ""
            except ValueError as exc:
                reason = str(exc)
            tokens_in, tokens_out, credits_cr = usage_of(reply.body)
            record = {
                "topic_id": topic.topic_id,
                "attempt": attempt + 1,
                "family": family,
                "problem": reason or None,
                "raw": text,
                "revision": revision_of(reply.body, cfg.model),
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "credits_cr": credits_cr,
            }
            with journal.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            if family is not None:
                return
        logger.warning("%s has no usable draft", topic.topic_id)

    await asyncio.gather(*(one(topic) for topic in topics if topic.topic_id not in done))


def outside_sentences(root: Path, pools: Sequence[str]) -> list[str]:
    """Return the sentences a new pool must not repeat: D1/D2 dev, pilot and other pools."""
    dev = (root / "data/cache_eval/dev/pairs.jsonl").read_text(encoding="utf-8").splitlines()
    pilot = (root / "data/pilot/cache_pilot.jsonl").read_text(encoding="utf-8").splitlines()
    human = [json.loads(line) for line in dev if line]
    agent = [json.loads(line) for line in pilot if line]
    return [
        *(row[name] for row in human for name in ("cumle_1", "cumle_2")),
        *(row[name] for row in agent for name in ("query_a", "query_b")),
        *(
            text
            for name in pools
            for p in load_cache_pairs(root / name)
            for text in (p.query_a, p.query_b)
        ),
    ]


def leaked_topics(report: Path, pool_id: str) -> set[str]:
    """Return this pool's topics that a T03 audit report matches with another split."""
    found = CacheLeakageAuditReport.model_validate_json(report.read_text(encoding="utf-8"))
    matches = [*found.exact_duplicates, *found.near_duplicates, *found.embedding_near_duplicates]
    ids = [pair_id for m in matches for pair_id in (m.pair_id_a, m.pair_id_b)]
    return {i.rsplit("-", 1)[0] for i in ids if i.startswith(f"{pool_id}-")}


def _drafted_pairs(
    cfg: PoolConfig, journal: Path, audit: Path | None
) -> tuple[list[CachePair], dict[str, int]]:
    families = load_drafts(journal)
    outside = outside_sentences(_ROOT, cfg.compare_with)
    overlap = overlapping_topics(families, outside, threshold=EXTERNAL_OVERLAP)
    leaked = leaked_topics(audit, cfg.pool_id) - overlap if audit else set()
    topics = build_topics(cfg)
    ascii_ids = {t.topic_id for t in topics[: cfg.ascii_groups]}
    pairs = [
        pair
        for t in topics
        if t.topic_id in families and t.topic_id not in overlap | leaked
        for pair in family_pairs(t, families[t.topic_id], with_ascii=t.topic_id in ascii_ids)
    ]
    counts = {"topics_drafted": len(families), "topics_overlapping": len(overlap)}
    return pairs, counts | ({"topics_leaked": len(leaked)} if audit else {})


def read_answers(path: Path, key: Sequence[str], *, complete: bool) -> dict[str, str]:
    """Read the row numbers listed under each answer.

    With `complete`, every row must be listed exactly once. Otherwise a row that is not under
    `evet` or `belirsiz` means `hayir`, as in the check of the development pool.
    """
    listed = json.loads(path.read_text(encoding="utf-8"))
    if complete:
        rows = sorted(int(row) for answer in ANSWERS for row in listed.get(answer, []))
        if rows != list(range(1, len(key) + 1)):
            raise ValueError(f"Rows 1-{len(key)} must each be answered exactly once")
    answers = dict.fromkeys(key, "hayir")
    for answer in ("evet", "belirsiz"):
        for row in listed[answer]:
            answers[key[int(row) - 1]] = answer
    if len(set(map(int, listed["evet"])) & set(map(int, listed["belirsiz"]))):
        raise ValueError("A row is listed under both answers")
    return answers


def _json_line(row: Mapping[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=False) + "\n"


def _write_new(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


async def _draft(args: argparse.Namespace, cfg: PoolConfig) -> None:
    base_url, api_key = resolve_evren_credentials(args.env_file)
    async with EvrenCaller(base_url, api_key) as caller:
        await draft_topics(caller, cfg, build_topics(cfg), args.drafts)
    logger.info("%d topics have a usable draft", len(load_drafts(args.drafts)))


def _build(args: argparse.Namespace, cfg: PoolConfig) -> None:
    pairs, counts = _drafted_pairs(cfg, args.drafts, args.audit_report)
    key = json.loads(args.key.read_text(encoding="utf-8"))
    answers = read_answers(args.answers, key, complete=cfg.complete_answers)
    kept, report = apply_answers(pairs, answers)
    rows = {
        pair.pair_id: pair.model_dump(exclude_none=True, exclude={"independent"}) for pair in pairs
    }
    kept_ids = {pair.pair_id for pair in kept}
    text = "".join(_json_line(rows[pair.pair_id]) for pair in kept)
    _write_new(args.out, text)
    _write_new(
        args.out.with_suffix(".dropped.jsonl"),
        "".join(
            _json_line({**row, "blind_answer": answers[pair_id]})
            for pair_id, row in rows.items()
            if pair_id not in kept_ids
        ),
    )
    meta = {
        "pool_id": cfg.pool_id,
        "generator": cfg.model,
        "revisions": sorted({r["revision"] for r in _records(args.drafts) if "revision" in r}),
        **counts,
        "pairs": len(kept),
        "blind_check": report,
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "checked_by": "agent (blind); no human approval",
        "use": cfg.use,
    }
    _write_new(
        args.out.with_suffix(".meta.json"), json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
    )
    load_cache_pairs(args.out)
    logger.info("%d pairs written to %s", len(kept), args.out)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=("draft", "pairs", "sheet", "build"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--drafts", type=Path, required=True)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--audit-report", type=Path, help="T03 report; matched topics are left out")
    parser.add_argument("--sheet", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    cfg = load_pool_config(args.config)
    try:
        if args.command == "draft":
            asyncio.run(_draft(args, cfg))
        elif args.command == "pairs":
            pairs, counts = _drafted_pairs(cfg, args.drafts, args.audit_report)
            rows = [p.model_dump(exclude_none=True, exclude={"independent"}) for p in pairs]
            _write_new(args.out, "".join(_json_line(row) for row in rows))
            logger.info("%d unchecked pairs written; %s", len(pairs), counts)
        elif args.command == "sheet":
            pairs, counts = _drafted_pairs(cfg, args.drafts, args.audit_report)
            sheet, key = blind_rows(pairs, seed=cfg.seed)
            _write_new(args.key, json.dumps(key) + "\n")
            _write_new(args.sheet, "\n".join(sheet) + "\n")
            logger.info("%d rows written; %s", len(sheet), counts)
        else:
            _build(args, cfg)
    except (OSError, RuntimeError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
