"""Pure, measurement-only ADR-008 step inference."""

import re
from collections.abc import Mapping, Sequence
from typing import Literal

type Step = Literal["planning", "tool_call", "observation", "query"]


def infer_agent_step(messages: Sequence[object] | None, tools: Sequence[object] | None) -> Step:
    """Use the first applicable ADR rule. Empty tool lists enable no actions."""
    roles = [msg.get("role") if isinstance(msg, Mapping) else None for msg in messages or ()]
    if not tools and "tool" not in roles:
        return "planning"
    if tools:
        return "tool_call"
    if roles and roles[-1] == "tool":
        return "observation"
    return "query"


def step_report(
    messages: Sequence[object] | None, tools: Sequence[object] | None, hint: str | None
) -> tuple[Step, str | None]:
    """Report the independent X-Agent-Step hint under the gateway's identifier policy."""
    safe = hint if hint and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", hint) else None
    return infer_agent_step(messages, tools), safe
