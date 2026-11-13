from __future__ import annotations

import unittest

from ui.charts import (
    anomaly_scan_figure,
    anomaly_figure,
    attribution_figure,
    figure_from_events,
    figures_from_events,
    forecast_figure,
    text2sql_figure,
)


class UiChartTest(unittest.TestCase):
    def test_forecast_chart(self) -> None:
        figure = forecast_figure(
            {
                "method": "moving_average_6",
                "forecast": [
                    {"period": "2026-10", "value": 213019.83},
                    {"period": "2026-11", "value": 213019.83},
                ],
            }
        )
        self.assertIsNotNone(figure)
        self.assertEqual(len(figure.data), 1)

    def test_anomaly_chart_marks_flagged_point(self) -> None:
        figure = anomaly_figure(
            {
                "metadata": {"region": "APAC"},
                "points": [
                    {
                        "period": "2026-07",
                        "actual": 7,
                        "expected": 0,
                        "flagged": True,
                    }
                ],
            }
        )
        self.assertIsNotNone(figure)
        self.assertEqual(len(figure.data), 3)
        self.assertEqual(figure.data[-1].name, "Flagged")

    def test_attribution_chart(self) -> None:
        figure = attribution_figure(
            {
                "primary_dimension": "plan",
                "dimension_details": {
                    "plan": {
                        "elements": [
                            {"element": "Enterprise", "delta": -29446},
                            {"element": "Growth", "delta": 299},
                        ]
                    }
                },
            }
        )
        self.assertIsNotNone(figure)
        self.assertEqual(figure.data[0].type, "bar")

    def test_anomaly_scan_chart(self) -> None:
        figure = anomaly_scan_figure(
            {
                "incidents": [
                    {
                        "region": "APAC",
                        "period": "2026-07",
                        "severity": "Critical",
                        "score": 1.0,
                    }
                ]
            }
        )

        self.assertIsNotNone(figure)
        self.assertEqual(figure.data[0].x[0], "APAC 2026-07")

    def test_text2sql_chart_requires_numeric_second_column(self) -> None:
        figure = text2sql_figure(
            ["month", "mrr"],
            [["2026-08", 211355], ["2026-09", 181335]],
        )
        invalid = text2sql_figure(
            ["name", "status"],
            [["Acme", "active"]],
        )

        self.assertIsNotNone(figure)
        self.assertEqual(figure.data[0].type, "scatter")
        self.assertIsNone(invalid)

    def test_figure_from_events_uses_latest_analysis(self) -> None:
        figure = figure_from_events(
            [
                {
                    "type": "analysis",
                    "data": {
                        "action": "forecast",
                        "forecast": [{"period": "2026-10", "value": 100}],
                    },
                }
            ]
        )
        self.assertIsNotNone(figure)

    def test_figures_from_events_keeps_every_analysis(self) -> None:
        figures = figures_from_events(
            [
                {
                    "type": "analysis",
                    "data": {
                        "action": "forecast",
                        "forecast": [{"period": "2026-10", "value": 100}],
                    },
                },
                {
                    "type": "analysis",
                    "data": {
                        "action": "anomaly_scan",
                        "incidents": [
                            {
                                "region": "APAC",
                                "period": "2026-07",
                                "severity": "Critical",
                                "score": 1.0,
                            }
                        ],
                    },
                },
            ]
        )

        self.assertEqual(len(figures), 2)
        self.assertEqual(figures[1].data[0].x[0], "APAC 2026-07")


if __name__ == "__main__":
    unittest.main()
