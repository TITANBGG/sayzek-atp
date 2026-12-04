"""K3 final test-set sizing from the Faz 1 `val` split (PREREG section 4b/4c, Faz 1.1)."""

import math
import sys
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from sayzek.scoring.oracle import threshold_for_scorer
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.splits import connected_component_ids
from sayzek.stats import anova_icc, paired_non_inferiority_power

ICC_FLOOR = 0.25
TEST_FRACTION = 0.40


@dataclass(frozen=True)
class FinalTestSizeDecision:
    """Inputs and outcome of the K3 rule, recorded verbatim in PREREG before the test run."""

    n_val: int
    n_components: int
    mean_cluster_size: float
    icc_val: float
    icc_used: float
    design_effect: float
    discordance_rate: float
    paired_sd_points: float
    required_test_size: int
    total_dataset_size: int
    reporting_mode: str


def final_test_size_from_val(
    val_items: Sequence[RouteItem],
    small_scores: Sequence[float],
    large_scores: Sequence[float],
    *,
    margin_points: float = 3.0,
    alpha: float = 0.05,
    power: float = 0.80,
    min_test_size: int = 400,
    planned_test_size: int | None = None,
    icc_floor: float = ICC_FLOOR,
    test_fraction: float = TEST_FRACTION,
) -> FinalTestSizeDecision:
    """Apply the K3 rule to oracle scores on `val`.

    `ICC_val` is the ANOVA ICC(1) of the per-item paired difference (small minus large score)
    over connected components; `m` is the mean component size on `val`; the design effect uses
    `max(ICC_val, icc_floor)`. Scores are aligned with `val_items` by position.

    Discordance uses each item's own oracle threshold (`threshold_for_scorer`), so `em_f1`
    scores of 80-99 count as correct (AUD-RES-04). `planned_test_size` is the test size the
    plan can afford; `None` means the K3 rule itself fixes the test size at the requirement,
    so the reporting mode is non-inferiority by construction.
    """
    if not val_items or len(val_items) != len(small_scores) or len(val_items) != len(large_scores):
        msg = "val_items, small_scores and large_scores must be non-empty and aligned"
        raise ValueError(msg)

    component_ids = connected_component_ids(val_items)
    clusters: dict[int, list[float]] = defaultdict(list)
    for item, small, large in zip(val_items, small_scores, large_scores, strict=True):
        clusters[component_ids[item.item_id]].append(float(small) - float(large))

    icc_val = anova_icc(list(clusters.values()))
    icc_used = max(icc_val, icc_floor)
    mean_cluster_size = len(val_items) / len(clusters)
    thresholds = [threshold_for_scorer(item.scorer_type) for item in val_items]
    # The required size does not depend on `planned_test_size`; without a plan cap, K3 sets
    # the test size to the requirement, which an unbounded plan expresses.
    result = paired_non_inferiority_power(
        small_scores,
        large_scores,
        margin_points=margin_points,
        alpha=alpha,
        power=power,
        correct_thresholds=thresholds,
        planned_test_size=planned_test_size if planned_test_size is not None else sys.maxsize,
        min_test_size=min_test_size,
        icc=icc_used,
        mean_cluster_size=mean_cluster_size,
    )
    required = result.recommended_test_size
    return FinalTestSizeDecision(
        n_val=len(val_items),
        n_components=len(clusters),
        mean_cluster_size=mean_cluster_size,
        icc_val=icc_val,
        icc_used=icc_used,
        design_effect=result.design_effect,
        discordance_rate=result.discordance_rate,
        paired_sd_points=result.paired_sd_points,
        required_test_size=required,
        total_dataset_size=math.ceil(required / test_fraction),
        reporting_mode=result.reporting_mode,
    )
