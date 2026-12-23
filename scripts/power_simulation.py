"""Coverage, power and size of the planned RQ1 test, simulated from train and validation.

The test split is run once, so the interval method, the number of answers per question and the
number of questions must be settled before. Components are drawn with replacement per package from
the scored train/val questions, whose true difference is known. Rules and purpose:
docs/superpowers/specs/2026-12-23-test-design-design.md. Offline; the test split is not read.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np
import numpy.typing as npt
from scripts.faz1_package_baseline import RepeatScores, select_package_rule
from scripts.faz1_router_auroc import GRID, fit_candidate, load_training
from scripts.faz1_router_improvement import build_grouped_folds
from scripts.faz1_val_analysis import add_routing_inputs, load_trainval_items, read_jsonl

from sayzek.router.types import load_tier_capabilities
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.baselines import binary_auroc
from sayzek.sim.cost import PREREG_TRAFFIC_WEIGHTS, restrict_weights
from sayzek.sim.sizing import final_test_size_from_val
from sayzek.sim.splits import connected_component_ids

logger = logging.getLogger(__name__)

FloatArray = npt.NDArray[np.float64]
Interval = tuple[FloatArray, FloatArray]  # lower and upper bound per data set
Z_975 = NormalDist().inv_cdf(0.975)
MARGIN_POINTS = 3.0
ROUTER_CANDIDATE = 26
# Components of the test split per package (T03 report); the split itself stays closed.
TEST_COMPONENTS = {
    "extraction": 81,
    "numeric": 33,
    "classification": 49,
    "agent": 33,
    "comparison": 65,
}
SIZE_FACTORS = (1.0, 1.5, 2.0, 3.0, 4.0)
TRUE_DIFFERENCES = (-1.0, 0.0, 1.0)
BATCH = 250  # data sets simulated at once


@dataclass(frozen=True)
class Stratum:
    """Components of one package: summed difference per repeat, and number of questions."""

    weight: float
    sums: FloatArray  # (components, repeats)
    sizes: FloatArray  # (components,)


@dataclass(frozen=True)
class Sample:
    """Drawn components of one package, one row per simulated data set."""

    weight: float
    sums: FloatArray  # (data sets, components)
    sizes: FloatArray  # (data sets, components)


def build_strata(
    items: Sequence[RouteItem], scores: RepeatScores, choices: Mapping[str, str]
) -> dict[str, Stratum]:
    """Sum `large minus policy` per component and repeat; components stay within one package."""
    component_ids = connected_component_ids(items)
    groups: dict[str, dict[int, list[FloatArray]]] = defaultdict(lambda: defaultdict(list))
    package_of: dict[int, str] = {}
    for it in items:
        component = component_ids[it.item_id]
        if package_of.setdefault(component, it.package) != it.package:
            msg = f"The component of {it.item_id} spans two packages"
            raise ValueError(msg)
        by_tier = scores[it.item_id]
        difference = np.subtract(by_tier["large"], by_tier[choices[it.item_id]], dtype=np.float64)
        groups[it.package][component].append(difference)
    weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, groups)
    return {
        package: Stratum(
            weight=weights[package],
            sums=np.array([np.sum(rows, axis=0) for rows in components.values()]),
            sizes=np.array([float(len(rows)) for rows in components.values()]),
        )
        for package, components in groups.items()
    }


def planned_test(strata: Mapping[str, Stratum]) -> dict[str, int]:
    """Components of the test split, for the packages that have scores."""
    return {package: k for package, k in TEST_COMPONENTS.items() if package in strata}


def macro_difference(strata: Mapping[str, Stratum]) -> float:
    """Traffic-weighted difference of the whole population, averaged over the repeats."""
    return float(sum(s.weight * s.sums.mean(axis=1).sum() / s.sizes.sum() for s in strata.values()))


# --- Intervals ---------------------------------------------------------------------


def bootstrap_draws(components: int, resamples: int, rng: np.random.Generator) -> FloatArray:
    """How often each component is drawn, one column per resample.

    All data sets share the draws, as they do in the registered bootstrap with its fixed seed.
    """
    share = np.full(components, 1.0 / components)
    return rng.multinomial(components, share, size=resamples).astype(np.float64).T


def _percentiles(means: FloatArray) -> Interval:
    low, high = np.percentile(means, [2.5, 97.5], axis=1)
    return low, high


def pooled_intervals(
    sample: Sequence[Sample], draws: FloatArray, *, margin: float
) -> tuple[Interval, Interval]:
    """M0, the registered method: draw all components from one pool.

    The second interval belongs to the same data with every difference `margin` points higher. It
    is not a plain shift, because the package mix changes from resample to resample.
    """
    questions = np.sum([s.sizes.sum(axis=1) for s in sample], axis=0)
    scales = [(questions * s.weight / s.sizes.sum(axis=1))[:, None] for s in sample]
    drawn = np.hstack([s.sizes for s in sample]) @ draws
    sums = np.hstack([f * s.sums for f, s in zip(scales, sample, strict=True)])
    ones = np.hstack([f * s.sizes for f, s in zip(scales, sample, strict=True)])
    means = sums @ draws / drawn
    return _percentiles(means), _percentiles(means + margin * (ones @ draws / drawn))


def stratified_interval(sample: Sequence[Sample], draws: Sequence[FloatArray]) -> Interval:
    """M1: draw the components of each package among themselves."""
    parts = [
        s.weight * (s.sums @ own) / (s.sizes @ own) for s, own in zip(sample, draws, strict=True)
    ]
    return _percentiles(np.sum(parts, axis=0))


def _t_975(df: FloatArray) -> FloatArray:
    """Quantiles of Student's t (Abramowitz and Stegun 26.7.5); exact to 1e-6 from 30 df on."""
    z = Z_975
    terms = (
        (z**3 + z) / 4,
        (5 * z**5 + 16 * z**3 + 3 * z) / 96,
        (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / 384,
        (79 * z**9 + 776 * z**7 + 1482 * z**5 - 1920 * z**3 - 945 * z) / 92160,
    )
    series: FloatArray = z + np.sum([term / df ** (k + 1) for k, term in enumerate(terms)], axis=0)
    return series


def t_interval(sample: Sequence[Sample]) -> Interval:
    """M2: cluster-robust variance per package, combined with Satterthwaite degrees of freedom."""
    means, variances, df_terms = [], [], []
    for s in sample:
        k = s.sizes.shape[1]
        total = s.sizes.sum(axis=1)
        mean = s.sums.sum(axis=1) / total
        residuals = s.sums - mean[:, None] * s.sizes
        variance = s.weight**2 * k / (k - 1) * (residuals**2).sum(axis=1) / total**2
        means.append(s.weight * mean)
        variances.append(variance)
        df_terms.append(variance**2 / (k - 1))
    centre, spread = np.sum(means, axis=0), np.sum(variances, axis=0)
    terms = np.sum(df_terms, axis=0)
    df = np.divide(spread**2, terms, out=np.full_like(spread, np.inf), where=terms > 0.0)
    margin = _t_975(df) * np.sqrt(spread)
    return centre - margin, centre + margin


# --- Simulation --------------------------------------------------------------------


def _draw(
    strata: Mapping[str, Stratum],
    counts: Mapping[str, int],
    repeats: int,
    data_sets: int,
    rng: np.random.Generator,
) -> list[Sample]:
    """Draw data sets whose true macro difference is zero."""
    centre = macro_difference(strata)
    sample = []
    for package, stratum in strata.items():
        rows = rng.integers(0, len(stratum.sizes), (data_sets, counts[package]))
        if repeats == 1:
            sums = stratum.sums[rows, rng.integers(0, stratum.sums.shape[1], rows.shape)]
        else:
            sums = stratum.sums.mean(axis=1)[rows]
        sizes = stratum.sizes[rows]
        sample.append(Sample(stratum.weight, sums - centre * sizes, sizes))
    return sample


def simulate(
    strata: Mapping[str, Stratum],
    counts: Mapping[str, int],
    *,
    repeats: int,
    n_sims: int,
    n_resamples: int,
    margin: float,
    seed: int,
) -> dict[str, dict[str, float]]:
    """Coverage, power at a true difference of zero, and wrong passes at the margin."""
    rng = np.random.default_rng(seed)
    pooled = bootstrap_draws(sum(counts.values()), n_resamples, rng)
    own = [bootstrap_draws(counts[package], n_resamples, rng) for package in strata]
    at_zero: dict[str, list[Interval]] = defaultdict(list)
    at_margin: dict[str, list[Interval]] = defaultdict(list)
    for start in range(0, n_sims, BATCH):
        sample = _draw(strata, counts, repeats, min(BATCH, n_sims - start), rng)
        zero, shifted = pooled_intervals(sample, pooled, margin=margin)
        at_zero["M0"].append(zero)
        at_margin["M0"].append(shifted)
        for name, (low, high) in (
            ("M1", stratified_interval(sample, own)),
            ("M2", t_interval(sample)),
        ):
            at_zero[name].append((low, high))
            at_margin[name].append((low + margin, high + margin))
    result = {}
    for name, intervals in at_zero.items():
        low, high = np.hstack([np.stack(part) for part in intervals])
        upper_at_margin = np.concatenate([part[1] for part in at_margin[name]])
        result[name] = {
            "coverage": float(np.mean((low <= 0.0) & (high >= 0.0))),
            "power_at_zero": float(np.mean(high <= margin)),
            "false_pass_at_margin": float(np.mean(upper_at_margin <= margin)),
            "half_width": float(np.mean(high - low) / 2.0),
        }
    return result


def t_power(
    strata: Mapping[str, Stratum],
    counts: Mapping[str, int],
    *,
    repeats: int,
    n_sims: int,
    true_differences: Sequence[float] = (0.0,),
) -> dict[str, float]:
    """Share of simulated tests whose upper M2 bound stays within the margin."""
    _, high = t_interval(_draw(strata, counts, repeats, n_sims, np.random.default_rng(42)))
    return {str(d): float(np.mean(high + d <= MARGIN_POINTS)) for d in true_differences}


# --- Size --------------------------------------------------------------------------


def _component_variances(strata: Mapping[str, Stratum], repeats: int) -> dict[str, float]:
    """Weighted variance that one drawn component of a package contributes."""
    result = {}
    for package, s in strata.items():
        mean = s.sums.mean() / s.sizes.mean()
        residuals = s.sums - mean * s.sizes[:, None]
        if repeats != 1:
            residuals = residuals.mean(axis=1, keepdims=True)
        result[package] = float(s.weight**2 * (residuals**2).mean() / s.sizes.mean() ** 2)
    return result


def variance_share(
    strata: Mapping[str, Stratum], counts: Mapping[str, int], *, repeats: int
) -> dict[str, float]:
    """Share of each package in the variance of the macro difference."""
    parts = {p: v / counts[p] for p, v in _component_variances(strata, repeats).items()}
    total = sum(parts.values())
    return {package: part / total if total else 0.0 for package, part in parts.items()}


def components_for_target(
    strata: Mapping[str, Stratum],
    counts: Mapping[str, int],
    *,
    target_se: float,
    repeats: int,
) -> dict[str, int]:
    """Add components where one more question helps most until the standard error is reached."""
    variances = _component_variances(strata, repeats)
    needed = dict(counts)

    def gain_per_question(package: str) -> float:
        k = needed[package]
        size = float(strata[package].sizes.mean())
        return variances[package] * (1.0 / k - 1.0 / (k + 1)) / size

    while sum(variances[p] / needed[p] for p in needed) > target_se**2:
        needed[max(needed, key=gain_per_question)] += 1
    return needed


def targeted_growth(
    strata: Mapping[str, Stratum],
    counts: Mapping[str, int],
    *,
    power: float,
    repeats: int,
    n_sims: int,
) -> dict[str, Any]:
    """Cheapest extra components for a target power at a true difference of zero."""
    target_se = MARGIN_POINTS / (Z_975 + NormalDist().inv_cdf(power))
    grown = components_for_target(strata, counts, target_se=target_se, repeats=repeats)
    new = sum((grown[p] - counts[p]) * float(strata[p].sizes.mean()) for p in counts)
    return {
        "components": grown,
        "new_questions": round(new),
        "power": t_power(strata, grown, repeats=repeats, n_sims=n_sims)["0.0"],
    }


def formula_sizes(
    items: Sequence[RouteItem], scores: RepeatScores, choices: Mapping[str, str]
) -> dict[str, int]:
    """PREREG section 4c size of a policy versus large: registered alpha and the section 1 alpha."""
    policy = [scores[it.item_id][choices[it.item_id]][0] for it in items]
    large = [scores[it.item_id]["large"][0] for it in items]
    return {
        f"alpha_{alpha}": final_test_size_from_val(
            items, policy, large, alpha=alpha
        ).required_test_size
        for alpha in (0.05, 0.025)
    }


# --- Router decisions outside their training fold ----------------------------------

type Decisions = dict[str, tuple[str, float]]
_WORKER: dict[str, Any] = {}


def _load_worker(args: argparse.Namespace) -> None:
    """Load the training data once per process."""
    _WORKER["training"] = (*load_training(args), load_tier_capabilities(args.models))


def _cross_validate(seed: int) -> Decisions:
    """Decide every train question with a router that did not see its component."""
    train, contexts, labels, targets, tiers = _WORKER["training"]
    decisions: Decisions = {}
    for fold in build_grouped_folds(train, 5, seed):
        router = fit_candidate(
            GRID[ROUTER_CANDIDATE - 1],
            [train[i] for i in fold.train_indices],
            labels,
            targets,
            contexts,
            tiers,
        )
        for index in fold.validation_indices:
            item = train[index]
            if item.item_id in contexts:
                decision = router.score(item.prompt, contexts[item.item_id])
                decisions[item.item_id] = (decision.selected_tier, decision.small_sufficiency_score)
    return decisions


def _spread(values: Sequence[float]) -> dict[str, float]:
    return {
        "mean": float(np.mean(values)),
        "sd": float(np.std(values, ddof=1)),
        "min": float(min(values)),
        "max": float(max(values)),
    }


def stability_summary(
    items: Sequence[RouteItem],
    scores: RepeatScores,
    small_is_enough: Mapping[str, bool],
    runs: Mapping[int, Decisions],
) -> dict[str, Any]:
    """How much the same candidate changes when only the folds change (first repeat)."""
    counts = Counter(it.package for it in items)
    weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, counts)

    def macro(choices: Mapping[str, str]) -> float:
        return sum(
            weights[it.package] / counts[it.package] * scores[it.item_id][choices[it.item_id]][0]
            for it in items
        )

    large = macro({it.item_id: "large" for it in items})
    truth = [small_is_enough[it.item_id] for it in items]
    macros = [macro({key: row[0] for key, row in run.items()}) for run in runs.values()]
    aurocs = [binary_auroc(truth, [run[it.item_id][1] for it in items]) for run in runs.values()]
    shares = [sum(row[0] == "large" for row in run.values()) / len(run) for run in runs.values()]
    same = sum(len({run[it.item_id][0] for run in runs.values()}) == 1 for it in items)
    return {
        "questions": len(items),
        "seeds": sorted(runs),
        "macro": _spread(macros),
        "b1_minus_router": _spread([large - value for value in macros]),
        "auroc": _spread([value for value in aurocs if value is not None]),
        "large_share": _spread(shares),
        "same_decision_in_all_seeds": same / len(items),
    }


# --- Commands ----------------------------------------------------------------------


def _labelled(path: Path) -> tuple[dict[str, Any], dict[str, bool]]:
    rows = [row for row in read_jsonl(path) if row["status"] == "labeled"]
    scores = {row["item_id"]: row["repeat_scores_by_tier"] for row in rows}
    return scores, {row["item_id"]: row["oracle_label"] == "small" for row in rows}


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def cmd_decisions(args: argparse.Namespace) -> None:
    """Cross-validate candidate 26 with several fold seeds; the first seed is the search's own."""
    seeds = range(42, 42 + args.seeds)
    with ProcessPoolExecutor(args.workers, initializer=_load_worker, initargs=(args,)) as pool:
        runs = dict(zip(seeds, pool.map(_cross_validate, seeds), strict=True))
    train, _ = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    scores, small_is_enough = _labelled(args.labels)
    items = [it for it in train if it.item_id in scores]
    summary = stability_summary(items, scores, small_is_enough, runs)
    args.out_dir.mkdir(parents=True, exist_ok=False)
    _write_json(args.out_dir / "out_of_fold.json", {"decisions": runs[42], "stability": summary})
    logger.info("%s", json.dumps(summary, indent=1))


def _simulate_design(job: tuple[Mapping[str, Stratum], dict[str, int], int, int, int]) -> Any:
    strata, counts, repeats, n_sims, n_resamples = job
    return simulate(
        strata,
        counts,
        repeats=repeats,
        n_sims=n_sims,
        n_resamples=n_resamples,
        margin=MARGIN_POINTS,
        seed=42,
    )


def _power_by_size(strata: Mapping[str, Stratum], repeats: int, n_sims: int) -> dict[str, Any]:
    result = {}
    for factor in SIZE_FACTORS:
        counts = {p: round(factor * k) for p, k in planned_test(strata).items()}
        result[str(factor)] = {
            "components": sum(counts.values()),
            "questions": round(sum(k * float(strata[p].sizes.mean()) for p, k in counts.items())),
            "power": t_power(
                strata, counts, repeats=repeats, n_sims=n_sims, true_differences=TRUE_DIFFERENCES
            ),
        }
    return result


def cmd_simulate(args: argparse.Namespace) -> None:
    """Simulate the validation and test designs for the task-type rule and the router."""
    train, val = load_trainval_items(args.data, args.release_items_dir, args.split_manifest)
    scores, _ = _labelled(args.labels)
    fit = [it for it in train if it.item_id in scores]
    items = [it for it in (*train, *val) if it.item_id in scores]
    rule = select_package_rule(fit, scores)
    router = json.loads(args.out_of_fold.read_text(encoding="utf-8"))["decisions"]
    router |= json.loads(args.finalist.read_text(encoding="utf-8"))["decisions"]
    choices = {
        "rule": {it.item_id: rule[it.package] for it in items},
        "router": {it.item_id: router[it.item_id][0] for it in items},
    }
    populations = {
        policy: build_strata(items, scores, chosen) for policy, chosen in choices.items()
    }
    val_items = [it for it in val if it.item_id in scores]
    val_strata = {policy: build_strata(val_items, scores, c) for policy, c in choices.items()}
    designs = {
        "val": {package: len(s.sizes) for package, s in val_strata["rule"].items()},
        "test": planned_test(populations["rule"]),
    }
    keys = [(p, d, r) for p in populations for d in designs for r in (1, 3)]
    jobs = [(populations[p], designs[d], r, args.sims, args.resamples) for p, d, r in keys]
    with ProcessPoolExecutor(args.workers) as pool:
        intervals = list(pool.map(_simulate_design, jobs))
    small = {it.item_id: "small" for it in items}
    payload = {
        "labels": str(args.labels),
        "package_rule": rule,
        "designs": designs,
        "simulations": args.sims,
        "resamples": args.resamples,
        "intervals": [
            {"policy": p, "design": d, "repeats": r, "methods": row}
            for (p, d, r), row in zip(keys, intervals, strict=True)
        ],
        "formula_sizes": {
            policy: {
                "val": formula_sizes(val_items, scores, chosen),
                "train_and_val": formula_sizes(items, scores, chosen),
            }
            for policy, chosen in ({"always_small": small} | choices).items()
        },
        "policies": {
            policy: {
                "population_difference": macro_difference(strata),
                "power_by_size": {str(r): _power_by_size(strata, r, args.sims) for r in (1, 3)},
                "variance_share": {
                    str(r): variance_share(strata, designs["test"], repeats=r) for r in (1, 3)
                },
                "power_by_size_if_spread_is_like_val": _power_by_size(
                    val_strata[policy], 1, args.sims
                ),
                "targeted_growth": {
                    str(power): targeted_growth(
                        strata, designs["test"], power=power, repeats=1, n_sims=args.sims
                    )
                    for power in (0.8, 0.9)
                },
            }
            for policy, strata in populations.items()
        },
    }
    args.out_dir.mkdir(parents=True, exist_ok=False)
    _write_json(args.out_dir / "design.json", payload)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    decisions = commands.add_parser("decisions", help="Out-of-fold decisions and their stability.")
    add_routing_inputs(decisions)
    decisions.add_argument("--seeds", type=int, default=20)
    decisions.add_argument("--workers", type=int, default=6)
    decisions.set_defaults(run=cmd_decisions)
    design = commands.add_parser("simulate", help="Coverage, power and size of the designs.")
    add_routing_inputs(design)
    design.add_argument("--out-of-fold", type=Path, required=True)
    design.add_argument("--finalist", type=Path, required=True, help="Saved validation decisions")
    design.add_argument("--sims", type=int, default=20_000)
    design.add_argument("--resamples", type=int, default=10_000)
    design.add_argument("--workers", type=int, default=8)
    design.set_defaults(run=cmd_simulate)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.run(args)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
