from __future__ import annotations

import unittest

from agent.minimal_text2sql import build_graph


class FailingPlanPlanner:
    def plan(self, question: str):
        raise RuntimeError("connection refused")


class FailingRepairPlanner:
    def plan(self, question: str):
        return {
            "category": "failure_test",
            "tables": ["accounts"],
            "sql": "SELECT * FROM missing_table",
        }

    def repair(self, question: str, previous_sql: str, execution_error: str):
        raise RuntimeError("provider timeout")


class LLMFailureTest(unittest.TestCase):
    def test_planning_failure_is_returned_not_raised(self) -> None:
        graph = build_graph(planner=FailingPlanPlanner())
        result = graph.invoke({"question": "test"})

        self.assertEqual(result["execution_status"], "error")
        self.assertIn("LLM provider unavailable", result["error"])

    def test_repair_provider_failure_stops_cleanly(self) -> None:
        graph = build_graph(planner=FailingRepairPlanner())
        result = graph.invoke({"question": "test"})

        self.assertEqual(result["execution_status"], "error")
        self.assertEqual(result["sql_retry_count"], 1)
        self.assertIn("LLM repair unavailable", result["error"])


if __name__ == "__main__":
    unittest.main()
