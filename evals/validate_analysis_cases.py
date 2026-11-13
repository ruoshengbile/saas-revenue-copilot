#!/usr/bin/env python3
"""Run reproducible analysis cases against the SaaS SQLite database."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.analysis.anomaly import (
    _SEVERITY_RANK,
    detect_churn_anomalies,
    load_churn_series,
    scan_churn_anomalies,
)
from agent.analysis.attribution import attribute_mrr_change


DEFAULT_DB = PROJECT_ROOT / "data" / "saas.db"
DEFAULT_CASES = PROJECT_ROOT / "evals" / "analysis_cases.yaml"


def _load_series(case: dict, db_path: Path) -> dict:
    """Load the analysis series required by an evaluation case."""
    return load_churn_series(
        db_path,
        region=case.get("region", "APAC"),
        start_date=case["start_date"],
        end_date=case["end_date"],
        frequency=case.get("frequency", "monthly"),
    )


def _validate_case(case: dict, db_path: Path) -> list[str]:
    """Validate one evaluation case against expected fields."""
    failures: list[str] = []
    expected = case.get("expected", {})
    category = case.get("category")

    if category == "mrr_attribution":
        result = attribute_mrr_change(
            db_path,
            baseline_date=case["baseline_date"],
            current_date=case["current_date"],
        )
        expected_net_delta = expected.get("net_delta")
        if expected_net_delta is not None and result.get("net_delta") != expected_net_delta:
            failures.append(
                f"net_delta: expected {expected_net_delta}, got {result.get('net_delta')}"
            )
        if "status" in expected and result.get("status") != expected["status"]:
            failures.append(
                f"status: expected {expected['status']}, got {result.get('status')}"
            )
        if (
            "primary_dimension" in expected
            and result.get("primary_dimension") != expected["primary_dimension"]
        ):
            failures.append(
                "primary_dimension: expected "
                f"{expected['primary_dimension']}, got {result.get('primary_dimension')}"
            )
        if "reconciled" in expected:
            actual_reconciled = result.get("reconciliation", {}).get("valid")
            if actual_reconciled != expected["reconciled"]:
                failures.append(
                    f"reconciled: expected {expected['reconciled']}, "
                    f"got {actual_reconciled}"
                )
        for dimension, expected_elements in expected.get("root_causes", {}).items():
            actual_elements = result.get("root_causes", {}).get(dimension)
            if actual_elements != expected_elements:
                failures.append(
                    f"root_causes.{dimension}: expected {expected_elements}, "
                    f"got {actual_elements}"
                )
        return failures

    if category == "anomaly_data_quality":
        loaded = _load_series(case, db_path)
        series = loaded["series"]
        checks = {
            "data_points": len(series),
            "total_churn_events": sum(row["value"] for row in series),
            "zero_churn_days": sum(row["value"] == 0 for row in series),
        }
        for name, actual in checks.items():
            if name in expected and actual != expected[name]:
                failures.append(f"{name}: expected {expected[name]}, got {actual}")
        return failures

    if category == "anomaly_scan":
        result = scan_churn_anomalies(
            db_path,
            start_date=case["start_date"],
            end_date=case["end_date"],
            frequency=case.get("frequency", "monthly"),
            detection_start=case.get("detection_start"),
            detection_end=case.get("detection_end"),
        )
        for field_name in (
            "status",
            "primary_region",
            "primary_period",
            "affected_regions",
            "successful_regions",
        ):
            if (
                field_name in expected
                and result.get(field_name) != expected[field_name]
            ):
                failures.append(
                    f"{field_name}: expected {expected[field_name]}, "
                    f"got {result.get(field_name)}"
                )
        return failures

    result = detect_churn_anomalies(
        db_path,
        region=case.get("region", "APAC"),
        start_date=case["start_date"],
        end_date=case["end_date"],
        frequency=case.get("frequency", "monthly"),
        detection_start=case.get("detection_start"),
        detection_end=case.get("detection_end"),
    )
    if "status" in expected and result.get("status") != expected["status"]:
        failures.append(
            f"status: expected {expected['status']}, got {result.get('status')}"
        )
    flagged = [point["period"] for point in result.get("anomalies", [])]
    if "flagged_periods" in expected and flagged != expected["flagged_periods"]:
        failures.append(
            f"flagged_periods: expected {expected['flagged_periods']}, got {flagged}"
        )
    if "excluded_periods" in expected:
        unexpected = sorted(set(flagged) & set(expected["excluded_periods"]))
        if unexpected:
            failures.append(f"excluded_periods were flagged: {unexpected}")
    if "direction" in expected:
        directions = {point["direction"] for point in result.get("anomalies", [])}
        if expected["direction"] not in directions:
            failures.append(
                f"direction: expected {expected['direction']}, got {sorted(directions)}"
            )
    if "minimum_severity" in expected:
        expected_rank = _SEVERITY_RANK[expected["minimum_severity"]]
        actual_rank = _SEVERITY_RANK.get(result.get("severity", "Low"), 0)
        if actual_rank < expected_rank:
            failures.append(
                f"severity: expected at least {expected['minimum_severity']}, "
                f"got {result.get('severity')}"
            )
    comparison = result.get("baseline_comparison", {})
    for period in expected.get("baseline_overlap_periods", []):
        if period not in comparison.get("overlap", []):
            failures.append(f"baseline comparison does not overlap at {period}")
    if "detection_points" in expected:
        actual_points = result.get("detection_window", {}).get("points")
        if actual_points != expected["detection_points"]:
            failures.append(
                f"detection_points: expected {expected['detection_points']}, "
                f"got {actual_points}"
            )
    return failures


def main() -> int:
    """Run direct analysis cases and report pass or failure counts."""
    parser = argparse.ArgumentParser(description="Validate analysis cases.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    args = parser.parse_args()

    if not args.db.exists():
        print(f"Database not found: {args.db}", file=sys.stderr)
        return 2
    payload = yaml.safe_load(args.cases.read_text(encoding="utf-8"))
    cases = payload.get("cases", [])
    if not cases:
        print("No analysis cases found.", file=sys.stderr)
        return 2

    failures = 0
    for case in cases:
        case_id = case.get("id", "<missing-id>")
        try:
            case_failures = _validate_case(case, args.db)
        except Exception as error:  # noqa: BLE001 - each case needs a clear result
            case_failures = [str(error)]
        if case_failures:
            failures += 1
            print(f"FAIL {case_id}: {'; '.join(case_failures)}")
        else:
            print(f"PASS {case_id}")

    print(f"\n{len(cases) - failures}/{len(cases)} analysis cases passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
