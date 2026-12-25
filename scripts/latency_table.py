"""Latency of the RQ1 policies on validation, from the stored response times.

Not the planned load test: the answers come from a shared server with at most two requests at a
time. Rules: docs/superpowers/specs/2026-12-25-recorded-latency-design.md
"""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt
from scripts.faz1_package_baseline import macro_scale, select_package_rule
from scripts.faz1_val_analysis import (
    REPEATS,
    _create_out_dirs,
    add_routing_inputs,
    build_store_context,
    evaluates_test,
    load_trainval_items,
    read_jsonl,
)
from scripts.rq1_table import B1, ORDER, PREDICTED, RULE, USES_EMBEDDING, Paths, write_csv

from sayzek.router.types import DEFAULT_TIER_ORDER
from sayzek.sim.splits import connected_component_ids

logger = logging.getLogger(__name__)

type Floats = npt.NDArray[np.float64]

P50, P95 = 0.50, 0.95
EMBEDDING_S = 0.35179  # mean of the 0.8 measurement of `qwen3-embedding-8b` (ADR-003)
CASCADE = "B4_cascade"
SEED = 42


def weighted_percentile(values: Floats, weights: Floats, level: float) -> float:
    """The smallest value that covers at least `level` of the total weight."""
    order = np.argsort(values, kind="stable")
    covered = np.cumsum(weights[order])
    position = int(np.searchsorted(covered, level * covered[-1] * (1.0 - 1e-12)))
    return float(values[order][position])


def verdict(low: float, high: float) -> str:
    """Whether the P95 of the policy is no longer than that of `always large`."""
    if high <= 0.0:
        return "holds"
    return "fails" if low > 0.0 else "unclear"


def main(argv: Sequence[str] | None = None) -> int:
    """Write one row per policy, and for the cascade one per group of requests."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    add_routing_inputs(parser)
    parser.add_argument("--routing-dir", type=Path, required=True)
    parser.add_argument("--resamples", type=int, default=10_000)
    args = parser.parse_args(argv)
    if evaluates_test(args.split_manifest):
        raise ValueError("This table describes validation; it does not need the test split")
    train_all, val_all = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    labeled = {r["item_id"]: r for r in read_jsonl(args.labels) if r["status"] == "labeled"}
    train = [it for it in train_all if it.item_id in labeled]
    val = [it for it in val_all if it.item_id in labeled]
    ctx = build_store_context(args.config, args.models, args.store)
    seconds = {
        (it.item_id, tier, repeat): ctx.record(it, tier, repeat).latency_ms / 1000.0
        for it in val
        for tier in DEFAULT_TIER_ORDER
        for repeat in REPEATS
    }
    repeats = {key: row["repeat_scores_by_tier"] for key, row in labeled.items()}
    rule = select_package_rule(train, repeats)
    saved = json.loads((args.routing_dir / "router" / "val_decisions.json").read_text("utf-8"))
    by_rule = {it.item_id: [rule[it.package]] for it in val}
    found: dict[str, Paths] = {
        **saved,
        "always_medium": {it.item_id: ["medium"] for it in val},
        RULE: by_rule,
        # On validation the predicted task type leads to the same tiers (RQ1 table, agreement).
        PREDICTED: by_rule,
    }
    policies = {name: found[name] for name in ORDER if name in found}

    scale = np.array(macro_scale(val))
    components = connected_component_ids(val)
    names = sorted({components[it.item_id] for it in val})
    member = np.array([names.index(components[it.item_id]) for it in val])
    draws = np.random.default_rng(SEED).multinomial(
        len(names), np.full(len(names), 1.0 / len(names)), size=args.resamples
    )

    def times(name: str, paths: Paths) -> tuple[Floats, npt.NDArray[np.intp]]:
        """Seconds of every request and the question behind it."""
        used = REPEATS[:1] if name == CASCADE else REPEATS
        extra = EMBEDDING_S if name in USES_EMBEDDING else 0.0
        rows = [
            (extra + sum(seconds[it.item_id, tier, repeat] for tier in paths[it.item_id]), index)
            for repeat in used
            for index, it in enumerate(val)
        ]
        return np.array([row[0] for row in rows]), np.array([row[1] for row in rows])

    def resampled(values: Floats, questions: npt.NDArray[np.intp]) -> Floats:
        order = np.argsort(values, kind="stable")
        ordered, asked = values[order], questions[order]
        result = np.empty(args.resamples)
        for number, draw in enumerate(draws):
            covered = np.cumsum((draw[member] * scale)[asked])
            result[number] = ordered[np.searchsorted(covered, P95 * covered[-1] * (1.0 - 1e-12))]
        return result

    large_times = times(B1, policies[B1])
    large_p95 = weighted_percentile(large_times[0], scale[large_times[1]], P95)
    large_draws = resampled(*large_times)
    table: list[list[str | int | float | None]] = []
    for name, paths in policies.items():
        values, questions = times(name, paths)
        retried = np.array([len(paths[val[index].item_id]) > 1 for index in questions])
        groups: Mapping[str, npt.NDArray[np.bool_]] = {"all": np.ones(len(values), dtype=bool)}
        if name == CASCADE:
            groups = {**groups, "not_escalated": ~retried, "escalated": retried}
        for group, mask in groups.items():
            if not mask.any():
                continue
            own, asked = values[mask], questions[mask]
            p50, p95 = (weighted_percentile(own, scale[asked], level) for level in (P50, P95))
            row: list[str | int | float | None] = [name, group, len(own), p50, p95]
            if name == B1:
                table.append([*row, None, None, None, ""])
                continue
            low, high = np.quantile(resampled(own, asked) - large_draws, [0.025, 0.975])
            table.append(
                [*row, p95 - large_p95, float(low), float(high), verdict(float(low), float(high))]
            )
    _create_out_dirs(args.out_dir, ("",))
    write_csv(
        args.out_dir / "latency.csv",
        ["policy", "group", "requests", "p50_s", "p95_s"]
        + ["p95_minus_b1_s", "ci_low", "ci_high", "verdict"],
        table,
    )
    logger.info("Latency of %d policies on %d questions", len(policies), len(val))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
