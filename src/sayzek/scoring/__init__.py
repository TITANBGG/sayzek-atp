"""Task scoring utilities (Turkish EM/F1, numeric tolerance, state_match, macro averaging)."""

from sayzek.scoring.metrics import (
    exact_label_score,
    macro_weighted_score,
    numeric_tolerance_score,
    parse_turkish_number,
    turkish_exact_match,
    turkish_token_f1,
)
from sayzek.scoring.state_match import (
    StateMatchResult,
    evaluate_state_match,
    state_match_score,
)

SCORER_VERSION = "v1.1"

__all__ = [
    "SCORER_VERSION",
    "StateMatchResult",
    "evaluate_state_match",
    "exact_label_score",
    "macro_weighted_score",
    "numeric_tolerance_score",
    "parse_turkish_number",
    "state_match_score",
    "turkish_exact_match",
    "turkish_token_f1",
]
