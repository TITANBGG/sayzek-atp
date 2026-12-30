"""RQ3 cells under the design of PREREG section 8 note 9: helper costs, three links, 200 streams.

Replays stored train answers like `interaction_rehearsal.py`, whose streams and cells it uses, but
charges the embedding and verifier calls and separates two uncertainties: that of the streams and
that of the questions. Rules, fixed before the first run:
docs/superpowers/specs/2026-12-30-rq3-new-models-rehearsal-design.md
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.faz1_val_analysis import _add_common, load_trainval_items  # noqa: E402
from scripts.interaction_rehearsal import (  # noqa: E402
    REPEAT_RATES,
    Cells,
    FloatArray,
    IntArray,
    Pool,
    Setting,
    Skeleton,
    build_skeleton,
    draw_stream,
    interaction,
    load_pools,
    request_count,
    resample_components,
    run_cells,
)

from sayzek.sim.workload import WorkloadParams  # noqa: E402

logger = logging.getLogger(__name__)

LINKS = (-0.5, 0.0, 0.5)
MINIMUM_CHARGE = 1e-4  # CR; EVREN books at least this much per call


class Design(NamedTuple):
    """One line of the result."""

    pool: str
    setting: Setting = Setting()
    minimum_charge: bool = False
    router_first: bool = False


def designs() -> dict[str, Design]:
    """The main cells first, then the separate analyses."""
    found = {
        f"{router}/link{link:+.1f}": Design(f"{router}/cascade_off", Setting(link=link))
        for router in ("rule", "b3c")
        for link in LINKS
    }
    for router in ("rule", "b3c"):
        found[f"{router}/cascade_on"] = Design(f"{router}/cascade_on")
    found["rule/no_paraphrase_hits"] = Design("rule/cascade_off", Setting(paraphrase_hit=0.0))
    found["rule/all_paraphrase_hits"] = Design("rule/cascade_off", Setting(paraphrase_hit=1.0))
    found["rule/minimum_charge"] = Design("rule/cascade_off", minimum_charge=True)
    # Added after the first run had shown where the interaction comes from; exploratory.
    for link in LINKS:
        found[f"rule/router_first{link:+.1f}"] = Design(
            "rule/cascade_off", Setting(link=link), router_first=True
        )
    return found


def with_minimum_charge(pool: Pool) -> Pool:
    """Charge every call at least what EVREN books for one; a free router stays free."""
    assert pool.embed is not None and pool.verify is not None and pool.route is not None
    return replace(
        pool,
        cost=np.maximum(pool.cost, MINIMUM_CHARGE),
        embed=np.maximum(pool.embed, MINIMUM_CHARGE),
        verify=np.maximum(pool.verify, MINIMUM_CHARGE),
        route=np.where(pool.route > 0, np.maximum(pool.route, MINIMUM_CHARGE), 0.0),
    )


def _run(
    pool: Pool, skeleton: Skeleton, rows: IntArray, setting: Setting, rng: np.random.Generator
) -> Cells:
    stream = draw_stream(skeleton, pool, rows, rng, link=setting.link, false_hit=setting.false_hit)
    return run_cells(pool, stream, paraphrase_hit=setting.paraphrase_hit)


def _measures(cells: Cells, requests: int) -> FloatArray:
    """Interactions and the cache's net saving per 1,000 requests without and with the router."""
    total = cells.cost + cells.helper
    found = interaction(total, cells.score, requests=requests)
    saving = (total[0] - total[1]) * 1000.0 / requests
    models = interaction(cells.cost, cells.score, requests=requests)["percent_points"]
    return np.array([*found.values(), *saving, models])


MEASURES = (
    "cost_per_1000",
    "percent_points",
    "score_points",
    "net_saving",
    "net_saving_routed",
    "percent_points_models_only",  # what is left without the price of the helper calls
)


def summarise(
    pool: Pool,
    skeletons: Sequence[Skeleton],
    setting: Setting,
    *,
    seed: int,
    resamples: int,
    inner: int,
) -> dict[str, Any]:
    """Mean cells over the streams, with the uncertainty of the streams and of the questions."""
    requests = len(skeletons[0].kind)
    everything = np.arange(len(pool.easy))
    runs = [
        _run(pool, one, everything, setting, np.random.default_rng([seed, i]))
        for i, one in enumerate(skeletons)
    ]
    streams = np.array([_measures(run, requests) for run in runs])
    # One draw of the questions serves `inner` streams, so the streams' own noise mostly cancels.
    drawn = np.empty((resamples, len(MEASURES)))
    for b in range(resamples):
        rng = np.random.default_rng([seed, b, 1])
        most = max(one.n_new for one in skeletons[:inner])
        rows = resample_components(pool.component, rng, at_least=most)
        drawn[b] = np.mean(
            [_measures(_run(pool, one, rows, setting, rng), requests) for one in skeletons[:inner]],
            axis=0,
        )
    low, high = np.percentile(drawn, [2.5, 97.5], axis=0)
    half = 1.96 * streams.std(axis=0, ddof=1) / math.sqrt(len(streams))
    scale = 1000.0 / requests
    return {
        "model_cost_per_1000": (scale * np.mean([r.cost for r in runs], axis=0)).tolist(),
        "helper_cost_per_1000": (scale * np.mean([r.helper for r in runs], axis=0)).tolist(),
        "score": np.mean([r.score for r in runs], axis=0).tolist(),
        "hits_per_1000": (scale * np.mean([r.hits for r in runs], axis=0)).tolist(),
        "lookups_per_1000": scale * float(np.mean([r.lookups for r in runs])),
        "measures": {
            name: {
                "mean": float(streams[:, i].mean()),
                "stream_half_width": float(half[i]),
                "question_low": float(low[i]),
                "question_high": float(high[i]),
            }
            for i, name in enumerate(MEASURES)
        },
    }


def verdict(levels: Sequence[dict[str, Any]]) -> str:
    """Rule 1 of the protocol: the direction counts only if every repeat rate shows it."""
    found = [level["measures"]["percent_points"] for level in levels]
    if all(one["question_low"] > 0 for one in found):
        return "in the direction of the hypothesis"
    if all(one["question_high"] < 0 for one in found):
        return "against the hypothesis"
    return "not shown"


def simulate(args: argparse.Namespace) -> dict[str, Any]:
    """Run every design at the three registered repeat rates."""
    train, _ = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    pools, stored_answers = load_pools(args, train)
    size = len(next(iter(pools.values())).easy)
    requests = request_count(size)
    skeletons = {
        rate: [
            build_skeleton(
                WorkloadParams(requests, rate, 0.50, 1.0, 0.05, args.seed + i), pool_size=size
            )
            for i in range(args.streams)
        ]
        for rate in REPEAT_RATES
    }
    result: dict[str, Any] = {
        "test_split_read": False,
        "questions": size,
        "easy_questions": int(next(iter(pools.values())).easy.sum()),
        "requests": requests,
        "streams": args.streams,
        "stored_answers": stored_answers,
        "designs": {},
        "verdicts": {},
    }
    jobs = {}
    with ProcessPoolExecutor(max_workers=args.jobs) as workers:
        for name, design in designs().items():
            pool = pools[design.pool]
            if design.minimum_charge:
                pool = with_minimum_charge(pool)
            pool = replace(pool, router_first=design.router_first)
            for rate in REPEAT_RATES:
                jobs[name, rate] = workers.submit(
                    summarise,
                    pool,
                    skeletons[rate],
                    design.setting,
                    seed=args.seed,
                    resamples=args.resamples,
                    inner=args.inner,
                )
        for name in designs():
            levels = {f"{rate:.2f}": jobs[name, rate].result() for rate in REPEAT_RATES}
            result["designs"][name] = levels
            result["verdicts"][name] = verdict(list(levels.values()))
            logger.info("%s: %s", name, result["verdicts"][name])
    return result


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    _add_common(parser)
    parser.add_argument("--labels", type=Path, required=True, help="oracle_labels.jsonl")
    parser.add_argument("--decisions", type=Path, required=True, help="Out-of-fold decisions")
    parser.add_argument("--calibration", type=Path, required=True, help="calibration_report.json")
    parser.add_argument("--streams", type=int, default=200)
    parser.add_argument("--resamples", type=int, default=500)
    parser.add_argument("--inner", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--jobs", type=int, default=4, help="Processes; the result is the same")
    args = parser.parse_args(argv)
    out: Path = args.out_dir / "rq3.json"
    if out.exists():
        logger.error("%s exists", out)
        return 1
    found = simulate(args)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(found, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
