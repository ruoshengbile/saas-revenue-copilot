#!/usr/bin/env python3
"""Run controlled failures and produce reproducible diagnosis notes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.llm_text2sql import execute_gold_sql, semantic_rows_match
from agent.minimal_text2sql import build_graph
from agent.observability import classify_failure


DEFAULT_CASES = PROJECT_ROOT / "evals" / "failure_cases.yaml"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "eval" / "failure-review"


class FailurePlanner:
    def __init__(self, case: dict[str, Any]) -> None:
        """Initialize the instance with its required dependencies."""
        self.case = case

    def plan(self, question: str):
        """Return the configured failing or incorrect plan for evaluation."""
        if self.case.get("provider_error"):
            raise RuntimeError(self.case["provider_error"])
        return {
            "category": "controlled_failure",
            "tables": self.case.get("tables", ["subscriptions"]),
            "sql": self.case["sql"],
        }

    def repair(self, question, previous_sql, execution_error):
        """Simulate a planner that cannot repair the failing SQL."""
        return None


def run(output_dir: Path, cases_path: Path = DEFAULT_CASES) -> dict[str, Any]:
    """Run controlled failure cases and write diagnosis artifacts."""
    payload = yaml.safe_load(cases_path.read_text(encoding="utf-8"))
    cases = payload["cases"]
    output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for case in cases:
        graph = build_graph(
            planner=FailurePlanner(case),
            audit_path=output_dir / f"{case['id']}-audit.jsonl",
        )
        result = graph.invoke(
            {
                "question": case["prompt"],
                "request_id": f"failure-{case['id']}",
                "user_id": "eval",
                "thread_id": case["id"],
            }
        )
        semantic_ok = False
        if result.get("execution_status") == "success" and case.get("gold_sql"):
            gold_columns, gold_rows = execute_gold_sql(case["gold_sql"])
            semantic_ok = semantic_rows_match(
                gold_columns,
                gold_rows,
                result.get("columns", []),
                result.get("rows", []),
            )
        failure_category = classify_failure(
            result,
            semantic_match=semantic_ok,
            strict_match=False,
        )
        results.append(
            {
                "id": case["id"],
                "prompt": case["prompt"],
                "execution_status": result.get("execution_status"),
                "failure_category": failure_category,
                "expected_failure_category": case[
                    "expected_failure_category"
                ],
                "classification_passed": (
                    failure_category
                    == case["expected_failure_category"]
                ),
                "error": result.get("error", ""),
                "sql_error_type": result.get("sql_error_type", ""),
                "generated_sql": result.get("sql", ""),
                "root_cause": case["root_cause"],
                "recommendation": case["recommendation"],
            }
        )

    ledger_path = output_dir / "failures.jsonl"
    ledger_path.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in results) + "\n",
        encoding="utf-8",
    )
    lines = ["# Controlled Failure Review", ""]
    for item in results:
        lines.extend(
            [
                f"## {item['id']}",
                f"- Category: `{item['failure_category']}`",
                f"- Classification expected: `{item['expected_failure_category']}`",
                f"- Passed: `{item['classification_passed']}`",
                f"- Root cause: {item['root_cause']}",
                f"- Recommendation: {item['recommendation']}",
                "",
            ]
        )
    report_path = output_dir / "failure-review.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    summary = {
        "total": len(results),
        "classified_correctly": sum(
            item["classification_passed"] for item in results
        ),
        "cases": results,
        "artifacts": {
            "ledger": str(ledger_path),
            "report": str(report_path),
        },
    }
    (output_dir / "failure-summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary


def main() -> int:
    """Run controlled failures and return nonzero on taxonomy mismatch."""
    parser = argparse.ArgumentParser(description="Run controlled failures.")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    summary = run(args.output_dir, args.cases)
    return 0 if summary["classified_correctly"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
