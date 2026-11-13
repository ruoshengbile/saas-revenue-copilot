from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.analysis.data_analysis import (
    ANALYSIS_CACHE,
    DataAnalysisInput,
    data_analysis_tool,
    execute_data_analysis,
)


class DataAnalysisToolTest(unittest.TestCase):
    def test_tool_exposes_stable_name_and_schema(self) -> None:
        self.assertEqual(data_analysis_tool.name, "data_analysis")
        self.assertIs(data_analysis_tool.args_schema, DataAnalysisInput)

    def test_forecast_action(self) -> None:
        result = data_analysis_tool.invoke(
            {
                "action": "forecast",
                "reasoning": "Plan the next quarter.",
                "horizon": 3,
            }
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["tool"], "data_analysis")
        self.assertEqual(result["action"], "forecast")
        self.assertEqual(len(result["forecast"]), 3)
        self.assertEqual(result["method"], "moving_average_6")

    def test_anomaly_action(self) -> None:
        result = data_analysis_tool.invoke(
            {
                "action": "anomaly",
                "reasoning": "Check the APAC churn spike.",
                "detection_start": "2025-10-01",
                "detection_end": "2026-09-30",
            }
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["anomalies"][0]["period"], "2026-07")
        self.assertEqual(result["severity"], "Critical")

    def test_attribution_action(self) -> None:
        result = data_analysis_tool.invoke(
            {
                "action": "attribution",
                "reasoning": "Explain the September MRR drop.",
            }
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["root_causes"]["plan"], ["Enterprise"])
        self.assertTrue(result["reconciliation"]["valid"])

    def test_regional_anomaly_scan_action(self) -> None:
        result = data_analysis_tool.invoke(
            {
                "action": "anomaly_scan",
                "reasoning": "Compare churn anomalies across regions.",
                "detection_start": "2025-10-01",
                "detection_end": "2026-09-30",
            }
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["action"], "anomaly_scan")
        self.assertEqual(result["primary_region"], "APAC")

    def test_invalid_request_returns_structured_error(self) -> None:
        result = execute_data_analysis(
            {
                "action": "forecast",
                "reasoning": "Invalid horizon.",
                "horizon": 0,
            }
        )

        self.assertEqual(result["status"], "error")
        self.assertIn("Invalid data analysis request", result["error"])

    def test_repeated_analysis_uses_ttl_cache(self) -> None:
        ANALYSIS_CACHE.clear()
        request = {
            "action": "forecast",
            "reasoning": "First reasoning text.",
            "horizon": 3,
        }
        first = execute_data_analysis(request)
        second = execute_data_analysis(
            {**request, "reasoning": "Different reasoning, same analysis."}
        )
        changed = execute_data_analysis({**request, "horizon": 6})

        self.assertFalse(first["cache_hit"])
        self.assertTrue(second["cache_hit"])
        self.assertEqual(
            second["request"]["reasoning"],
            "Different reasoning, same analysis.",
        )
        self.assertFalse(changed["cache_hit"])
        self.assertEqual(len(changed["forecast"]), 6)

    def test_analysis_runs_through_a_registered_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copy2("data/saas.db", root / "analytics.db")
            config = root / "sources.yaml"
            config.write_text(
                """
version: 1
sources:
  - id: analytics_copy
    name: Analytics copy
    kind: sqlite
    location: analytics.db
    capabilities: [analysis]
    allowed_tables: [subscriptions]
""",
                encoding="utf-8",
            )
            with patch.dict(
                os.environ,
                {"SAAS_DATA_SOURCES_FILE": str(config)},
            ):
                result = execute_data_analysis(
                    {
                        "action": "forecast",
                        "reasoning": "Use the registered analytics source.",
                        "source_id": "analytics_copy",
                        "horizon": 3,
                    }
                )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["source_id"], "analytics_copy")


if __name__ == "__main__":
    unittest.main()
