from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent.review import HumanReviewLedger
from evals.run_failure_cases import run as run_failures


class HumanReviewTest(unittest.TestCase):
    def test_prepare_and_submit_review(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ledger = HumanReviewLedger(Path(directory))
            path = ledger.prepare([{"case_id": "a1", "answer": "x"}])
            self.assertTrue(path.exists())
            ledger.submit(
                case_id="a1",
                reviewer="owner",
                decision="approve",
                notes="Evidence is traceable.",
            )
            summary = ledger.summary()

        self.assertEqual(summary["reviewed"], 1)
        self.assertEqual(summary["approved"], 1)


class ControlledFailureTest(unittest.TestCase):
    def test_three_failure_categories(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            summary = run_failures(Path(directory))

        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["classified_correctly"], 3)
        self.assertEqual(
            {item["failure_category"] for item in summary["cases"]},
            {
                "semantic_mismatch",
                "sql_generation_failure",
                "provider_failure",
            },
        )


if __name__ == "__main__":
    unittest.main()
