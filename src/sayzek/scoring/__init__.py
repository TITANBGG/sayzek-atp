"""Task scoring utilities (Turkish EM/F1, numeric tolerance, state_match, macro averaging)."""

from sayzek.scoring.judge import (
    FORBIDDEN_JUDGE_FAMILIES,
    JUDGE_PROMPT_VERSION,
    CriterionVerdict,
    JudgeBackend,
    JudgeIndependenceError,
    JudgeInput,
    JudgeParseError,
    JudgePrompt,
    JudgeRawResponse,
    JudgeResult,
    RubricJudge,
    assert_independent_judge_model,
    build_judge_prompt,
    parse_judge_json,
)
from sayzek.scoring.metrics import (
    exact_label_score,
    macro_weighted_score,
    numbered_options_from_prompt,
    numeric_tolerance_score,
    parse_turkish_number,
    turkish_exact_match,
    turkish_token_f1,
)
from sayzek.scoring.state_match import (
    AgentScoringMode,
    StateMatchResult,
    evaluate_first_step_match,
    evaluate_state_match,
    first_step_match_score,
    state_match_score,
)

# v1.4 (2026-12-10): `label` accepts answers naming a numbered option by its number (owner
# decision A, before any test run; docs/metrics.md §1).
SCORER_VERSION = "v1.4"

__all__ = [
    "FORBIDDEN_JUDGE_FAMILIES",
    "JUDGE_PROMPT_VERSION",
    "SCORER_VERSION",
    "AgentScoringMode",
    "CriterionVerdict",
    "JudgeBackend",
    "JudgeIndependenceError",
    "JudgeInput",
    "JudgeParseError",
    "JudgePrompt",
    "JudgeRawResponse",
    "JudgeResult",
    "RubricJudge",
    "StateMatchResult",
    "assert_independent_judge_model",
    "build_judge_prompt",
    "evaluate_first_step_match",
    "evaluate_state_match",
    "exact_label_score",
    "first_step_match_score",
    "macro_weighted_score",
    "numbered_options_from_prompt",
    "numeric_tolerance_score",
    "parse_judge_json",
    "parse_turkish_number",
    "state_match_score",
    "turkish_exact_match",
    "turkish_token_f1",
]
