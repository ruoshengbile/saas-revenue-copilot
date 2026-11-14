#!/usr/bin/env python3
"""Validate main-agent routing with the offline Gold fixture."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.fake_llm import FakeLLM
from agent.main_agent import build_agent_graph
from agent.minimal_text2sql import build_graph as build_text2sql_graph


DEFAULT_CASES = PROJECT_ROOT / "evals" / "routing_cases.yaml"


def _validate_case(case: dict, graph) -> list[str]:
    """Validate one evaluation case against expected fields."""
    expected = case["expected"]
    result = graph.invoke({"question": case["prompt"]})
    failures: list[str] = []

    if result.get("route") != expected["route"]:
        failures.append(
            f"route: expected {expected['route']}, got {result.get('route')}"
        )
    if result.get("status") != expected["status"]:
        failures.append(
            f"status: expected {expected['status']}, got {result.get('status')}"
        )
    if "verification_status" in expected:
        actual = result.get("verification_result", {}).get("status")
        if actual != expected["verification_status"]:
            failures.append(
                "verification_status: expected "
                f"{expected['verification_status']}, got {actual}"
            )

    analysis_result = result.get("analysis_result", {})
    analysis_requests = result.get("analysis_requests", [])
    analysis_results = result.get("analysis_results", [])
    if "actions" in expected:
        actual = [request.get("action") for request in analysis_requests]
        if actual != expected["actions"]:
            failures.append(
                f"actions: expected {expected['actions']}, got {actual}"
            )
    if "analysis_statuses" in expected:
        actual = [item.get("status") for item in analysis_results]
        if actual != expected["analysis_statuses"]:
            failures.append(
                "analysis_statuses: expected "
                f"{expected['analysis_statuses']}, got {actual}"
            )
    if "action" in expected and analysis_result.get("action") != expected["action"]:
        failures.append(
            f"action: expected {expected['action']}, "
            f"got {analysis_result.get('action')}"
        )
    if "forecast_points" in expected:
        actual = len(analysis_result.get("forecast", []))
        if actual != expected["forecast_points"]:
            failures.append(
                f"forecast_points: expected {expected['forecast_points']}, got {actual}"
            )
    if "flagged_periods" in expected:
        actual = [
            anomaly["period"]
            for anomaly in analysis_result.get("anomalies", [])
        ]
        if actual != expected["flagged_periods"]:
            failures.append(
                f"flagged_periods: expected {expected['flagged_periods']}, got {actual}"
            )
    if "primary_dimension" in expected:
        actual = analysis_result.get("primary_dimension")
        if actual != expected["primary_dimension"]:
            failures.append(
                f"primary_dimension: expected {expected['primary_dimension']}, "
                f"got {actual}"
            )
    if "plan_root_causes" in expected:
        actual = analysis_result.get("root_causes", {}).get("plan")
        if actual != expected["plan_root_causes"]:
            failures.append(
                f"plan_root_causes: expected {expected['plan_root_causes']}, "
                f"got {actual}"
            )
    return failures


def main() -> int:
    """Run routing cases and report pass or failure counts."""
    parser = argparse.ArgumentParser(description="Validate agent routing.")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    args = parser.parse_args()

    payload = yaml.safe_load(args.cases.read_text(encoding="utf-8"))
    cases = payload.get("cases", [])
    if not cases:
        print("No routing cases found.", file=sys.stderr)
        return 2

    sql_graph = build_text2sql_graph(
        planner=FakeLLM(),
        audit_path=False,
    )
    graph = build_agent_graph(text2sql_graph=sql_graph)
    failures = 0
    for case in cases:
        case_id = case.get("id", "<missing-id>")
        try:
            case_failures = _validate_case(case, graph)
        except Exception as error:  # noqa: BLE001 - report every case
            case_failures = [str(error)]
        if case_failures:
            failures += 1
            print(f"FAIL {case_id}: {'; '.join(case_failures)}")
        else:
            print(f"PASS {case_id}")

    print(f"\n{len(cases) - failures}/{len(cases)} routing cases passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
