"""Statistical hypothesis testing and power analysis utilities."""

from sayzek.stats.power import (
    OracleBudgetEstimate,
    PowerAnalysisResult,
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
    "McNemarResult",
    "OracleBudgetEstimate",
    "PowerAnalysisResult",
    "estimate_oracle_budget",
    "holm_correction",
    "mcnemar_test",
    "paired_bootstrap_ci",
    "paired_non_inferiority_power",
]
