#!/usr/bin/env python3
"""Evaluation and runtime observability primitives."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any


@dataclass
class UsageSnapshot:
    model: str
    calls: int
    failed_calls: int
    retries: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    latency_ms: float
    input_cost_per_million: float
    output_cost_per_million: float
    cost_usd: float
    cost_configured: bool
    usage_observed: bool

    def to_dict(self) -> dict[str, Any]:
        """Convert the structured value into a JSON-friendly dictionary."""
        return {
            "model": self.model,
            "calls": self.calls,
            "failed_calls": self.failed_calls,
            "retries": self.retries,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "latency_ms": round(self.latency_ms, 2),
            "input_cost_per_million": self.input_cost_per_million,
            "output_cost_per_million": self.output_cost_per_million,
            "cost_usd": round(self.cost_usd, 8),
            "cost_configured": self.cost_configured,
            "usage_observed": self.usage_observed,
        }


class LLMUsageAccumulator:
    """Best-effort token, latency and retry accounting for one planner."""

    def __init__(self, model: str) -> None:
        """Initialize the instance with its required dependencies."""
        self.model = model
        self.reset()

    def reset(self) -> None:
        """Reset counters before evaluating another case."""
        self.calls = 0
        self.failed_calls = 0
        self.retries = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.total_tokens = 0
        self.latency_ms = 0.0
        self.usage_observed = False

    def record_retry(self) -> None:
        """Increment the retry counter for a transient provider failure."""
        self.retries += 1

    def record_failure(self) -> None:
        """Increment the failed-call counter for one provider attempt."""
        self.failed_calls += 1

    def record_response(self, response: Any, started: float) -> None:
        """Accumulate latency and token usage from one model response."""
        self.calls += 1
        self.latency_ms += (time.perf_counter() - started) * 1000.0
        usage = getattr(response, "usage_metadata", None)
        if not isinstance(usage, dict):
            metadata = getattr(response, "response_metadata", {}) or {}
            usage = metadata.get("token_usage") or metadata.get("usage") or {}
        if not isinstance(usage, dict):
            return

        input_tokens = int(
            usage.get("input_tokens", usage.get("prompt_tokens", 0)) or 0
        )
        output_tokens = int(
            usage.get("output_tokens", usage.get("completion_tokens", 0)) or 0
        )
        total_tokens = int(
            usage.get(
                "total_tokens",
                input_tokens + output_tokens,
            )
            or 0
        )
        if input_tokens or output_tokens or total_tokens:
            self.usage_observed = True
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.total_tokens += total_tokens

    def snapshot(self) -> UsageSnapshot:
        """Return immutable usage totals and configured cost estimates."""
        input_rate = self._configured_rate("DEEPSEEK_INPUT_COST_PER_MILLION")
        output_rate = self._configured_rate("DEEPSEEK_OUTPUT_COST_PER_MILLION")
        cost = (
            self.input_tokens / 1_000_000 * input_rate
            + self.output_tokens / 1_000_000 * output_rate
        )
        return UsageSnapshot(
            model=self.model,
            calls=self.calls,
            failed_calls=self.failed_calls,
            retries=self.retries,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            total_tokens=self.total_tokens,
            latency_ms=self.latency_ms,
            input_cost_per_million=input_rate,
            output_cost_per_million=output_rate,
            cost_usd=cost,
            cost_configured=bool(input_rate or output_rate),
            usage_observed=self.usage_observed,
        )

    @staticmethod
    def _configured_rate(name: str) -> float:
        """Read a non-negative cost rate or fall back to zero."""
        try:
            return max(float(os.getenv(name, "0") or 0), 0.0)
        except (TypeError, ValueError):
            return 0.0


def classify_failure(
    result: dict[str, Any],
    *,
    semantic_match: bool,
    strict_match: bool,
) -> str:
    """Map an execution result to one failure-taxonomy category."""
    if result.get("execution_status") == "success":
        if not semantic_match:
            return "semantic_mismatch"
        if not strict_match:
            return "shape_or_alias_variation"
        return "none"

    message = str(result.get("error", "")).lower()
    sql_error_type = str(result.get("sql_error_type", "")).lower()
    if sql_error_type in {"missing_table", "missing_column", "syntax"}:
        return "sql_generation_failure"
    if sql_error_type in {"timeout", "locked", "operational"}:
        return "sql_operational_failure"
    if sql_error_type in {"security", "permission"}:
        return "sql_safety_or_permission"
    if any(
        marker in message
        for marker in (
            "provider",
            "rate limit",
            "authentication",
            "api key",
            "timeout",
            "connection",
        )
    ):
        return "provider_failure"
    if "planner could not" in message or "planner did not" in message:
        return "planner_failure"
    return "unknown_failure"
