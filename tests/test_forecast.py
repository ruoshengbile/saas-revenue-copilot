from __future__ import annotations

import unittest

from agent.analysis.forecast import forecast_series, load_mrr_history


class ForecastTest(unittest.TestCase):
    def test_forecast_returns_three_future_months(self) -> None:
        history = [
            {"period": "2024-10", "value": 100},
            {"period": "2024-11", "value": 110},
            {"period": "2024-12", "value": 120},
            {"period": "2025-01", "value": 130},
            {"period": "2025-02", "value": 140},
            {"period": "2025-03", "value": 150},
        ]
        result = forecast_series(history, horizon=3)

        self.assertEqual(len(result["forecast"]), 3)
        self.assertEqual(result["forecast"][0]["period"], "2025-04")
        self.assertIn("mape", result["backtest"])

    def test_linear_trend_continues_upward(self) -> None:
        history = [{"period": f"2024-{month:02d}", "value": month} for month in range(1, 9)]
        result = forecast_series(
            history,
            horizon=2,
            method="linear_trend",
        )
        values = [item["value"] for item in result["forecast"]]
        self.assertGreater(values[0], 8)
        self.assertGreater(values[1], values[0])

    def test_loads_real_mrr_history(self) -> None:
        history = load_mrr_history()
        self.assertEqual(len(history), 24)
        self.assertIn("period", history[0])
        self.assertGreater(history[-1]["value"], 0)


if __name__ == "__main__":
    unittest.main()
