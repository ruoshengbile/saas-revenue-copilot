#!/usr/bin/env python3
"""Validate the B5.1 NDJSON event contract."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.fake_llm import FakeLLM
from agent.main_agent import build_agent_graph
from agent.minimal_text2sql import build_graph as build_text2sql_graph
from agent.streaming import stream_graph_ndjson


DEFAULT_CASES = PROJECT_ROOT / "evals" / "streaming_cases.yaml"


def _validate_case(case: dict, graph) -> list[str]:
    """Validate one evaluation case against expected fields."""
    failures: list[str] = []
    payloads = [
        json.loads(line)
        for line in stream_graph_ndjson(
            graph,
            question=case["prompt"],
            thread_id=case["id"],
        )
    ]
    event_types = [payload["type"] for payload in payloads]
    if event_types != case["expected_event_types"]:
        failures.append(
            f"event types: expected {case['expected_event_types']}, got {event_types}"
        )
    if [payload["sequence"] for payload in payloads] != list(range(len(payloads))):
        failures.append("sequences are not contiguous from zero")
    if payloads[-1].get("data", {}).get("status") != case["final_status"]:
        failures.append(
            "final status: expected "
            f"{case['final_status']}, got "
            f"{payloads[-1].get('data', {}).get('status')}"
        )
    if "verification_status" in case:
        verification_event = next(
            (
                payload
                for payload in payloads
                if payload.get("type") == "verification"
            ),
            None,
        )
        actual = (
            verification_event.get("data", {}).get("status")
            if verification_event
            else None
        )
        if actual != case["verification_status"]:
            failures.append(
                "verification status: expected "
                f"{case['verification_status']}, got {actual}"
            )
    return failures


def main() -> int:
    """Run streaming contract cases and report pass or failure counts."""
    parser = argparse.ArgumentParser(description="Validate stream events.")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    args = parser.parse_args()

    payload = yaml.safe_load(args.cases.read_text(encoding="utf-8"))
    cases = payload.get("cases", [])
    if not cases:
        print("No streaming cases found.", file=sys.stderr)
        return 2

    sql_graph = build_text2sql_graph(planner=FakeLLM(), audit_path=False)
    graph = build_agent_graph(text2sql_graph=sql_graph)
    failures = 0
    for case in cases:
        case_id = case.get("id", "<missing-id>")
        case_failures = _validate_case(case, graph)
        if case_failures:
            failures += 1
            print(f"FAIL {case_id}: {'; '.join(case_failures)}")
        else:
            print(f"PASS {case_id}")

    print(f"\n{len(cases) - failures}/{len(cases)} streaming cases passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
