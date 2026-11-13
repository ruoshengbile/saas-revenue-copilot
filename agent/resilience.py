#!/usr/bin/env python3
"""Model routing with a bounded circuit breaker and optional fallback planner."""

from __future__ import annotations

import os
import time
from enum import Enum
from typing import Any, Callable


class CircuitState(str, Enum):
    """Circuit-breaker lifecycle states."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(RuntimeError):
    """Raised when all configured providers are unavailable."""


class CircuitBreaker:
    """Open after repeated failures and probe recovery after a cooldown."""

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        recovery_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize thresholds and optional injectable clock."""

        self.failure_threshold = max(1, failure_threshold)
        self.recovery_seconds = max(0.0, recovery_seconds)
        self.clock = clock
        self.state = CircuitState.CLOSED
        self.failures = 0
        self.opened_at = 0.0

    def allow_request(self) -> bool:
        """Return whether a provider call may proceed now."""

        if self.state == CircuitState.CLOSED:
            return True
        if (
            self.state == CircuitState.OPEN
            and self.clock() - self.opened_at >= self.recovery_seconds
        ):
            self.state = CircuitState.HALF_OPEN
            return True
        return self.state == CircuitState.HALF_OPEN

    def record_success(self) -> None:
        """Close the circuit after a successful provider call."""

        self.state = CircuitState.CLOSED
        self.failures = 0
        self.opened_at = 0.0

    def record_failure(self) -> None:
        """Count a failure and open the circuit when the threshold is reached."""

        self.failures += 1
        if (
            self.state == CircuitState.HALF_OPEN
            or self.failures >= self.failure_threshold
        ):
            self.state = CircuitState.OPEN
            self.opened_at = self.clock()


class ResilientPlanner:
    """Route planning and repair through primary and optional fallback planners."""

    def __init__(
        self,
        primary: Any,
        fallback: Any | None = None,
        *,
        breaker: CircuitBreaker | None = None,
    ) -> None:
        """Initialize provider routing and the breaker."""

        self.primary = primary
        self.fallback = fallback
        self.breaker = breaker or CircuitBreaker()
        self.last_route = "primary"

    def _invoke(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """Call a planner method with failover and circuit protection."""

        primary_error: BaseException | None = None
        if self.breaker.allow_request():
            try:
                result = getattr(self.primary, method)(*args, **kwargs)
                if result is None:
                    raise RuntimeError("primary planner returned no plan")
                self.breaker.record_success()
                self.last_route = "primary"
                return result
            except Exception as error:  # noqa: BLE001 - provider boundary
                primary_error = error
                self.breaker.record_failure()

        fallback = getattr(self.fallback, method, None) if self.fallback else None
        if callable(fallback):
            try:
                result = fallback(*args, **kwargs)
                if result is None:
                    raise RuntimeError("fallback planner returned no plan")
                self.last_route = "fallback"
                return result
            except Exception as error:  # noqa: BLE001 - provider boundary
                raise CircuitOpenError(
                    f"primary and fallback planners failed: {primary_error or 'circuit open'}; {error}"
                ) from error
        if primary_error is not None:
            raise primary_error
        raise CircuitOpenError("primary circuit is open and no fallback planner is configured")

    def plan(self, question: str, **kwargs: Any) -> dict[str, Any] | None:
        """Generate a query plan through the active provider route."""

        return self._invoke("plan", question, **kwargs)

    def repair(
        self,
        question: str,
        previous_sql: str,
        execution_error: str,
    ) -> dict[str, Any] | None:
        """Repair SQL through the active provider route."""

        return self._invoke(
            "repair",
            question,
            previous_sql,
            execution_error,
        )

    def reset_usage(self) -> None:
        """Reset usage on both configured planners."""

        for planner in (self.primary, self.fallback):
            reset = getattr(planner, "reset_usage", None) if planner else None
            if callable(reset):
                reset()

    def usage_snapshot(self) -> dict[str, Any]:
        """Aggregate usage from primary and fallback planners."""

        snapshots = []
        for planner in (self.primary, self.fallback):
            snapshot = getattr(planner, "usage_snapshot", None) if planner else None
            if callable(snapshot):
                snapshots.append(snapshot())
        if not snapshots:
            return {
                "model": "unknown",
                "calls": 0,
                "failed_calls": 0,
                "retries": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "latency_ms": 0.0,
                "cost_usd": 0.0,
                "cost_configured": False,
                "usage_observed": False,
            }
        result = dict(snapshots[0])
        for key in (
            "calls",
            "failed_calls",
            "retries",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "latency_ms",
            "cost_usd",
        ):
            result[key] = sum(float(snapshot.get(key, 0) or 0) for snapshot in snapshots)
        result["model"] = "primary+fallback"
        result["usage_observed"] = any(
            snapshot.get("usage_observed") for snapshot in snapshots
        )
        result["cost_configured"] = any(
            snapshot.get("cost_configured") for snapshot in snapshots
        )
        return result


def build_resilient_planner(
    primary: Any,
    *,
    fallback: Any | None = None,
    failure_threshold: int | None = None,
    recovery_seconds: float | None = None,
) -> ResilientPlanner:
    """Construct a resilient planner with environment-controlled thresholds."""

    return ResilientPlanner(
        primary,
        fallback,
        breaker=CircuitBreaker(
            failure_threshold=failure_threshold
            or int(os.getenv("SAAS_CIRCUIT_FAILURE_THRESHOLD", "3")),
            recovery_seconds=recovery_seconds
            or float(os.getenv("SAAS_CIRCUIT_RECOVERY_SECONDS", "30")),
        ),
    )
