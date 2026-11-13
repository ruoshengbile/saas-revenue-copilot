from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent.analysis.anomaly import (
    build_continuous_series,
    detect_churn_anomalies,
    detect_series_anomalies,
    load_churn_series,
    period_sequence,
    scan_churn_anomalies,
)


class ChurnAnomalyTest(unittest.TestCase):
    def test_monthly_series_keeps_zero_churn_periods(self) -> None:
        series = build_continuous_series(
            [{"period": "2026-02", "value": 3}],
            start_date="2026-01-01",
            end_date="2026-03-31",
            frequency="monthly",
        )

        self.assertEqual(
            [row["period"] for row in series],
            ["2026-01", "2026-02", "2026-03"],
        )
        self.assertEqual([row["value"] for row in series], [0.0, 3.0, 0.0])
        self.assertEqual([row["observed"] for row in series], [False, True, False])

    def test_july_has_a_complete_daily_calendar(self) -> None:
        periods = period_sequence("2026-07-01", "2026-07-31", "daily")
        loaded = load_churn_series(
            start_date="2026-07-01",
            end_date="2026-07-31",
            frequency="daily",
        )

        self.assertEqual(len(periods), 31)
        self.assertEqual(len(loaded["series"]), 31)
        self.assertEqual(sum(row["value"] for row in loaded["series"]), 7.0)
        self.assertIn(0.0, [row["value"] for row in loaded["series"]])

    def test_apac_july_2026_is_a_critical_rise(self) -> None:
        result = detect_churn_anomalies(
            detection_start="2025-10-01",
            detection_end="2026-09-30",
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["severity"], "Critical")
        self.assertEqual(
            [anomaly["period"] for anomaly in result["anomalies"]],
            ["2026-07"],
        )
        anomaly = result["anomalies"][0]
        self.assertEqual(anomaly["actual"], 7.0)
        self.assertEqual(anomaly["direction"], "rise")
        self.assertGreaterEqual(anomaly["z_score"], 3.5)
        self.assertEqual(anomaly["duration_boost"], 0.0)
        self.assertEqual(anomaly["adjusted_score"], 1.0)
        self.assertTrue(anomaly["baseline_flagged"])
        self.assertGreaterEqual(len(anomaly["reasons"]), 2)

    def test_single_spike_outranks_a_sustained_weaker_anomaly(self) -> None:
        history_periods = period_sequence("2025-01-01", "2025-12-31", "monthly")
        detection_periods = period_sequence("2026-01-01", "2026-03-31", "monthly")

        def run(detection_values: list[float]) -> dict:
            series = [
                {"period": period, "value": 0.0}
                for period in history_periods
            ] + [
                {"period": period, "value": value}
                for period, value in zip(detection_periods, detection_values)
            ]
            return detect_series_anomalies(
                series,
                detection_start="2026-01-01",
                detection_end="2026-03-31",
            )

        spike = run([7.0, 0.0, 0.0])
        sustained = run([4.0, 4.0, 4.0])
        sustained_interval = sustained["intervals"][0]

        self.assertEqual(sustained_interval["duration_periods"], 3)
        self.assertEqual(sustained_interval["duration_boost"], 0.2)
        self.assertGreater(
            sustained_interval["adjusted_score"],
            sustained_interval["peak_base_score"],
        )
        self.assertGreater(spike["score"], sustained["score"])

    def test_duration_boost_is_capped(self) -> None:
        history_periods = period_sequence("2025-01-01", "2025-12-31", "monthly")
        detection_periods = period_sequence("2026-01-01", "2026-05-31", "monthly")
        series = [
            {"period": period, "value": 0.0}
            for period in history_periods
        ] + [
            {"period": period, "value": 4.0}
            for period in detection_periods
        ]

        result = detect_series_anomalies(
            series,
            detection_start="2026-01-01",
            detection_end="2026-05-31",
        )

        self.assertEqual(result["intervals"][0]["duration_periods"], 5)
        self.assertEqual(result["intervals"][0]["duration_boost"], 0.2)

    def test_rolling_mean_baseline_is_reported(self) -> None:
        result = detect_churn_anomalies(
            detection_start="2025-10-01",
            detection_end="2026-09-30",
        )
        comparison = result["baseline_comparison"]

        self.assertIn("2026-07", comparison["overlap"])
        self.assertEqual(
            result["points"][0]["baseline"]["method"],
            "rolling_mean_3sigma",
        )

    def test_missing_database_returns_an_error_without_creating_it(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.db"
            result = detect_churn_anomalies(missing)

            self.assertEqual(result["status"], "error")
            self.assertIn("unavailable", result["error"])
            self.assertFalse(missing.exists())

    def test_regional_scan_ranks_the_apac_july_incident_first(self) -> None:
        result = scan_churn_anomalies(
            detection_start="2025-10-01",
            detection_end="2026-09-30",
        )

        self.assertEqual(result["status"], "success")
        self.assertIn("APAC", result["affected_regions"])
        self.assertEqual(result["primary_region"], "APAC")
        self.assertEqual(result["primary_period"], "2026-07")
        self.assertEqual(result["incidents"][0]["severity"], "Critical")
        self.assertEqual(result["successful_regions"], 4)
        self.assertEqual(result["failed_regions"], [])


if __name__ == "__main__":
    unittest.main()
