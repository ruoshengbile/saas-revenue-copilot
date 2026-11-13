from __future__ import annotations

import unittest

from agent.resilience import (
    CircuitBreaker,
    CircuitOpenError,
    CircuitState,
    ResilientPlanner,
)


class _Planner:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = 0

    def plan(self, question, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result

    def repair(self, question, previous_sql, execution_error):
        return self.plan(question)


class ResilienceTest(unittest.TestCase):
    def test_falls_back_after_primary_failure(self) -> None:
        primary = _Planner(error=RuntimeError("primary unavailable"))
        fallback = _Planner(result={"sql": "SELECT 1"})
        planner = ResilientPlanner(primary, fallback)

        result = planner.plan("question")

        self.assertEqual(result["sql"], "SELECT 1")
        self.assertEqual(planner.last_route, "fallback")

    def test_circuit_opens_and_recovers_for_half_open_probe(self) -> None:
        now = {"value": 0.0}
        breaker = CircuitBreaker(
            failure_threshold=2,
            recovery_seconds=10,
            clock=lambda: now["value"],
        )
        breaker.record_failure()
        breaker.record_failure()
        self.assertEqual(breaker.state, CircuitState.OPEN)
        self.assertFalse(breaker.allow_request())
        now["value"] = 10.0
        self.assertTrue(breaker.allow_request())
        self.assertEqual(breaker.state, CircuitState.HALF_OPEN)
        breaker.record_success()
        self.assertEqual(breaker.state, CircuitState.CLOSED)

    def test_open_circuit_without_fallback_fails_closed(self) -> None:
        primary = _Planner(error=RuntimeError("primary unavailable"))
        breaker = CircuitBreaker(failure_threshold=1)
        planner = ResilientPlanner(primary, breaker=breaker)
        with self.assertRaises(RuntimeError):
            planner.plan("question")
        with self.assertRaises(CircuitOpenError):
            planner.plan("question")


if __name__ == "__main__":
    unittest.main()
