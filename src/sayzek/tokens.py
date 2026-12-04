"""Conservative input-token upper estimate without a tokenizer (Faz 1.6).

Used wherever an *upper bound* matters: the S4 budget reservation and the ADR-006 512-token
document limit. Measured on the pilot (`scripts/token_counts.py`, 2026-12-04): the former
`ceil(chars / 3)` undercounted EVREN `prompt_tokens` in 173/300 (item, tier) pairs, up to 1.45x;
`ceil(chars / 2) + 16` undercounted none (max measured/estimate 0.89). Pilot prompts are short
(142-478 characters) and carry no `tools`. Re-checked 2026-12-05 on 240 requests with tool
schemas or long documents (1,552-3,457 characters, `scripts/measure_token_estimate.py`): no
undercount, max measured/estimate 0.899 (`medium`, tools). Requests above ~3,500 characters are
not yet measured.
"""

import json
import math
from collections.abc import Mapping
from typing import Any

CHARS_PER_TOKEN = 2.0
"""At most this many serialized characters per token across the three EVREN tiers (pilot)."""

TEMPLATE_OVERHEAD_TOKENS = 16
"""Allowance for chat-template tokens that the request text does not contain."""


def upper_token_estimate(text: str) -> int:
    """Return an upper estimate of the tokens `text` costs as model input."""
    return math.ceil(len(text) / CHARS_PER_TOKEN) + TEMPLATE_OVERHEAD_TOKENS


def estimate_request_input_tokens(payload: Mapping[str, Any]) -> int:
    """Upper estimate for a chat request: serialized `messages` plus `tools` JSON."""
    serialized = json.dumps(payload.get("messages") or [], ensure_ascii=False)
    tools = payload.get("tools")
    if tools:
        serialized += json.dumps(tools, ensure_ascii=False)
    return upper_token_estimate(serialized)
