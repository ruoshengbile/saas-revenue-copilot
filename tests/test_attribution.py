from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent.analysis.attribution import (
    attribute_mrr_change,
    load_mrr_snapshot_by_dimension,
)


class MrrAttributionTest(unittest.TestCase):
    def test_enterprise_is_the_primary_plan_driver(self) -> None:
        result = attribute_mrr_change()

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["net_delta"], -30020.0)
        self.assertEqual(result["primary_dimension"], "plan")
        self.assertEqual(result["root_causes"]["plan"], ["Enterprise"])
        self.assertEqual(
            result["dimension_details"]["plan"]["primary_driver_delta"],
            -29446.0,
        )

    def test_each_dimension_reconciles_to_net_mrr_change(self) -> None:
        result = attribute_mrr_change()

        self.assertTrue(result["reconciliation"]["valid"])
        self.assertEqual(
            result["dimension_details"]["plan"]["dimension_delta"],
            result["net_delta"],
        )
        self.assertEqual(
            result["dimension_details"]["region"]["dimension_delta"],
            result["net_delta"],
        )
        self.assertEqual(
            result["dimension_details"]["sales_rep"]["dimension_delta"],
            result["net_delta"],
        )

    def test_region_and_rep_root_causes_match_the_data(self) -> None:
        result = attribute_mrr_change()

        self.assertEqual(
            result["root_causes"]["region"],
            ["Europe", "North America"],
        )
        self.assertEqual(
            result["root_causes"]["sales_rep"],
            ["Sales Rep 14", "Sales Rep 09"],
        )
        self.assertEqual(
            result["ranked_dimensions"],
            ["plan", "region", "sales_rep"],
        )

    def test_dimension_rows_are_traceable_and_additive(self) -> None:
        result = load_mrr_snapshot_by_dimension(dimension="region")

        self.assertIn("LEFT JOIN subscriptions AS s", result["source_sql"])
        self.assertGreater(len(result["elements"]), 0)
        self.assertAlmostEqual(
            sum(element["delta"] for element in result["elements"]),
            -30020.0,
            places=2,
        )
        region_details = attribute_mrr_change()["dimension_details"]["region"]
        self.assertEqual(region_details["directional_delta_total"], 35495.0)
        self.assertEqual(region_details["offsetting_delta_total"], 5475.0)

    def test_missing_database_returns_error_without_creating_it(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.db"
            result = attribute_mrr_change(missing)

            self.assertEqual(result["status"], "error")
            self.assertIn("unavailable", result["error"])
            self.assertFalse(missing.exists())

    def test_wrong_direction_returns_no_anomaly_direction(self) -> None:
        result = attribute_mrr_change(
            baseline_date="2024-10-31",
            current_date="2024-11-30",
            issue_type="drop",
        )

        self.assertEqual(result["direction"], "rise")
        self.assertEqual(result["status"], "no_anomaly_direction")
        self.assertEqual(result["root_causes"], {})

    def test_supporting_churn_reasons_do_not_change_reconciliation(self) -> None:
        result = attribute_mrr_change()

        reasons = result["supporting_signals"]["churn_reasons"]["reasons"]
        self.assertTrue(reasons)
        self.assertIn(
            "not a reconciled decomposition",
            result["supporting_signals"]["churn_reasons"]["note"],
        )
        self.assertTrue(result["reconciliation"]["valid"])


if __name__ == "__main__":
    unittest.main()
