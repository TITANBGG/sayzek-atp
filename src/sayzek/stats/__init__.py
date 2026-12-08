"""Statistical hypothesis testing and power analysis utilities."""

from sayzek.stats.agreement import cohen_kappa, spearman_correlation, weighted_cohen_kappa
from sayzek.stats.intervals import wilson_ci
from sayzek.stats.power import (
    DeffBudgetRow,
    OracleBudgetEstimate,
    PowerAnalysisResult,
    anova_icc,
    build_deff_budget_grid,
    design_effect,
    estimate_oracle_budget,
    paired_non_inferiority_power,
)
from sayzek.stats.tests import (
    BootstrapResult,
    McNemarResult,
    holm_correction,
    mcnemar_test,
    paired_bootstrap_ci,
)

__all__ = [
    "BootstrapResult",
    "DeffBudgetRow",
    "McNemarResult",
    "OracleBudgetEstimate",
    "PowerAnalysisResult",
    "anova_icc",
    "build_deff_budget_grid",
    "cohen_kappa",
    "design_effect",
    "estimate_oracle_budget",
    "holm_correction",
    "mcnemar_test",
    "paired_bootstrap_ci",
    "paired_non_inferiority_power",
    "spearman_correlation",
    "weighted_cohen_kappa",
    "wilson_ci",
]
