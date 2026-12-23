"""Secret-free ADR-010 configuration with separate offline and live validation."""

import logging
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from sayzek.scoring.judge import JUDGE_PROMPT_VERSION, assert_independent_judge_model

logger = logging.getLogger(__name__)
type Pending = Literal["TODO(proje sahibi)"]
type Price = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
type Name = Annotated[str, Field(min_length=1)]


class JudgeConfig(BaseModel):
    """Only a fully specified configuration may be used for paid calls."""

    model_config = ConfigDict(
        extra="forbid", frozen=True, str_strip_whitespace=True, hide_input_in_errors=True
    )
    provider: Name
    base_url: HttpUrl | Pending
    model_id: Name
    pinned_model_revision: Name
    judge_version: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")] | Pending
    prompt_version: str
    temperature: Literal[0]
    max_tokens: int = Field(gt=0)
    max_parse_retries: int = Field(ge=0)
    budget_usd_cap: Annotated[Decimal, Field(gt=0, allow_inf_nan=False)] | Pending
    price_in_per_1m: Price | Pending
    price_out_per_1m: Price | Pending
    price_source_url: HttpUrl | Pending
    price_checked_date: date | Pending
    concurrency: int = Field(gt=0)
    seed: int | None = None
    json_mode: bool = False
    reasoning_effort: Literal["none", "low", "medium", "high"] | None = None

    @property
    def disclosure_required(self) -> bool:
        identity = f"{self.provider} {self.model_id} {self.pinned_model_revision}".lower()
        return "anthropic" in identity or "claude" in identity

    @model_validator(mode="after")
    def check_identity(self) -> Self:
        assert_independent_judge_model(self.model_id, self.provider)
        assert_independent_judge_model(self.pinned_model_revision)
        if self.prompt_version != JUDGE_PROMPT_VERSION:
            raise ValueError("Unexpected judge prompt version")
        if self.reasoning_effort is not None and self.provider.lower() == "anthropic":
            raise ValueError("reasoning_effort is only sent to Chat Completions endpoints")
        if isinstance(self.base_url, HttpUrl) and (
            self.base_url.scheme != "https"
            or self.base_url.username
            or self.base_url.password
            or self.base_url.query
            or self.base_url.fragment
        ):
            raise ValueError("Use an HTTPS base URL without credentials, query or fragment")
        if self.disclosure_required:
            logger.warning("ADR-010 disclosure_required=true (Anthropic/Claude role separation)")
        return self

    def require_live(self) -> None:
        pending = [k for k, v in self.model_dump().items() if "TODO" in str(v).upper()]
        if pending:
            raise ValueError(f"Unresolved TODO fields: {', '.join(pending)}")
        if self.provider.lower() not in {"openai", "openai-compatible", "anthropic"}:
            raise ValueError("Expected openai-compatible or anthropic provider")

    def cost(self, incoming: int, outgoing: int) -> Decimal:
        if isinstance(self.price_in_per_1m, str) or isinstance(self.price_out_per_1m, str):
            raise ValueError("TODO prices")
        return (incoming * self.price_in_per_1m + outgoing * self.price_out_per_1m) / 1_000_000


def load_judge_config(path: Path, *, dry_run: bool = False) -> JudgeConfig:
    """Load the same YAML template for an offline estimate or a validated run."""
    config = JudgeConfig.model_validate(yaml.safe_load(path.read_bytes()))
    if not dry_run:
        config.require_live()
    return config
