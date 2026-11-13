from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from agent.observability import LLMUsageAccumulator, classify_failure


class ObservabilityTest(unittest.TestCase):
    def test_usage_tokens_cost_and_retry(self) -> None:
        accumulator = LLMUsageAccumulator("deepseek-flash")

        class Response:
            usage_metadata = {
                "input_tokens": 1000,
                "output_tokens": 500,
                "total_tokens": 1500,
            }

        with patch.dict(
            os.environ,
            {
                "DEEPSEEK_INPUT_COST_PER_MILLION": "1",
                "DEEPSEEK_OUTPUT_COST_PER_MILLION": "2",
            },
            clear=False,
        ):
            accumulator.record_response(Response(), 0.0)
            accumulator.record_failure()
            accumulator.record_retry()
            snapshot = accumulator.snapshot()

        self.assertEqual(snapshot.total_tokens, 1500)
        self.assertEqual(snapshot.failed_calls, 1)
        self.assertEqual(snapshot.retries, 1)
        self.assertTrue(snapshot.cost_configured)
        self.assertAlmostEqual(snapshot.cost_usd, 0.002)

    def test_failure_taxonomy(self) -> None:
        self.assertEqual(
            classify_failure(
                {"execution_status": "error", "error": "LLM provider unavailable"},
                semantic_match=False,
                strict_match=False,
            ),
            "provider_failure",
        )
        self.assertEqual(
            classify_failure(
                {
                    "execution_status": "error",
                    "error": "unknown column",
                    "sql_error_type": "missing_column",
                },
                semantic_match=False,
                strict_match=False,
            ),
            "sql_generation_failure",
        )
        self.assertEqual(
            classify_failure(
                {
                    "execution_status": "error",
                    "error": "query timeout",
                    "sql_error_type": "timeout",
                },
                semantic_match=False,
                strict_match=False,
            ),
            "sql_operational_failure",
        )
        self.assertEqual(
            classify_failure(
                {"execution_status": "success"},
                semantic_match=False,
                strict_match=False,
            ),
            "semantic_mismatch",
        )


if __name__ == "__main__":
    unittest.main()
