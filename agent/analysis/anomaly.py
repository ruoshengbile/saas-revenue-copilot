#!/usr/bin/env python3
"""Robust, explainable churn anomaly detection for the SaaS project.

The detector compares a trailing analysis window with earlier history using a
rolling median/MAD baseline. Churn counts are user-facing diagnostics, so the
result keeps the evidence needed to explain each flag and to compare it with a
simple rolling mean + 3-sigma baseline.
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import statistics
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from agent.db import connect_readonly


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = PROJECT_ROOT / "data" / "saas.db"
DEFAULT_START_DATE = "2024-10-01"
DEFAULT_END_DATE = "2026-09-30"
DEFAULT_REGION = "APAC"
DEFAULT_THRESHOLD = 3.5
DEFAULT_BASELINE_WINDOW = 12
DEFAULT_MINIMUM_SIGMA = 1.0
DURATION_BOOST_PER_PERIOD = 0.1
MAX_DURATION_BOOST = 0.2

_SEVERITY_RANK = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}


def _parse_date(value: str, name: str) -> date:
    """Parse and validate an ISO date string."""
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD)") from error


def _frequency(value: str) -> str:
    """Normalize a supported daily or monthly frequency."""
    normalized = (value or "").strip().lower()
    aliases = {
        "day": "daily",
        "daily": "daily",
        "month": "monthly",
        "monthly": "monthly",
    }
    if normalized not in aliases:
        raise ValueError("frequency must be 'daily' or 'monthly'")
    return aliases[normalized]


def _period_for(value: date, frequency: str) -> str:
    """Format a date as a daily or monthly period key."""
    if frequency == "monthly":
        return value.strftime("%Y-%m")
    return value.isoformat()


def _next_period(value: date, frequency: str) -> date:
    """Advance a date by one day or one month."""
    if frequency == "daily":
        return value + timedelta(days=1)
    if value.month == 12:
        return date(value.year + 1, 1, 1)
    return date(value.year, value.month + 1, 1)


def period_sequence(start_date: str, end_date: str, frequency: str = "monthly") -> list[str]:
    """Return a complete, gap-free sequence from start through end."""

    grain = _frequency(frequency)
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must be on or before end_date")
    if grain == "monthly":
        start = start.replace(day=1)
        end = end.replace(day=1)

    periods: list[str] = []
    current = start
    while current <= end:
        periods.append(_period_for(current, grain))
        current = _next_period(current, grain)
    return periods


def build_continuous_series(
    rows: list[dict[str, Any]],
    *,
    start_date: str,
    end_date: str,
    frequency: str = "monthly",
    default_value: float = 0.0,
) -> list[dict[str, Any]]:
    """Fill missing periods with zero while preserving every returned raw period."""

    periods = period_sequence(start_date, end_date, frequency)
    values_by_period: dict[str, float] = {}
    for row in rows:
        period = str(
            row.get("period")
            or row.get("month")
            or row.get("day")
            or row.get("date")
            or ""
        )
        if not period:
            raise ValueError("each row must contain period, month, day, or date")
        values_by_period[period] = values_by_period.get(period, 0.0) + float(row["value"])

    return [
        {
            "period": period,
            "value": values_by_period.get(period, float(default_value)),
            "observed": period in values_by_period,
        }
        for period in periods
    ]


def load_churn_counts(
    db_path: Path = DEFAULT_DB,
    *,
    region: str = DEFAULT_REGION,
    start_date: str = DEFAULT_START_DATE,
    end_date: str = DEFAULT_END_DATE,
    frequency: str = "monthly",
) -> list[dict[str, Any]]:
    """Load sparse churn counts; gap filling happens in Python, not in SQL."""

    grain = _frequency(frequency)
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must be on or before end_date")
    if not Path(db_path).is_file():
        raise FileNotFoundError(f"database not found: {db_path}")

    period_expression = (
        "strftime('%Y-%m', ce.churned_at)"
        if grain == "monthly"
        else "date(ce.churned_at)"
    )
    sql = f"""
    SELECT {period_expression} AS period,
           COUNT(*) AS value
    FROM churn_events AS ce
    JOIN accounts AS a ON a.account_id = ce.account_id
    WHERE a.region = ?
      AND ce.churned_at >= ?
      AND ce.churned_at < date(?, '+1 day')
    GROUP BY period
    ORDER BY period
    """
    connection = connect_readonly(db_path)
    try:
        rows = connection.execute(
            sql,
            (region, start.isoformat(), end.isoformat()),
        ).fetchall()
    finally:
        connection.close()
    return [{"period": str(period), "value": float(value)} for period, value in rows]


def load_churn_series(
    db_path: Path = DEFAULT_DB,
    *,
    region: str = DEFAULT_REGION,
    start_date: str = DEFAULT_START_DATE,
    end_date: str = DEFAULT_END_DATE,
    frequency: str = "monthly",
) -> dict[str, Any]:
    """Load a continuous churn series and retain source coverage metadata."""

    grain = _frequency(frequency)
    raw_rows = load_churn_counts(
        db_path,
        region=region,
        start_date=start_date,
        end_date=end_date,
        frequency=grain,
    )
    series = build_continuous_series(
        raw_rows,
        start_date=start_date,
        end_date=end_date,
        frequency=grain,
    )
    return {
        "series": series,
        "raw_rows": raw_rows,
        "metadata": {
            "source_table": "churn_events",
            "dimension": "accounts.region",
            "region": region,
            "metric": "churn_events",
            "frequency": grain,
            "data_window": {
                "start": series[0]["period"] if series else None,
                "end": series[-1]["period"] if series else None,
                "points": len(series),
            },
            "raw_nonzero_periods": len(raw_rows),
            "zero_filled_periods": len(series) - len(raw_rows),
        },
    }


def load_regions(db_path: Path = DEFAULT_DB) -> list[str]:
    """Load sorted customer regions eligible for a portfolio anomaly scan."""
    if not Path(db_path).is_file():
        raise FileNotFoundError(f"database not found: {db_path}")
    connection = connect_readonly(db_path)
    try:
        rows = connection.execute(
            "SELECT DISTINCT region FROM accounts ORDER BY region"
        ).fetchall()
    finally:
        connection.close()
    return [str(row[0]) for row in rows if row[0]]


def _rolling_robust_stats(
    values: list[float],
    index: int,
    window: int,
    minimum_sigma: float,
) -> tuple[float, float, float, float]:
    """Estimate a rolling median and robust MAD noise scale."""
    history = values[max(0, index - window) : index]
    if not history:
        raise ValueError("an anomaly evaluation requires preceding history")
    center = statistics.median(history)
    mad = statistics.median(abs(value - center) for value in history)
    robust_sigma = 1.4826 * mad
    # A unit floor is appropriate for event counts: a sparse history of zeros
    # must not make every single event an infinite-score anomaly. It still lets
    # a sustained multi-event spike separate clearly from isolated churn.
    noise_floor = max(minimum_sigma, math.sqrt(max(abs(center), 1.0)))
    sigma = max(robust_sigma, noise_floor)
    return center, mad, robust_sigma, sigma


def _rolling_mean_baseline(
    values: list[float],
    index: int,
    window: int,
    sigma_multiplier: float = 3.0,
) -> dict[str, Any]:
    """Build a rolling mean and three-sigma comparison band."""
    history = values[max(0, index - window) : index]
    if not history:
        raise ValueError("baseline evaluation requires preceding history")
    mean = statistics.fmean(history)
    stddev = statistics.pstdev(history)
    upper = mean + sigma_multiplier * stddev
    lower = mean - sigma_multiplier * stddev
    actual = values[index]
    if actual > upper:
        direction = "rise"
    elif actual < lower:
        direction = "drop"
    else:
        direction = "normal"
    return {
        "method": "rolling_mean_3sigma",
        "mean": mean,
        "stddev": stddev,
        "upper": upper,
        "lower": lower,
        "flagged": direction != "normal",
        "direction": direction,
    }


def _severity(z_score: float, threshold: float) -> str:
    """Map a robust z-score to a severity label."""
    absolute = abs(z_score)
    if absolute >= 6.0:
        return "Critical"
    if absolute >= 4.5:
        return "High"
    if absolute >= threshold:
        return "Medium"
    return "Low"


def _score_severity(score: float) -> str:
    """Map a normalized anomaly score to a severity label."""
    if score > 0.8:
        return "Critical"
    if score > 0.6:
        return "High"
    if score > 0.4:
        return "Medium"
    return "Low"


def _detection_indices(
    periods: list[str],
    frequency: str,
    detection_start: str | None,
    detection_end: str | None,
) -> tuple[int, int]:
    """Resolve the requested detection window to series indexes."""
    if not periods:
        raise ValueError("series must not be empty")
    if detection_start is None and detection_end is None:
        return max(1, len(periods) - 12), len(periods) - 1
    if detection_start is None or detection_end is None:
        raise ValueError("detection_start and detection_end must be provided together")

    normalized_start = _period_for(_parse_date(detection_start, "detection_start"), frequency)
    normalized_end = _period_for(_parse_date(detection_end, "detection_end"), frequency)
    indices = [
        index
        for index, period in enumerate(periods)
        if normalized_start <= period <= normalized_end
    ]
    if not indices:
        raise ValueError("detection window does not overlap the series")
    return min(indices), max(indices)


def detect_series_anomalies(
    series: list[dict[str, Any]],
    *,
    frequency: str = "monthly",
    detection_start: str | None = None,
    detection_end: str | None = None,
    baseline_window: int = DEFAULT_BASELINE_WINDOW,
    threshold: float = DEFAULT_THRESHOLD,
    minimum_sigma: float = DEFAULT_MINIMUM_SIGMA,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Detect churn anomalies in the requested range, using earlier history only."""

    grain = _frequency(frequency)
    if not series:
        raise ValueError("series must not be empty")
    if baseline_window < 2:
        raise ValueError("baseline_window must be at least 2")
    if threshold <= 0:
        raise ValueError("threshold must be positive")
    if minimum_sigma <= 0:
        raise ValueError("minimum_sigma must be positive")

    periods = [str(row["period"]) for row in series]
    values = [float(row["value"]) for row in series]
    first_index, last_index = _detection_indices(
        periods,
        grain,
        detection_start,
        detection_end,
    )
    if first_index == 0:
        raise ValueError("at least one historical point is required before detection")

    points: list[dict[str, Any]] = []
    for index in range(first_index, last_index + 1):
        actual = values[index]
        center, mad, robust_sigma, sigma = _rolling_robust_stats(
            values,
            index,
            baseline_window,
            minimum_sigma,
        )
        z_score = (actual - center) / sigma
        flagged = abs(z_score) >= threshold
        direction = "rise" if z_score > 0 else "drop" if z_score < 0 else "normal"
        baseline = _rolling_mean_baseline(values, index, baseline_window)
        base_score = (
            min(abs(z_score) / max(2.0 * threshold, 1e-9), 1.0)
            if flagged
            else 0.0
        )
        points.append(
            {
                "period": periods[index],
                "actual": actual,
                "expected": round(center, 4),
                "deviation": round(actual - center, 4),
                "mad": round(mad, 4),
                "robust_sigma": round(robust_sigma, 4),
                "effective_sigma": round(sigma, 4),
                "z_score": round(z_score, 4),
                "base_score": round(base_score, 4),
                # Keep score as the base value for consumers that need to
                # separate statistical deviation from duration adjustment.
                "score": round(base_score, 4),
                "duration_boost": 0.0,
                "adjusted_score": round(base_score, 4),
                "severity": _severity(z_score, threshold),
                "adjusted_severity": _severity(z_score, threshold),
                "direction": direction,
                "flagged": flagged,
                "baseline_flagged": baseline["flagged"],
                "baseline": baseline,
            }
        )

    flagged_points = [point for point in points if point["flagged"]]
    intervals: list[dict[str, Any]] = []
    if flagged_points:
        flagged_by_period = {point["period"]: point for point in points}
        position_by_period = {period: index for index, period in enumerate(periods)}
        start_position = None
        previous_position = None
        for point in flagged_points:
            current_position = position_by_period[point["period"]]
            if start_position is None:
                start_position = current_position
            elif previous_position is not None and current_position != previous_position + 1:
                intervals.append(
                    _build_interval(
                        periods,
                        start_position,
                        previous_position,
                        flagged_by_period,
                    )
                )
                start_position = current_position
            previous_position = current_position
        intervals.append(
            _build_interval(
                periods,
                start_position,
                previous_position,
                flagged_by_period,
            )
        )

    for anomaly in flagged_points:
        corroboration = (
            "the rolling mean + 3-sigma baseline agrees"
            if anomaly["baseline_flagged"]
            else "the rolling mean + 3-sigma baseline does not flag it"
        )
        anomaly["reasons"] = [
            (
                f"Observed {anomaly['actual']:.0f} churn events versus a robust "
                f"expected level of {anomaly['expected']:.2f}."
            ),
            (
                f"Deviation is {abs(anomaly['z_score']):.2f} robust sigmas, "
                f"above the {threshold:.2f} threshold; {corroboration}."
            ),
            (
                f"Direction is {anomaly['direction']} with an absolute change "
                f"of {abs(anomaly['deviation']):.0f} events."
            ),
        ]
        if anomaly["duration_boost"] > 0:
            anomaly["reasons"].append(
                f"Persistence adds {anomaly['duration_boost']:.2f} to the score "
                "for consecutive anomalous periods."
            )

    robust_flagged = {point["period"] for point in flagged_points}
    baseline_flagged = {
        point["period"] for point in points if point["baseline_flagged"]
    }
    overall_score = max(
        (point["adjusted_score"] for point in flagged_points),
        default=0.0,
    )
    overall_severity = (
        max(
            (point["adjusted_severity"] for point in flagged_points),
            key=_SEVERITY_RANK.get,
        )
        if flagged_points
        else "Low"
    )
    detection_window = {
        "start": points[0]["period"],
        "end": points[-1]["period"],
        "points": len(points),
    }
    result_metadata = dict(metadata or {})
    result_metadata.setdefault(
        "history_window",
        {
            "start": periods[0],
            "end": periods[first_index - 1],
            "points": first_index,
        },
    )

    return {
        "status": "success" if flagged_points else "no_anomaly",
        "metric": "churn_events",
        "frequency": grain,
        "method": "rolling_median_mad_with_duration",
        "score": round(overall_score, 4),
        "severity": overall_severity,
        "threshold": threshold,
        "detection_window": detection_window,
        "metadata": result_metadata,
        "anomalies": flagged_points,
        "intervals": intervals,
        "points": points,
        "baseline_comparison": {
            "method": "rolling_mean_3sigma",
            "robust_flagged_periods": sorted(robust_flagged),
            "baseline_flagged_periods": sorted(baseline_flagged),
            "overlap": sorted(robust_flagged & baseline_flagged),
            "baseline_only": sorted(baseline_flagged - robust_flagged),
            "robust_only": sorted(robust_flagged - baseline_flagged),
        },
    }


def _build_interval(
    periods: list[str],
    start_position: int,
    end_position: int,
    flagged_by_period: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Summarize consecutive flagged points as one anomaly interval."""
    interval_points = [
        flagged_by_period[periods[index]]
        for index in range(start_position, end_position + 1)
        if periods[index] in flagged_by_period
    ]
    peak = max(interval_points, key=lambda point: point["base_score"])
    duration_boost = min(
        max(len(interval_points) - 1, 0) * DURATION_BOOST_PER_PERIOD,
        MAX_DURATION_BOOST,
    )
    for point in interval_points:
        point["duration_boost"] = round(duration_boost, 4)
        point["adjusted_score"] = round(
            min(point["base_score"] + duration_boost, 1.0),
            4,
        )
        point["adjusted_severity"] = max(
            (point["severity"], _score_severity(point["adjusted_score"])),
            key=_SEVERITY_RANK.get,
        )

    peak_adjusted_score = min(peak["base_score"] + duration_boost, 1.0)
    return {
        "affected_period": {
            "start": periods[start_position],
            "end": periods[end_position],
        },
        "duration_periods": len(interval_points),
        "direction": peak["direction"],
        "peak_score": peak["base_score"],
        "peak_base_score": peak["base_score"],
        "duration_boost": round(duration_boost, 4),
        "adjusted_score": round(peak_adjusted_score, 4),
        "adjusted_severity": _score_severity(peak_adjusted_score),
        "peak_period": peak["period"],
        "mean_score": round(
            statistics.fmean(point["base_score"] for point in interval_points),
            4,
        ),
        "mean_adjusted_score": round(
            statistics.fmean(point["adjusted_score"] for point in interval_points),
            4,
        ),
    }


def detect_churn_anomalies(
    db_path: Path = DEFAULT_DB,
    *,
    region: str = DEFAULT_REGION,
    start_date: str = DEFAULT_START_DATE,
    end_date: str = DEFAULT_END_DATE,
    frequency: str = "monthly",
    detection_start: str | None = None,
    detection_end: str | None = None,
    baseline_window: int = DEFAULT_BASELINE_WINDOW,
    threshold: float = DEFAULT_THRESHOLD,
) -> dict[str, Any]:
    """Load churn data and return a structured detection result or error."""

    try:
        loaded = load_churn_series(
            db_path,
            region=region,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
        )
        return detect_series_anomalies(
            loaded["series"],
            frequency=frequency,
            detection_start=detection_start,
            detection_end=detection_end,
            baseline_window=baseline_window,
            threshold=threshold,
            metadata=loaded["metadata"],
        )
    except (FileNotFoundError, sqlite3.Error, ValueError) as error:
        return {
            "status": "error",
            "metric": "churn_events",
            "region": region,
            "frequency": frequency,
            "error": f"Churn anomaly detection unavailable: {error}",
        }


def scan_churn_anomalies(
    db_path: Path = DEFAULT_DB,
    *,
    regions: tuple[str, ...] | None = None,
    start_date: str = DEFAULT_START_DATE,
    end_date: str = DEFAULT_END_DATE,
    frequency: str = "monthly",
    detection_start: str | None = None,
    detection_end: str | None = None,
    baseline_window: int = DEFAULT_BASELINE_WINDOW,
    threshold: float = DEFAULT_THRESHOLD,
) -> dict[str, Any]:
    """Scan churn anomalies across all configured or requested regions."""
    try:
        requested_regions = tuple(
            dict.fromkeys(region for region in (regions or load_regions(db_path)))
        )
        if not requested_regions:
            raise ValueError("at least one region is required")
        results_by_region: dict[str, dict[str, Any]] = {}
        errors: list[dict[str, str]] = []
        incidents: list[dict[str, Any]] = []
        for region in requested_regions:
            result = detect_churn_anomalies(
                db_path,
                region=region,
                start_date=start_date,
                end_date=end_date,
                frequency=frequency,
                detection_start=detection_start,
                detection_end=detection_end,
                baseline_window=baseline_window,
                threshold=threshold,
            )
            results_by_region[region] = result
            if result.get("status") == "error":
                message = str(result.get("error", "region scan failed"))
                errors.append({"region": region, "error": message})
                continue
            for anomaly in result.get("anomalies", []):
                incidents.append(
                    {
                        "region": region,
                        "period": anomaly["period"],
                        "actual": anomaly["actual"],
                        "expected": anomaly["expected"],
                        "direction": anomaly["direction"],
                        "severity": anomaly.get(
                            "adjusted_severity",
                            anomaly["severity"],
                        ),
                        "score": anomaly.get(
                            "adjusted_score",
                            anomaly["score"],
                        ),
                        "z_score": anomaly["z_score"],
                        "reasons": anomaly.get("reasons", []),
                    }
                )
        severity_rank = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}
        incidents.sort(
            key=lambda item: (
                severity_rank.get(item["severity"], 0),
                item["score"],
                item["actual"],
            ),
            reverse=True,
        )
        successful = len(requested_regions) - len(errors)
        status = (
            "error"
            if successful == 0
            else "success"
            if incidents
            else "no_anomaly"
        )
        return {
            "status": status,
            "metric": "churn_events",
            "method": "regional_robust_anomaly_scan",
            "scanned_regions": list(requested_regions),
            "successful_regions": successful,
            "failed_regions": errors,
            "primary_region": incidents[0]["region"] if incidents else None,
            "primary_period": incidents[0]["period"] if incidents else None,
            "affected_regions": sorted({incident["region"] for incident in incidents}),
            "incidents": incidents,
            "results_by_region": results_by_region,
            "source": {
                "tables": ["accounts", "churn_events"],
                "frequency": frequency,
                "start_date": start_date,
                "end_date": end_date,
                "detection_start": detection_start,
                "detection_end": detection_end,
            },
        }
    except (FileNotFoundError, sqlite3.Error, ValueError) as error:
        return {
            "status": "error",
            "metric": "churn_events",
            "method": "regional_robust_anomaly_scan",
            "error": f"Regional churn anomaly scan unavailable: {error}",
        }


def format_churn_report(result: dict[str, Any]) -> str:
    """Render an anomaly result as a concise text report."""
    if result.get("status") == "error":
        return str(result.get("error", "Churn anomaly detection failed."))

    lines = [
        "Churn Anomaly Detection Report",
        f"Region: {result.get('metadata', {}).get('region', DEFAULT_REGION)}",
        f"Score: {result['score']:.4f} ({result['severity']})",
        f"Detection window: {result['detection_window']['start']} to "
        f"{result['detection_window']['end']}",
    ]
    if not result["anomalies"]:
        lines.append("No significant churn anomaly was detected.")
        return "\n".join(lines)

    for interval in result["intervals"]:
        affected = interval["affected_period"]
        lines.append(
            f"- {affected['start']} to {affected['end']}: "
            f"{interval['direction']}, {interval['duration_periods']} period(s), "
            f"base {interval['peak_score']:.4f}, "
            f"duration +{interval['duration_boost']:.2f}, "
            f"adjusted {interval['adjusted_score']:.4f}"
        )
    primary = max(result["anomalies"], key=lambda point: point["score"])
    lines.append("Evidence:")
    lines.extend(f"- {reason}" for reason in primary["reasons"])
    return "\n".join(lines)


def format_churn_scan_report(result: dict[str, Any]) -> str:
    """Render a ranked multi-region anomaly scan."""
    if result.get("status") == "error":
        return str(result.get("error", "Regional churn scan failed."))
    lines = [
        "Regional Churn Anomaly Scan",
        (
            f"Regions scanned: {len(result['scanned_regions'])}; "
            f"successful: {result['successful_regions']}"
        ),
    ]
    if not result["incidents"]:
        lines.append("No significant churn anomalies were detected.")
        return "\n".join(lines)
    for incident in result["incidents"][:10]:
        lines.append(
            f"- {incident['region']} {incident['period']}: "
            f"{incident['direction']}, {incident['actual']:.0f} events, "
            f"{incident['severity']}, score {incident['score']:.4f}"
        )
    if result["failed_regions"]:
        lines.append(
            "Partial failures: "
            + ", ".join(item["region"] for item in result["failed_regions"])
        )
    return "\n".join(lines)


def main() -> int:
    """Run the churn-anomaly CLI and print JSON or a text report."""
    parser = argparse.ArgumentParser(description="Detect churn anomalies.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--frequency", choices=("daily", "monthly"), default="monthly")
    parser.add_argument("--start-date", default=DEFAULT_START_DATE)
    parser.add_argument("--end-date", default=DEFAULT_END_DATE)
    parser.add_argument("--detection-start")
    parser.add_argument("--detection-end")
    parser.add_argument("--baseline-window", type=int, default=DEFAULT_BASELINE_WINDOW)
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument(
        "--scan-regions",
        action="store_true",
        help="Scan all customer regions and rank anomalies.",
    )
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()

    if args.scan_regions:
        result = scan_churn_anomalies(
            args.db,
            start_date=args.start_date,
            end_date=args.end_date,
            frequency=args.frequency,
            detection_start=args.detection_start,
            detection_end=args.detection_end,
            baseline_window=args.baseline_window,
            threshold=args.threshold,
        )
    else:
        result = detect_churn_anomalies(
            args.db,
            region=args.region,
            start_date=args.start_date,
            end_date=args.end_date,
            frequency=args.frequency,
            detection_start=args.detection_start,
            detection_end=args.detection_end,
            baseline_window=args.baseline_window,
            threshold=args.threshold,
        )
    if args.report:
        print(
            format_churn_scan_report(result)
            if args.scan_regions
            else format_churn_report(result)
        )
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("status") != "error" else 1


if __name__ == "__main__":
    raise SystemExit(main())
