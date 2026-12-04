"""API key authentication, tenant mapping, per-key rate limiting, and daily budgets."""

import time
import uuid
from collections import deque
from collections.abc import Callable
from datetime import UTC, date, datetime

from pydantic import BaseModel, Field

from sayzek.gateway.errors import GatewayError


class ApiKeyPolicy(BaseModel):
    """Tenant binding, RPM rate limit, and daily spend budget for a single API key."""

    key: str
    tenant: str
    role: str = "default"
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
        self._reserved: dict[str, dict[str, float]] = {}

    def _current_spend(self, policy_key: str) -> float:
        today = self._today_fn()
        spend_date, spent = self._daily_spend.get(policy_key, (today, 0.0))
        if spend_date != today:
            self._daily_spend[policy_key] = (today, 0.0)
            self._reserved.pop(policy_key, None)
            return 0.0
        return spent

    def _total_reserved(self, policy_key: str) -> float:
        return sum(self._reserved.get(policy_key, {}).values())

    def remaining_budget_usd(self, policy: ApiKeyPolicy) -> float | None:
        """Return unspent and unreserved USD daily budget, or None when budget is unlimited."""
        if policy.daily_budget_usd <= 0.0:
            return None
        spent = self._current_spend(policy.key)
        reserved = self._total_reserved(policy.key)
        return max(0.0, policy.daily_budget_usd - (spent + reserved))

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
        """Enforce per-key daily budget (including reservations) and 60s sliding RPM limit."""
        spent = self._current_spend(policy.key)
        reserved = self._total_reserved(policy.key)
        if policy.daily_budget_usd > 0.0 and (spent + reserved) >= policy.daily_budget_usd:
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

    def reserve_budget(self, policy: ApiKeyPolicy, estimated_usd: float) -> str:
        """Reserve worst-case spend for an in-flight request to prevent S4 concurrent overrun."""
        amount = max(0.0, float(estimated_usd))
        spent = self._current_spend(policy.key)
        reserved = self._total_reserved(policy.key)
        if policy.daily_budget_usd > 0.0 and (spent + reserved + amount) > policy.daily_budget_usd:
            raise GatewayError(
                status_code=429,
                message="Daily budget insufficient for in-flight reservation.",
                error_type="rate_limit_error",
                code="daily_budget_exceeded",
            )
        reservation_id = f"res-{uuid.uuid4().hex[:12]}"
        self._reserved.setdefault(policy.key, {})[reservation_id] = amount
        return reservation_id

    def settle_reservation(
        self, policy: ApiKeyPolicy, reservation_id: str, actual_usd: float
    ) -> None:
        """Release an in-flight reservation and record actual realized spend."""
        key_res = self._reserved.get(policy.key)
        if key_res is not None:
            key_res.pop(reservation_id, None)
        self.record_spend(policy, actual_usd)

    def record_spend(self, policy: ApiKeyPolicy, usd: float) -> None:
        """Accumulate UTC-day USD spend for the given API key."""
        if usd <= 0.0:
            return
        today = self._today_fn()
        base = self._current_spend(policy.key)
        self._daily_spend[policy.key] = (today, base + usd)
