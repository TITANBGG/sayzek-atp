"""API key authentication, tenant mapping, per-key rate limiting, and daily budgets."""

import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, date, datetime

from pydantic import BaseModel, Field

from sayzek.gateway.errors import GatewayError


class ApiKeyPolicy(BaseModel):
    """Tenant binding, RPM rate limit, and daily spend budget for a single API key."""

    key: str
    tenant: str
    rpm_limit: int = Field(default=60, ge=1)
    daily_budget_usd: float = Field(default=10.0, ge=0.0)


class AuthAndQuotaGuard:
    """In-memory bearer auth, sliding-window RPM rate limiter, and UTC-day budget tracker."""

    def __init__(
        self,
        policies: list[ApiKeyPolicy],
        *,
        clock: Callable[[], float] = time.monotonic,
        today_fn: Callable[[], date] | None = None,
    ) -> None:
        """Initialize the guard from configured API key policies."""
        self._policies: dict[str, ApiKeyPolicy] = {p.key: p for p in policies}
        self._clock = clock
        self._today_fn: Callable[[], date] = today_fn or (lambda: datetime.now(UTC).date())
        self._rpm_windows: dict[str, deque[float]] = {}
        self._daily_spend: dict[str, tuple[date, float]] = {}

    def authenticate(self, authorization: str | None) -> ApiKeyPolicy:
        """Validate the Authorization Bearer header and return the matching policy."""
        if not authorization or not authorization.startswith("Bearer "):
            raise GatewayError(
                status_code=401,
                message="Missing or invalid Authorization header.",
                error_type="authentication_error",
                code="invalid_api_key",
            )
        token = authorization.removeprefix("Bearer ").strip()
        policy = self._policies.get(token)
        if policy is None:
            raise GatewayError(
                status_code=401,
                message="Invalid API key provided.",
                error_type="authentication_error",
                code="invalid_api_key",
            )
        return policy

    def check_and_consume_quota(self, policy: ApiKeyPolicy) -> None:
        """Enforce per-key daily budget and 60-second sliding RPM limit."""
        today = self._today_fn()
        spend_date, spent = self._daily_spend.get(policy.key, (today, 0.0))
        if spend_date != today:
            spent = 0.0
            self._daily_spend[policy.key] = (today, 0.0)

        if spent >= policy.daily_budget_usd and policy.daily_budget_usd > 0.0:
            raise GatewayError(
                status_code=429,
                message="Daily budget exceeded for API key.",
                error_type="rate_limit_error",
                code="daily_budget_exceeded",
            )

        now = self._clock()
        window = self._rpm_windows.setdefault(policy.key, deque())
        cutoff = now - 60.0
        while window and window[0] <= cutoff:
            window.popleft()
        if len(window) >= policy.rpm_limit:
            raise GatewayError(
                status_code=429,
                message=f"Rate limit exceeded ({policy.rpm_limit} RPM).",
                error_type="rate_limit_error",
                code="rate_limit_exceeded",
            )
        window.append(now)

    def record_spend(self, policy: ApiKeyPolicy, usd: float) -> None:
        """Accumulate UTC-day USD spend for the given API key."""
        if usd <= 0.0:
            return
        today = self._today_fn()
        spend_date, spent = self._daily_spend.get(policy.key, (today, 0.0))
        base = spent if spend_date == today else 0.0
        self._daily_spend[policy.key] = (today, base + usd)
