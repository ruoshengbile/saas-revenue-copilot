from __future__ import annotations

import unittest

from agent.confidence import assess_sql_confidence
from agent.minimal_text2sql import build_graph


class FixedPlanner:
    def __init__(self, sql: str) -> None:
        self.sql = sql

    def plan(self, question: str):
        return {
            "category": "confidence_test",
            "tables": ["accounts"],
            "sql": self.sql,
        }


class ConfidenceTest(unittest.TestCase):
    def test_high_confidence_sql_is_auto_approved(self) -> None:
        assessment = assess_sql_confidence(
            "How many customer accounts are there?",
            "SELECT COUNT(*) AS account_count FROM accounts",
            ["accounts"],
        )
        self.assertFalse(assessment.requires_review)

    def test_grouping_question_without_group_by_requires_review(self) -> None:
        assessment = assess_sql_confidence(
            "Show monthly MRR by plan",
            "SELECT COUNT(*) AS account_count FROM accounts",
            ["accounts"],
        )
        self.assertTrue(assessment.requires_review)
        self.assertIn("grouping", " ".join(assessment.reasons).lower())

    def test_review_rejection_prevents_execution(self) -> None:
        planner = FixedPlanner("SELECT COUNT(*) AS account_count FROM accounts")
        graph = build_graph(
            planner=planner,
            enable_confidence_gate=True,
            approval_fn=lambda question, sql, reasons: "reject",
            audit_path=False,
        )
        result = graph.invoke({"question": "Show monthly MRR by plan"})

        self.assertEqual(result["execution_status"], "error")
        self.assertIn("rejected", result["error"].lower())

    def test_review_approval_allows_execution(self) -> None:
        planner = FixedPlanner("SELECT COUNT(*) AS account_count FROM accounts")
        graph = build_graph(
            planner=planner,
            enable_confidence_gate=True,
            approval_fn=lambda question, sql, reasons: "approve",
            audit_path=False,
        )
        result = graph.invoke({"question": "Show monthly MRR by plan"})

        self.assertEqual(result["execution_status"], "success")
        self.assertEqual(result["human_sql_decision"], "approve")


if __name__ == "__main__":
    unittest.main()
