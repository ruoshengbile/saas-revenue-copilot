#!/usr/bin/env python3
"""Explainable MRR change attribution for the SaaS project.

This first version borrows the Adtributor result contract (ranked dimensions,
root-cause elements and coverage) but uses exact MRR snapshot deltas instead
of a distribution-surprise model. Every dimension therefore reconciles to the
same net MRR change.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from agent.db import connect_readonly


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = PROJECT_ROOT / "data" / "saas.db"
DEFAULT_BASELINE_DATE = "2026-08-31"
DEFAULT_CURRENT_DATE = "2026-09-30"
DEFAULT_DIMENSIONS = ("plan", "region", "sales_rep")
DEFAULT_COVERAGE_THRESHOLD = 0.7
DEFAULT_MAX_ROOT_CAUSES = 3
SUPPORTED_DIMENSIONS = frozenset(DEFAULT_DIMENSIONS)
SUPPORTED_DIRECTIONS = frozenset(("drop", "rise"))


def _parse_date(value: str, name: str) -> date:
    """Parse and validate an ISO date string."""
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD)") from error


def _dimension_sql(dimension: str) -> str:
    """Build the validated snapshot SQL for one attribution dimension."""
    if dimension == "plan":
        return """
        WITH dates(period_end) AS (VALUES (?), (?))
        SELECT dim.plan_name AS element,
               ROUND(SUM(CASE WHEN d.period_end = ? THEN s.mrr_amount ELSE 0 END), 2)
                   AS baseline_mrr,
               ROUND(SUM(CASE WHEN d.period_end = ? THEN s.mrr_amount ELSE 0 END), 2)
                   AS current_mrr
        FROM plans AS dim
        CROSS JOIN dates AS d
        LEFT JOIN subscriptions AS s
          ON s.plan_id = dim.plan_id
         AND s.start_date <= d.period_end
         AND (s.end_date IS NULL OR s.end_date > d.period_end)
        GROUP BY dim.plan_id, dim.plan_name
        ORDER BY current_mrr - baseline_mrr
        """
    if dimension == "region":
        return """
        WITH dates(period_end) AS (VALUES (?), (?)),
        dim AS (SELECT DISTINCT region AS value FROM accounts)
        SELECT dim.value AS element,
               ROUND(SUM(CASE WHEN d.period_end = ? THEN s.mrr_amount ELSE 0 END), 2)
                   AS baseline_mrr,
               ROUND(SUM(CASE WHEN d.period_end = ? THEN s.mrr_amount ELSE 0 END), 2)
                   AS current_mrr
        FROM dim
        CROSS JOIN dates AS d
        LEFT JOIN accounts AS a ON a.region = dim.value
        LEFT JOIN subscriptions AS s
          ON s.account_id = a.account_id
         AND s.start_date <= d.period_end
         AND (s.end_date IS NULL OR s.end_date > d.period_end)
        GROUP BY dim.value
        ORDER BY current_mrr - baseline_mrr
        """
    if dimension == "sales_rep":
        return """
        WITH dates(period_end) AS (VALUES (?), (?))
        SELECT dim.rep_name AS element,
               ROUND(SUM(CASE WHEN d.period_end = ? THEN s.mrr_amount ELSE 0 END), 2)
                   AS baseline_mrr,
               ROUND(SUM(CASE WHEN d.period_end = ? THEN s.mrr_amount ELSE 0 END), 2)
                   AS current_mrr
        FROM sales_reps AS dim
        CROSS JOIN dates AS d
        LEFT JOIN accounts AS a ON a.owner_rep_id = dim.rep_id
        LEFT JOIN subscriptions AS s
          ON s.account_id = a.account_id
         AND s.start_date <= d.period_end
         AND (s.end_date IS NULL OR s.end_date > d.period_end)
        GROUP BY dim.rep_id, dim.rep_name
        ORDER BY current_mrr - baseline_mrr
        """
    raise ValueError(
        f"unsupported dimension: {dimension}; choose from {sorted(SUPPORTED_DIMENSIONS)}"
    )


def _validate_snapshot_dates(baseline_date: str, current_date: str) -> tuple[date, date]:
    """Validate an ordered baseline/current snapshot pair."""
    baseline = _parse_date(baseline_date, "baseline_date")
    current = _parse_date(current_date, "current_date")
    if baseline >= current:
        raise ValueError("baseline_date must be before current_date")
    return baseline, current


def _require_database(db_path: Path) -> None:
    """Fail clearly when the analytics database is missing."""
    if not Path(db_path).is_file():
        raise FileNotFoundError(f"database not found: {db_path}")


def load_mrr_snapshot_totals(
    db_path: Path = DEFAULT_DB,
    *,
    baseline_date: str = DEFAULT_BASELINE_DATE,
    current_date: str = DEFAULT_CURRENT_DATE,
) -> dict[str, float]:
    """Load total MRR for two snapshot dates."""
    baseline, current = _validate_snapshot_dates(baseline_date, current_date)
    _require_database(db_path)
    sql = """
    WITH dates(period_end) AS (VALUES (?), (?))
    SELECT ROUND(SUM(CASE WHEN d.period_end = ? THEN s.mrr_amount ELSE 0 END), 2),
           ROUND(SUM(CASE WHEN d.period_end = ? THEN s.mrr_amount ELSE 0 END), 2)
    FROM dates AS d
    JOIN subscriptions AS s
      ON s.start_date <= d.period_end
     AND (s.end_date IS NULL OR s.end_date > d.period_end)
    """
    connection = connect_readonly(db_path)
    try:
        row = connection.execute(
            sql,
            (
                baseline.isoformat(),
                current.isoformat(),
                baseline.isoformat(),
                current.isoformat(),
            ),
        ).fetchone()
    finally:
        connection.close()
    baseline_mrr, current_mrr = (float(row[0] or 0.0), float(row[1] or 0.0))
    return {
        "baseline_mrr": baseline_mrr,
        "current_mrr": current_mrr,
        "delta": round(current_mrr - baseline_mrr, 2),
    }


def load_mrr_snapshot_by_dimension(
    db_path: Path = DEFAULT_DB,
    *,
    dimension: str,
    baseline_date: str = DEFAULT_BASELINE_DATE,
    current_date: str = DEFAULT_CURRENT_DATE,
) -> dict[str, Any]:
    """Load dimension MRR values for two snapshots."""
    baseline, current = _validate_snapshot_dates(baseline_date, current_date)
    _require_database(db_path)
    sql = _dimension_sql(dimension)
    connection = connect_readonly(db_path)
    try:
        rows = connection.execute(
            sql,
            (
                baseline.isoformat(),
                current.isoformat(),
                baseline.isoformat(),
                current.isoformat(),
            ),
        ).fetchall()
    finally:
        connection.close()

    elements = []
    for element, baseline_mrr, current_mrr in rows:
        baseline_value = float(baseline_mrr or 0.0)
        current_value = float(current_mrr or 0.0)
        elements.append(
            {
                "element": str(element),
                "baseline_mrr": round(baseline_value, 2),
                "current_mrr": round(current_value, 2),
                "delta": round(current_value - baseline_value, 2),
            }
        )
    return {
        "dimension": dimension,
        "elements": elements,
        "source_sql": sql.strip(),
    }


def load_churn_reason_breakdown(
    db_path: Path = DEFAULT_DB,
    *,
    baseline_date: str = DEFAULT_BASELINE_DATE,
    current_date: str = DEFAULT_CURRENT_DATE,
) -> dict[str, Any]:
    """Load supporting churn reasons observed inside the comparison window."""
    baseline, current = _validate_snapshot_dates(baseline_date, current_date)
    _require_database(db_path)
    sql = """
    SELECT reason,
           COUNT(*) AS churn_events,
           ROUND(SUM(mrr_lost), 2) AS mrr_lost
    FROM churn_events
    WHERE churned_at > ?
      AND churned_at <= ?
    GROUP BY reason
    ORDER BY mrr_lost DESC, churn_events DESC
    """
    connection = connect_readonly(db_path)
    try:
        rows = connection.execute(
            sql,
            (baseline.isoformat(), current.isoformat()),
        ).fetchall()
    finally:
        connection.close()
    reasons = [
        {
            "reason": str(reason),
            "churn_events": int(count),
            "mrr_lost": round(float(mrr_lost or 0.0), 2),
        }
        for reason, count, mrr_lost in rows
    ]
    return {
        "method": "observed_churn_reason_support",
        "reasons": reasons,
        "source_sql": sql.strip(),
        "note": (
            "Supporting signal only; reason totals are not a reconciled "
            "decomposition of the net MRR delta."
        ),
    }


def _safe_ratio(numerator: float, denominator: float) -> float:
    """Return a division result or zero for a near-zero denominator."""
    if abs(denominator) < 1e-9:
        return 0.0
    return numerator / denominator


def _select_root_causes(
    elements: list[dict[str, Any]],
    *,
    issue_type: str,
    net_delta: float,
    coverage_threshold: float,
    max_root_causes: int,
) -> tuple[list[dict[str, Any]], float]:
    """Select leading contributors until coverage is reached."""
    directional = [
        element
        for element in elements
        if (element["delta"] < 0 if issue_type == "drop" else element["delta"] > 0)
    ]
    directional.sort(key=lambda element: abs(element["delta"]), reverse=True)

    selected: list[dict[str, Any]] = []
    covered = 0.0
    target = abs(net_delta) * coverage_threshold
    for element in directional:
        if len(selected) >= max_root_causes:
            break
        selected.append(element)
        covered += abs(element["delta"])
        if covered >= target:
            break
    return selected, (covered if target > 0 else 0.0)


def attribute_mrr_change(
    db_path: Path = DEFAULT_DB,
    *,
    baseline_date: str = DEFAULT_BASELINE_DATE,
    current_date: str = DEFAULT_CURRENT_DATE,
    dimensions: tuple[str, ...] = DEFAULT_DIMENSIONS,
    issue_type: str = "drop",
    coverage_threshold: float = DEFAULT_COVERAGE_THRESHOLD,
    max_root_causes: int = DEFAULT_MAX_ROOT_CAUSES,
) -> dict[str, Any]:
    """Attribute net MRR movement to plan, region and sales-rep elements."""

    try:
        baseline, current = _validate_snapshot_dates(baseline_date, current_date)
        if issue_type not in SUPPORTED_DIRECTIONS:
            raise ValueError("issue_type must be 'drop' or 'rise'")
        if not 0 < coverage_threshold <= 1:
            raise ValueError("coverage_threshold must be in (0, 1]")
        if max_root_causes < 1:
            raise ValueError("max_root_causes must be positive")
        normalized_dimensions = tuple(dict.fromkeys(dimensions))
        if not normalized_dimensions:
            raise ValueError("at least one dimension is required")
        unsupported = set(normalized_dimensions) - SUPPORTED_DIMENSIONS
        if unsupported:
            raise ValueError(f"unsupported dimensions: {sorted(unsupported)}")

        totals = load_mrr_snapshot_totals(
            db_path,
            baseline_date=baseline.isoformat(),
            current_date=current.isoformat(),
        )
        churn_reason_signals = load_churn_reason_breakdown(
            db_path,
            baseline_date=baseline.isoformat(),
            current_date=current.isoformat(),
        )
        net_delta = totals["delta"]
        expected_direction = (
            "drop" if net_delta < 0 else "rise" if net_delta > 0 else "flat"
        )

        details: dict[str, Any] = {}
        root_causes: dict[str, list[str]] = {}
        ranked_candidates: list[dict[str, Any]] = []
        reconciliation_errors: dict[str, float] = {}

        for dimension in normalized_dimensions:
            loaded = load_mrr_snapshot_by_dimension(
                db_path,
                dimension=dimension,
                baseline_date=baseline.isoformat(),
                current_date=current.isoformat(),
            )
            elements = loaded["elements"]
            dimension_delta = round(sum(element["delta"] for element in elements), 2)
            reconciliation_errors[dimension] = round(
                dimension_delta - net_delta,
                2,
            )
            directional_total = sum(
                abs(element["delta"])
                for element in elements
                if (
                    element["delta"] < 0
                    if issue_type == "drop"
                    else element["delta"] > 0
                )
            )
            offsetting_total = sum(
                element["delta"]
                for element in elements
                if (
                    element["delta"] > 0
                    if issue_type == "drop"
                    else element["delta"] < 0
                )
            )
            for element in elements:
                contribution = (
                    abs(element["delta"])
                    if (
                        element["delta"] < 0
                        if issue_type == "drop"
                        else element["delta"] > 0
                    )
                    else 0.0
                )
                element["contribution_share"] = round(
                    _safe_ratio(contribution, directional_total),
                    4,
                )
                element["net_change_share"] = round(
                    _safe_ratio(contribution, abs(net_delta)),
                    4,
                )
                element["direction"] = (
                    "drop"
                    if element["delta"] < 0
                    else "rise"
                    if element["delta"] > 0
                    else "flat"
                )

            selected, covered = _select_root_causes(
                elements,
                issue_type=issue_type,
                net_delta=net_delta,
                coverage_threshold=coverage_threshold,
                max_root_causes=max_root_causes,
            )
            selected_names = [element["element"] for element in selected]
            if selected_names:
                root_causes[dimension] = selected_names

            primary = selected[0] if selected else max(
                elements,
                key=lambda element: abs(element["delta"]),
                default=None,
            )
            concentration = (
                _safe_ratio(abs(primary["delta"]), abs(net_delta))
                if primary is not None
                else 0.0
            )
            coverage = _safe_ratio(covered, abs(net_delta))
            details[dimension] = {
                "dimension_delta": dimension_delta,
                "directional_delta_total": round(directional_total, 2),
                "offsetting_delta_total": round(offsetting_total, 2),
                "root_cause_elements": selected_names,
                "root_cause_coverage": round(coverage, 4),
                "primary_driver": primary["element"] if primary else None,
                "primary_driver_delta": primary["delta"] if primary else None,
                "primary_driver_share_of_net_change": round(concentration, 4),
                "reason": (
                    f"{selected_names} cover {coverage:.1%} of the net "
                    f"MRR {issue_type}; opposite movements offset "
                    f"{offsetting_total:+,.2f}."
                    if selected_names
                    else f"No elements match the requested {issue_type} direction."
                ),
                "elements": elements,
                "source_sql": loaded["source_sql"],
            }
            if selected_names:
                ranked_candidates.append(
                    {
                        "dimension": dimension,
                        "primary_driver_share": concentration,
                    }
                )

        reconciled = all(abs(error) < 0.01 for error in reconciliation_errors.values())
        direction_matches = expected_direction == issue_type
        if not direction_matches:
            root_causes = {}
            ranked_candidates = []
        status = "success" if direction_matches and root_causes and reconciled else (
            "no_root_cause"
            if direction_matches and not root_causes
            else "no_anomaly_direction"
        )
        ranked_candidates.sort(
            key=lambda candidate: candidate["primary_driver_share"],
            reverse=True,
        )
        ranked_dimensions = [
            candidate["dimension"] for candidate in ranked_candidates
        ]
        primary_dimension = ranked_dimensions[0] if ranked_dimensions else None

        return {
            "status": status,
            "metric": "mrr",
            "method": "snapshot_delta_attribution",
            "issue_type": issue_type,
            "net_delta": net_delta,
            "direction": expected_direction,
            "baseline_mrr": totals["baseline_mrr"],
            "current_mrr": totals["current_mrr"],
            "root_causes": root_causes,
            "ranked_dimensions": ranked_dimensions,
            "primary_dimension": primary_dimension,
            "dimension_details": details,
            "supporting_signals": {
                "churn_reasons": churn_reason_signals,
            },
            "reconciliation": {
                "valid": reconciled,
                "errors_by_dimension": reconciliation_errors,
            },
            "source": {
                "tables": ["subscriptions", "plans", "accounts", "sales_reps"],
                "baseline_date": baseline.isoformat(),
                "current_date": current.isoformat(),
                "metric_definition": (
                    "SUM(subscriptions.mrr_amount) where start_date <= snapshot "
                    "and (end_date is null or end_date > snapshot)"
                ),
                "dimensions": list(normalized_dimensions),
            },
        }
    except (FileNotFoundError, sqlite3.Error, ValueError) as error:
        return {
            "status": "error",
            "metric": "mrr",
            "baseline_date": baseline_date,
            "current_date": current_date,
            "error": f"MRR attribution unavailable: {error}",
        }


def format_attribution_report(result: dict[str, Any]) -> str:
    """Render MRR attribution as a concise text report."""
    if result.get("status") == "error":
        return str(result.get("error", "MRR attribution failed."))

    source = result["source"]
    lines = [
        "MRR Change Attribution Report",
        f"Window: {source['baseline_date']} to {source['current_date']}",
        (
            f"MRR: {result['baseline_mrr']:.2f} -> "
            f"{result['current_mrr']:.2f} (delta {result['net_delta']:+.2f})"
        ),
        f"Status: {result['status']}",
    ]
    if result["status"] != "success":
        lines.append("The requested direction has no significant root cause.")
        return "\n".join(lines)

    lines.append(
        f"Primary dimension: {result['primary_dimension']}; "
        f"ranked dimensions: {', '.join(result['ranked_dimensions'])}"
    )
    for dimension in result["ranked_dimensions"]:
        detail = result["dimension_details"][dimension]
        drivers = ", ".join(detail["root_cause_elements"])
        lines.append(
            f"- {dimension}: {drivers}; coverage "
            f"{detail['root_cause_coverage']:.1%}; dimension delta "
            f"{detail['dimension_delta']:+.2f}"
        )
    signals = result.get("supporting_signals", {}).get(
        "churn_reasons",
        {},
    ).get("reasons", [])
    if signals:
        summary = ", ".join(
            f"{item['reason']} ({item['churn_events']} events, "
            f"MRR lost {item['mrr_lost']:.2f})"
            for item in signals[:3]
        )
        lines.append(f"Supporting churn reasons: {summary}")
    return "\n".join(lines)


def main() -> int:
    """Run the MRR-attribution CLI and print JSON or a text report."""
    parser = argparse.ArgumentParser(description="Attribute an MRR change.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--baseline-date", default=DEFAULT_BASELINE_DATE)
    parser.add_argument("--current-date", default=DEFAULT_CURRENT_DATE)
    parser.add_argument(
        "--dimensions",
        nargs="+",
        choices=sorted(SUPPORTED_DIMENSIONS),
        default=list(DEFAULT_DIMENSIONS),
    )
    parser.add_argument("--issue-type", choices=sorted(SUPPORTED_DIRECTIONS), default="drop")
    parser.add_argument(
        "--coverage-threshold",
        type=float,
        default=DEFAULT_COVERAGE_THRESHOLD,
    )
    parser.add_argument(
        "--max-root-causes",
        type=int,
        default=DEFAULT_MAX_ROOT_CAUSES,
    )
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()

    result = attribute_mrr_change(
        args.db,
        baseline_date=args.baseline_date,
        current_date=args.current_date,
        dimensions=tuple(args.dimensions),
        issue_type=args.issue_type,
        coverage_threshold=args.coverage_threshold,
        max_root_causes=args.max_root_causes,
    )
    if args.report:
        print(format_attribution_report(result))
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("status") != "error" else 1


if __name__ == "__main__":
    raise SystemExit(main())
