from __future__ import annotations

import unittest

from agent.minimal_text2sql import build_graph


class RepairOncePlanner:
    def __init__(self) -> None:
        self.repairs = 0

    def plan(self, question: str):
        return {
            "category": "repair_test",
            "tables": ["accounts"],
            "sql": "SELECT * FROM missing_table",
        }

    def repair(self, question: str, previous_sql: str, execution_error: str):
        self.repairs += 1
        return {
            "reasoning": "Use the real accounts table.",
            "tables": ["accounts"],
            "sql": "SELECT COUNT(*) AS account_count FROM accounts",
        }


class AlwaysFailPlanner:
    def __init__(self) -> None:
        self.repairs = 0

    def plan(self, question: str):
        return {
            "category": "repair_test",
            "tables": ["accounts"],
            "sql": "SELECT * FROM missing_table",
        }

    def repair(self, question: str, previous_sql: str, execution_error: str):
        self.repairs += 1
        return {
            "reasoning": "Still wrong on purpose.",
            "tables": ["accounts"],
            "sql": "SELECT * FROM still_missing_table",
        }


class RepairLoopTest(unittest.TestCase):
    def test_repairs_one_invalid_query(self) -> None:
        planner = RepairOncePlanner()
        graph = build_graph(planner=planner)
        result = graph.invoke({"question": "repair test"})

        self.assertEqual(result["execution_status"], "success")
        self.assertEqual(result["sql_retry_count"], 1)
        self.assertEqual(planner.repairs, 1)

    def test_stops_after_max_repairs(self) -> None:
        planner = AlwaysFailPlanner()
        graph = build_graph(planner=planner)
        result = graph.invoke({"question": "repair test"})

        self.assertEqual(result["execution_status"], "error")
        self.assertEqual(result["sql_retry_count"], 2)
        self.assertEqual(planner.repairs, 2)


if __name__ == "__main__":
    unittest.main()
