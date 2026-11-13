#!/usr/bin/env python3
"""Explainable time-series forecasting baselines for the SaaS project.

This module deliberately starts with simple, reproducible baselines before
introducing an external forecasting service.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any, Callable

from agent.db import connect_readonly


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = PROJECT_ROOT / "data" / "saas.db"


def add_months(period: str, months: int) -> str:
    """Add calendar months to a YYYY-MM period."""
    year, month = (int(part) for part in period.split("-"))
    month_index = year * 12 + (month - 1) + months
    new_year, new_month = divmod(month_index, 12)
    return f"{new_year:04d}-{new_month + 1:02d}"


def _naive_last(values: list[float], horizon: int) -> list[float]:
    """Repeat the latest value as a naive forecast."""
    return [values[-1]] * horizon


def _moving_average(values: list[float], horizon: int, window: int) -> list[float]:
    """Forecast with a trailing moving average."""
    window = min(window, len(values))
    average = sum(values[-window:]) / window
    return [average] * horizon


def _linear_trend(values: list[float], horizon: int) -> list[float]:
    """Forecast by extending a fitted linear trend."""
    if len(values) < 2:
        return _naive_last(values, horizon)
    xs = list(range(len(values)))
    n = len(xs)
    sum_x = sum(xs)
    sum_y = sum(values)
    sum_xx = sum(x * x for x in xs)
    sum_xy = sum(x * y for x, y in zip(xs, values))
    denominator = n * sum_xx - sum_x * sum_x
    if abs(denominator) < 1e-12:
        return _naive_last(values, horizon)
    slope = (n * sum_xy - sum_x * sum_y) / denominator
    intercept = (sum_y - slope * sum_x) / n
    return [intercept + slope * x for x in range(n, n + horizon)]


METHODS: dict[str, Callable[[list[float], int], list[float]]] = {
    "naive_last": _naive_last,
    "moving_average_3": lambda values, horizon: _moving_average(values, horizon, 3),
    "moving_average_6": lambda values, horizon: _moving_average(values, horizon, 6),
    "linear_trend": _linear_trend,
}


def _mae(actual: list[float], predicted: list[float]) -> float:
    """Calculate mean absolute error."""
    return sum(abs(predicted_value - actual_value) for actual_value, predicted_value in zip(actual, predicted)) / len(
        actual
    )


def _mape(actual: list[float], predicted: list[float]) -> float:
    """Calculate mean absolute percentage error."""
    pairs = [
        (actual_value, predicted_value)
        for actual_value, predicted_value in zip(actual, predicted)
        if abs(actual_value) > 1e-9
    ]
    if not pairs:
        return float("inf")
    return sum(
        abs(predicted_value - actual_value) / abs(actual_value)
        for actual_value, predicted_value in pairs
    ) / len(pairs)


def _normalize_history(
    history: list[dict[str, Any]] | list[float | int],
) -> tuple[list[str], list[float]]:
    """Normalize forecast rows or numbers into periods and values."""
    if not history:
        raise ValueError("history must not be empty")
    if isinstance(history[0], dict):
        periods = [
            str(item.get("period") or item.get("month") or item.get("date"))
            for item in history
        ]
        values = [float(item["value"]) for item in history]
    else:
        periods = [str(index) for index in range(len(history))]
        values = [float(value) for value in history]
    return periods, values


def forecast_series(
    history: list[dict[str, Any]] | list[float | int],
    horizon: int = 3,
    *,
    metric: str = "mrr",
    frequency: str = "monthly",
    method: str | None = None,
) -> dict[str, Any]:
    """Backtest forecast baselines and return the selected forecast."""
    if horizon <= 0:
        raise ValueError("horizon must be positive")
    if method is not None and method not in METHODS:
        raise ValueError(f"unknown method: {method}")

    periods, values = _normalize_history(history)
    if len(values) < 4:
        raise ValueError("at least 4 history points are required")

    test_points = min(horizon, max(1, len(values) - 2))
    train_values = values[:-test_points]
    test_values = values[-test_points:]

    metrics: dict[str, dict[str, float]] = {}
    for name, forecaster in METHODS.items():
        predicted = forecaster(train_values, test_points)
        metrics[name] = {
            "mae": round(_mae(test_values, predicted), 2),
            "mape": round(_mape(test_values, predicted), 6),
        }

    selected_method = method or min(
        metrics,
        key=lambda name: (metrics[name]["mape"], metrics[name]["mae"]),
    )
    selected_metrics = metrics[selected_method]

    future_values = METHODS[selected_method](values, horizon)
    if frequency == "monthly" and all(re.match(r"^\d{4}-\d{2}$", period) for period in periods):
        future_periods = [add_months(periods[-1], step) for step in range(1, horizon + 1)]
    else:
        future_periods = [f"{periods[-1]}+{step}" for step in range(1, horizon + 1)]

    return {
        "metric": metric,
        "frequency": frequency,
        "method": selected_method,
        "history_points": len(values),
        "forecast": [
            {"period": period, "value": round(value, 2)}
            for period, value in zip(future_periods, future_values)
        ],
        "backtest": {
            "train_points": len(train_values),
            "test_points": len(test_values),
            "actual": [round(value, 2) for value in test_values],
            "mae": selected_metrics["mae"],
            "mape": selected_metrics["mape"],
            "candidates": metrics,
        },
    }


def load_mrr_history(db_path: Path = DEFAULT_DB) -> list[dict[str, Any]]:
    """Load the monthly MRR series from SQLite."""
    sql = """
    WITH RECURSIVE months(month_start, month_end) AS (
      SELECT date('2024-10-01'), date('2024-10-31')
      UNION ALL
      SELECT date(month_start, '+1 month'),
             date(month_start, '+2 months', '-1 day')
      FROM months
      WHERE month_start < '2026-09-01'
    )
    SELECT strftime('%Y-%m', m.month_start) AS period,
           ROUND(SUM(s.mrr_amount), 2) AS value
    FROM months AS m
    JOIN subscriptions AS s
      ON s.start_date <= m.month_end
     AND (s.end_date IS NULL OR s.end_date > m.month_end)
    GROUP BY m.month_start
    ORDER BY m.month_start
    """
    connection = connect_readonly(db_path)
    try:
        rows = connection.execute(sql).fetchall()
    finally:
        connection.close()
    return [{"period": period, "value": float(value)} for period, value in rows]


def main() -> int:
    """Run the forecast-baseline CLI and print the selected forecast."""
    parser = argparse.ArgumentParser(description="Forecast SaaS MRR baselines.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--horizon", type=int, default=3)
    parser.add_argument("--method", choices=sorted(METHODS), default=None)
    args = parser.parse_args()

    history = load_mrr_history(args.db)
    result = forecast_series(history, horizon=args.horizon, method=args.method)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
