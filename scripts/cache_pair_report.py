"""Compare the cache pair scorers and size the RQ2 test (stage 07).

`analyze` turns the scores of `scripts/score_cache_pairs.py` into cross-validated false hits and
paraphrase hits, an outside check, retrieval ranks and an end-to-end trial. `border` applies the
chosen thresholds to the pairs that the blind check removed. `size` tabulates how many traps the
RQ2 test needs. `folds` shows how much the cross-validated decisions depend on the split; it was
added after the protocol. Reading rules were fixed before scoring in
docs/superpowers/specs/2026-12-23-cache-paraphrase-design.md
"""

import argparse
import json
import logging
import math
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.bench_morph_analyzers import (  # noqa: E402
    LightweightRuleAnalyzer,
    signatures_compatible,
)
from scripts.score_cache_pairs import (  # noqa: E402
    PairRow,
    StudyConfig,
    Vector,
    load_pairs,
    load_study_config,
    load_vectors,
    read_records,
)

logger = logging.getLogger(__name__)

MAX_FALSE_HITS = 0.02
MIN_PARAPHRASE_HITS = 0.60
MINIMUM_CHARGE_CR = 0.0001
OPERATING_POINTS = {"no_false_hit": 0.0, "one_percent": 0.01}
RECALL_AT = (1, 3, 5)
SIZES = (60, 150, 200, 250, 300, 390, 400, 460, 500, 800)
TRUE_RATES = (0.001, 0.0025, 0.005, 0.01)


class GroupWeights(NamedTuple):
    """Bootstrap counts: how often each group is drawn in each resample."""

    position: dict[str, int]
    counts: NDArray[np.float64]


def strict_threshold(trap_scores: Sequence[float], *, allowed_share: float) -> float:
    """Return the score a pair must exceed so that at most this share of the traps passes."""
    if not trap_scores:
        return -math.inf
    ordered = sorted(trap_scores, reverse=True)
    return ordered[int(allowed_share * len(ordered))]


def assign_folds(rows: Sequence[PairRow], *, k: int, seed: int) -> dict[str, int]:
    """Deal the shuffled source groups into k folds."""
    groups = sorted({row.group for row in rows})
    random.Random(seed).shuffle(groups)
    return {group: i % k for i, group in enumerate(groups)}


def fold_thresholds(
    rows: Sequence[PairRow],
    scores: Mapping[str, float],
    folds: Mapping[str, int],
    *,
    allowed_share: float,
) -> dict[int, float]:
    """Choose each fold's threshold from the traps of the other folds."""
    return {
        fold: strict_threshold(
            [scores[r.key] for r in rows if not r.positive and folds[r.group] != fold],
            allowed_share=allowed_share,
        )
        for fold in set(folds.values())
    }


def cross_validated_hits(
    rows: Sequence[PairRow],
    scores: Mapping[str, float],
    folds: Mapping[str, int],
    *,
    allowed_share: float,
) -> dict[str, bool]:
    """Decide every pair with a threshold its own group did not influence."""
    limits = fold_thresholds(rows, scores, folds, allowed_share=allowed_share)
    return {row.key: scores[row.key] > limits[folds[row.group]] for row in rows}


def fold_sensitivity(
    rows: Sequence[PairRow], scores: Mapping[str, float], *, k: int, seeds: Iterable[int]
) -> dict[str, Any]:
    """Repeat the strict decisions for other ways to deal the groups into folds.

    The highest trap has no higher one in the other folds, so every split has a false hit unless
    the highest score is shared.
    """
    traps = [row.key for row in rows if not row.positive]
    paraphrases = [row.key for row in rows if row.category == "paraphrase"]
    false_hits: Counter[int] = Counter()
    rates: list[float] = []
    for seed in seeds:
        folds = assign_folds(rows, k=k, seed=seed)
        hits = cross_validated_hits(rows, scores, folds, allowed_share=0.0)
        false_hits[sum(hits[key] for key in traps)] += 1
        rates.append(sum(hits[key] for key in paraphrases) / len(paraphrases))
    return {
        "false_hits": dict(sorted(false_hits.items())),
        "worst_upper_bound": upper_bound(max(false_hits), len(traps)),
        "paraphrase_hit_rate_mean": sum(rates) / len(rates),
        "paraphrase_hit_rate_min": min(rates),
        "paraphrase_hit_rate_max": max(rates),
    }


def _binomial_cdf(k: int, n: int, p: float) -> float:
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return float(k >= n)
    logs = (
        math.lgamma(n + 1)
        - math.lgamma(i + 1)
        - math.lgamma(n - i + 1)
        + i * math.log(p)
        + (n - i) * math.log1p(-p)
        for i in range(k + 1)
    )
    return min(1.0, math.fsum(math.exp(value) for value in logs))


def upper_bound(k: int, n: int, *, alpha: float = 0.05) -> float:
    """One-sided Clopper-Pearson upper bound of a rate."""
    if k >= n:
        return 1.0
    low, high = 0.0, 1.0
    for _ in range(60):
        middle = (low + high) / 2.0
        if _binomial_cdf(k, n, middle) > alpha:
            low = middle
        else:
            high = middle
    return high


def group_weights(rows: Sequence[PairRow], *, n: int, seed: int) -> GroupWeights:
    """Draw n bootstrap resamples of the source groups."""
    position = {group: i for i, group in enumerate(sorted({row.group for row in rows}))}
    size = len(position)
    counts = np.random.default_rng(seed).multinomial(size, np.full(size, 1.0 / size), size=n)
    return GroupWeights(position, counts.astype(np.float64))


def _percentiles(values: NDArray[np.float64]) -> tuple[float, float]:
    low, high = np.nanpercentile(values, [2.5, 97.5])
    return float(low), float(high)


def rate_interval(
    rows: Sequence[PairRow], hits: Mapping[str, bool], weights: GroupWeights
) -> tuple[float, float, float]:
    """Share of accepted pairs with a 95 % interval over source groups."""
    accepted = np.zeros(len(weights.position))
    total = np.zeros(len(weights.position))
    for row in rows:
        accepted[weights.position[row.group]] += hits[row.key]
        total[weights.position[row.group]] += 1
    with np.errstate(invalid="ignore"):
        resampled = (weights.counts @ accepted) / (weights.counts @ total)
    return (float(accepted.sum() / total.sum()), *_percentiles(resampled))


def auroc_interval(
    rows: Sequence[PairRow], scores: Mapping[str, float], weights: GroupWeights
) -> tuple[float, float, float]:
    """Paraphrase-trap AUROC (ties count half) with a 95 % interval over source groups."""
    size = len(weights.position)
    wins = np.zeros((size, size))
    positives, traps = np.zeros(size), np.zeros(size)
    for row in rows:
        (positives if row.positive else traps)[weights.position[row.group]] += 1
    trap_rows = [row for row in rows if not row.positive]
    trap_scores = np.array([scores[row.key] for row in trap_rows])
    trap_groups = np.array([weights.position[row.group] for row in trap_rows])
    for row in rows:
        if row.positive:
            beaten = (scores[row.key] > trap_scores) + 0.5 * (scores[row.key] == trap_scores)
            np.add.at(wins[weights.position[row.group]], trap_groups, beaten)
    value = float(wins.sum() / (positives.sum() * traps.sum()))
    counts = weights.counts
    with np.errstate(invalid="ignore"):
        resampled = ((counts @ wins) * counts).sum(axis=1) / (
            (counts @ positives) * (counts @ traps)
        )
    return (value, *_percentiles(resampled))


_ANALYZER = LightweightRuleAnalyzer()


def veto_reasons(stored: str, incoming: str) -> list[str]:
    """Name the features on which the existing signature v2 refuses a pair."""
    a, b = _ANALYZER.signature(stored), _ANALYZER.signature(incoming)
    differs = {
        "negation": (a.negation, a.negations) != (b.negation, b.negations),
        "ability": a.ability != b.ability,
        "question": a.question != b.question,
        "persons": a.persons != b.persons,
        "privatives": a.privatives != b.privatives,
        "possessors": a.possessors != b.possessors,
        "objects": a.objects != b.objects,
        "tenses": bool(a.tenses and b.tenses and a.tenses != b.tenses),
    }
    reasons = [name for name, changed in differs.items() if changed]
    if bool(reasons) == signatures_compatible(a, b):
        raise RuntimeError("The reasons disagree with the signature decision")
    return reasons


def is_suitable(false_hits: int, traps: int, hit_rate: float) -> bool:
    """Apply the reading rule of the protocol."""
    return upper_bound(false_hits, traps) <= MAX_FALSE_HITS and hit_rate >= MIN_PARAPHRASE_HITS


def size_table(sizes: Sequence[int], rates: Sequence[float]) -> list[dict[str, Any]]:
    """Allowed errors and the chance to pass the 2 % bound for each number of traps."""
    table = []
    for n in sizes:
        allowed = -1
        while upper_bound(allowed + 1, n) <= MAX_FALSE_HITS:
            allowed += 1
        chances = {str(p): _binomial_cdf(allowed, n, p) if allowed >= 0 else 0.0 for p in rates}
        table.append(
            {
                "traps": n,
                "allowed_errors": allowed if allowed >= 0 else None,
                "pass_probability": chances,
            }
        )
    return table


def first_accepted(
    candidates: Mapping[str, Sequence[str]], accept: Callable[[str, str], bool]
) -> dict[str, str | None]:
    """Return the group whose stored answer each incoming message would receive."""
    return {
        query: next((group for group in groups if accept(query, group)), None)
        for query, groups in candidates.items()
    }


def scores_by_scorer(
    records: Sequence[Mapping[str, Any]], rows: Sequence[PairRow]
) -> dict[str, dict[str, float]]:
    """Index the journal; every scorer must cover every pair with one model revision."""
    scores: dict[str, dict[str, float]] = defaultdict(dict)
    revisions: dict[str, set[str]] = defaultdict(set)
    for record in records:
        scores[record["scorer"]][record["key"]] = float(record["score"])
        revisions[record["scorer"]].add(record["revision"])
    for scorer, values in scores.items():
        missing = [row.key for row in rows if row.key not in values]
        if missing:
            raise ValueError(f"{scorer} has no score for {missing[:3]}")
        if len(revisions[scorer]) != 1:
            raise ValueError(f"{scorer} mixes revision {sorted(revisions[scorer])}")
    return dict(scores)


def _interval(values: tuple[float, float, float]) -> dict[str, float]:
    return dict(zip(("value", "low", "high"), values, strict=True))


def _summary(
    rows: Sequence[PairRow], hits: Mapping[str, bool], weights: GroupWeights | None
) -> dict[str, Any]:
    traps = [row for row in rows if not row.positive]
    paraphrases = [row for row in rows if row.category == "paraphrase"]
    false_hits = sum(hits[row.key] for row in traps)
    by_category: dict[str, Counter[str]] = defaultdict(Counter)
    by_variant: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        target = by_variant[row.variant] if row.positive else by_category[row.category]
        target.update(pairs=1, accepted=int(hits[row.key]))
    summary: dict[str, Any] = {
        "false_hits": false_hits,
        "traps": len(traps),
        "false_hit_upper": upper_bound(false_hits, len(traps)),
        "false_hits_by_category": {k: dict(v) for k, v in sorted(by_category.items())},
        "paraphrases": len(paraphrases),
        "paraphrase_hits": sum(hits[row.key] for row in paraphrases),
        "hits_by_variant": {k: dict(v) for k, v in sorted(by_variant.items())},
    }
    if weights is not None:
        summary["paraphrase_hit_rate"] = _interval(rate_interval(paraphrases, hits, weights))
    return summary


def _signature_report(rows: Sequence[PairRow]) -> tuple[dict[str, bool], dict[str, Any]]:
    reasons = {row.key: veto_reasons(row.stored, row.incoming) for row in rows}
    report: dict[str, Any] = {}
    for source in dict.fromkeys(row.source for row in rows):
        own = [row for row in rows if row.source == source]
        report[source] = {
            **_summary(own, {row.key: not reasons[row.key] for row in own}, None),
            "veto_reasons_on_paraphrases": dict(
                Counter(
                    reason
                    for row in own
                    if row.category == "paraphrase"
                    for reason in reasons[row.key]
                ).most_common()
            ),
        }
    return {key: not found for key, found in reasons.items()}, report


def _scorer_report(
    cfg: StudyConfig,
    rows: Sequence[PairRow],
    scores: Mapping[str, float],
    compatible: Mapping[str, bool],
    weights: GroupWeights,
    *,
    untuned: bool,
) -> dict[str, Any]:
    pool = [row for row in rows if row.source == "pool"]
    outside = {
        source: [row for row in rows if row.source == source]
        for source in dict.fromkeys(row.source for row in rows)
        if source != "pool"
    }
    folds = assign_folds(pool, k=cfg.folds, seed=cfg.seed)
    ranked = [row for row in pool if row.category != "ascii_mixed"]
    report: dict[str, Any] = {"auroc": _interval(auroc_interval(ranked, scores, weights))}
    passed = [row for row in pool if row.positive or compatible[row.key]]
    for name, share in OPERATING_POINTS.items():
        hits = cross_validated_hits(pool, scores, folds, allowed_share=share)
        limit = strict_threshold(
            [scores[r.key] for r in pool if not r.positive], allowed_share=share
        )
        both_limits = fold_thresholds(passed, scores, folds, allowed_share=share)
        both_limit = strict_threshold(
            [scores[r.key] for r in passed if not r.positive], allowed_share=share
        )
        both = {
            r.key: compatible[r.key] and scores[r.key] > both_limits[folds[r.group]] for r in pool
        }
        report[name] = {
            "pool": _summary(pool, hits, weights),
            "threshold": limit,
            "outside": {
                source: _summary(own, {r.key: scores[r.key] > limit for r in own}, None)
                for source, own in outside.items()
            },
            "with_signature": {
                "pool": _summary(pool, both, weights),
                "outside": {
                    source: _summary(
                        own,
                        {r.key: compatible[r.key] and scores[r.key] > both_limit for r in own},
                        None,
                    )
                    for source, own in outside.items()
                },
            },
        }
    if untuned:
        report["untuned"] = {
            "pool": _summary(pool, {r.key: scores[r.key] > 0.0 for r in pool}, weights),
            "outside": {
                source: _summary(own, {r.key: scores[r.key] > 0.0 for r in own}, None)
                for source, own in outside.items()
            },
        }
    main = report["no_false_hit"]["pool"]
    report["suitable"] = is_suitable(
        main["false_hits"], main["traps"], main["paraphrase_hit_rate"]["value"]
    )
    return report


def retrieval_report(
    rows: Sequence[PairRow], vectors: Mapping[str, Vector]
) -> dict[str, dict[str, float]]:
    """Share of paraphrases whose own stored message is among the nearest 1, 3 and 5."""
    pool = [row for row in rows if row.source == "pool"]
    stored = list(dict.fromkeys(row.stored for row in pool))
    matrix = np.stack([vectors[text] for text in stored])
    ranks: dict[str, list[int]] = defaultdict(list)
    for row in pool:
        if row.positive:
            similarity = matrix @ vectors[row.incoming]
            own = similarity[stored.index(row.stored)]
            ranks[row.variant].append(1 + int(np.sum(similarity > own)))
    return {
        variant: {str(k): sum(rank <= k for rank in found) / len(found) for k in RECALL_AT}
        for variant, found in sorted(ranks.items())
    }


def end_to_end_report(
    cfg: StudyConfig,
    rows: Sequence[PairRow],
    scores: Mapping[str, float],
    records: Sequence[Mapping[str, Any]],
    *,
    top_k: int,
) -> dict[str, Any]:
    """Serve the first accepted of the `top_k` nearest messages, with the fold thresholds.

    Two topics can store the same message, and a trap can repeat another topic's message word for
    word. Served messages are therefore compared by their text, not by their topic.
    """
    pool = [row for row in rows if row.source == "pool"]
    message = {row.group: row.stored for row in pool}
    folds = assign_folds(pool, k=cfg.folds, seed=cfg.seed)
    by_key = {row.key: row for row in pool}
    found: dict[str, dict[str, float]] = defaultdict(dict)
    order: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for record in records:
        key, rank, group = record["key"].split("|")
        found[key][group] = float(record["score"])
        order[key].append((int(rank), group))
    asked = [row for row in pool if row.category != "ascii_mixed"]
    if {row.key for row in asked} != set(order):
        raise ValueError("The candidate scores do not cover the pool")
    candidates = {
        key: [group for _, group in sorted(ranked)][:top_k] for key, ranked in order.items()
    }
    report = {}
    for name, share in OPERATING_POINTS.items():
        limits = fold_thresholds(pool, scores, folds, allowed_share=share)

        def accept(query: str, group: str, limits: Mapping[int, float] = limits) -> bool:
            return found[query][group] > limits[folds[by_key[query].group]]

        chosen = first_accepted(candidates, accept)
        served = {key: None if group is None else message[group] for key, group in chosen.items()}
        calls = [
            next(
                (rank for rank, group in enumerate(groups, 1) if group == chosen[key]), len(groups)
            )
            for key, groups in candidates.items()
        ]
        paraphrases = [row for row in asked if row.positive]
        traps = [row for row in asked if not row.positive]
        wrong_topic = [r for r in asked if served[r.key] not in (None, r.stored, r.incoming)]
        false_hits = sum(served[r.key] not in (None, r.incoming) for r in traps)
        report[name] = {
            "paraphrases": len(paraphrases),
            "paraphrase_hits": sum(served[r.key] == r.stored for r in paraphrases),
            "traps": len(traps),
            "false_hits_on_traps": false_hits,
            "false_hit_upper": upper_bound(false_hits, len(traps)),
            "calls_per_message": float(np.mean(calls)),
            "wrong_topic_served": len(wrong_topic),
            "wrong_topic_pairs": [[r.incoming, served[r.key]] for r in wrong_topic],
        }
    return report


def border_report(
    dropped: Sequence[Mapping[str, Any]],
    scores: Mapping[str, Mapping[str, float]],
    limits: Mapping[str, Mapping[str, float]],
) -> dict[str, dict[str, dict[str, int]]]:
    """Count the accepted pairs among those the blind check removed, by intent and blind answer."""
    result = {}
    for scorer, values in scores.items():
        table: dict[str, Counter[str]] = defaultdict(Counter)
        for pair in dropped:
            row = table[f"{pair['label']}/{pair['blind_answer']}"]
            row["pairs"] += 1
            for point, limit in limits[scorer].items():
                row[point] += values[f"dropped/{pair['pair_id']}"] > limit
        result[scorer] = {kind: dict(row) for kind, row in sorted(table.items())}
    return result


def latency_report(
    cfg: StudyConfig, records: Sequence[Mapping[str, Any]]
) -> dict[str, dict[str, float]]:
    """Latency percentiles and the mean price of one call."""
    report = {}
    for scorer in dict.fromkeys(record["scorer"] for record in records):
        own = [record for record in records if record["scorer"] == scorer]
        spec = cfg.scorers[scorer]
        listed = [
            (spec.price_in * r["tokens_in"] + spec.price_out * r["tokens_out"]) / 1e6 for r in own
        ]
        times = np.array([record["latency_ms"] for record in own])
        report[scorer] = {
            "calls": len(own),
            "p50_ms": float(np.percentile(times, 50)),
            "p95_ms": float(np.percentile(times, 95)),
            "retried_calls": sum(record["retries"] > 0 for record in own),
            "list_price_cr": float(np.mean(listed)),
            "with_minimum_charge_cr": float(np.mean([max(p, MINIMUM_CHARGE_CR) for p in listed])),
        }
    return report


def recommend(
    cfg: StudyConfig, scorers: Mapping[str, Mapping[str, Any]], latency: Mapping[str, Any]
) -> str | None:
    """Apply the protocol's table: embedding first, then the fastest suitable verifier."""
    suitable = [name for name, report in scorers.items() if report["suitable"]]
    embeddings = [name for name in suitable if cfg.scorers[name].kind == "embedding"]
    if embeddings:
        return embeddings[0]
    return min(suitable, key=lambda name: float(latency[name]["p95_ms"]), default=None)


def analyze(cfg: StudyConfig, rows: Sequence[PairRow], out_dir: Path) -> dict[str, Any]:
    """Build the whole report from the files written by the scoring script."""
    scores = scores_by_scorer(read_records(out_dir / "scores.jsonl"), rows)
    weights = group_weights([r for r in rows if r.source == "pool"], n=cfg.bootstrap, seed=cfg.seed)
    compatible, signature = _signature_report(rows)
    scorers = {
        name: _scorer_report(
            cfg, rows, values, compatible, weights, untuned=cfg.scorers[name].kind == "chat"
        )
        for name, values in scores.items()
    }
    latency = latency_report(cfg, read_records(out_dir / "latency.jsonl"))
    candidates: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in read_records(out_dir / "candidates.jsonl"):
        candidates[record["scorer"]].append(record)
    return {
        "experiment_id": cfg.experiment_id,
        "pairs": {
            source: dict(Counter(row.category for row in rows if row.source == source))
            for source in dict.fromkeys(row.source for row in rows)
        },
        "signature_v2": signature,
        "scorers": scorers,
        "latency": latency,
        "recommended": recommend(cfg, scorers, latency) if latency else None,
        "retrieval": {
            name: retrieval_report(rows, load_vectors(out_dir / f"vectors-{name}.npz"))
            for name, spec in cfg.scorers.items()
            if spec.kind == "embedding" and name in scores
        },
        **{
            title: {
                name: end_to_end_report(cfg, rows, scores[name], records, top_k=top_k)
                for name, records in candidates.items()
            }
            for title, top_k in (
                ("end_to_end", cfg.end_to_end_top_k),
                ("end_to_end_nearest_only", 1),  # added after the protocol
            )
        },
    }


def _border(args: argparse.Namespace) -> dict[str, Any]:
    scorers = json.loads(args.analysis.read_text(encoding="utf-8"))["scorers"]
    scores = scores_by_scorer(read_records(args.scores), load_pairs("dropped", args.dropped))
    limits = {
        # a yes that is likelier than a no has log-odds above zero
        name: {point: float(scorers[name][point]["threshold"]) for point in OPERATING_POINTS}
        | {"untuned": 0.0}
        for name in scores
    }
    return border_report(read_records(args.dropped), scores, limits)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    study = commands.add_parser("analyze", allow_abbrev=False)
    study.add_argument("--config", type=Path, required=True)
    study.add_argument("--pairs", nargs="+", required=True, metavar="SOURCE=PATH")
    study.add_argument("--scores-dir", type=Path, required=True)
    study.add_argument("--out", type=Path, required=True)
    border = commands.add_parser("border", allow_abbrev=False)
    border.add_argument("--dropped", type=Path, required=True)
    border.add_argument("--scores", type=Path, required=True)
    border.add_argument("--analysis", type=Path, required=True)
    border.add_argument("--out", type=Path, required=True)
    folds = commands.add_parser("folds", allow_abbrev=False)
    folds.add_argument("--config", type=Path, required=True)
    folds.add_argument("--pool", type=Path, required=True)
    folds.add_argument("--scores-dir", type=Path, required=True)
    folds.add_argument("--splits", type=int, default=1000)
    folds.add_argument("--out", type=Path, required=True)
    size = commands.add_parser("size", allow_abbrev=False)
    size.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "size":
            result: Any = size_table(SIZES, TRUE_RATES)
        elif args.command == "border":
            result = _border(args)
        elif args.command == "folds":
            pool = load_pairs("pool", args.pool)
            by_scorer = scores_by_scorer(read_records(args.scores_dir / "scores.jsonl"), pool)
            k = load_study_config(args.config).folds
            result = {
                name: fold_sensitivity(pool, scores, k=k, seeds=range(args.splits))
                for name, scores in by_scorer.items()
            }
        else:
            rows = [
                row
                for item in args.pairs
                for row in load_pairs(item.partition("=")[0], Path(item.partition("=")[2]))
            ]
            result = analyze(load_study_config(args.config), rows, args.scores_dir)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    except (OSError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
