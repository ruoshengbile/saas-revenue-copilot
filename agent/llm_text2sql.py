#!/usr/bin/env python3
"""B2.2: Text2SQL graph backed by a real DeepSeek-compatible model."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any

import yaml

from agent.llm_planner import DeepSeekPlanner
from agent.db import connect_readonly
from agent.minimal_text2sql import DEFAULT_DB, GOLD_QUESTIONS, build_graph, format_result


COLUMN_ALIASES = {
    "churn_count": "churn_events",
    "churn_event_count": "churn_events",
    "churn_events_count": "churn_events",
    "payment_volume": "amount",
    "amount": "payment_amount",
    "total_invoice_amount": "invoice_amount",
    "total_payment_amount": "payment_amount",
    "new_subscription_starts": "new_subscriptions",
    "collected_cash": "payment_amount",
    "monthly_collected_cash": "payment_amount",
    "monthly_payment_amount": "payment_amount",
    "lost_mrr": "mrr_lost",
    "plan": "plan_name",
    "mrr_change": "mrr_delta",
    "mrr_aug_2026": "mrr_aug",
    "mrr_sep_2026": "mrr_sep",
    "aug_mrr": "mrr_aug",
    "sep_mrr": "mrr_sep",
    "aug_2026_mrr": "mrr_aug",
    "sep_2026_mrr": "mrr_sep",
    "august_mrr": "mrr_aug",
    "september_mrr": "mrr_sep",
    "churn_date": "day",
    "churn_month": "month",
    "month_start": "month",
    "month_end": "month",
    "customer_region": "region",
    "account_region": "region",
    "nrr_ratio": "nrr",
    "nrr_percent": "nrr",
}


def canonical_rows(rows: list[list[Any]]) -> list[tuple[str, ...]]:
    """Normalize result rows for strict comparison."""
    return sorted(tuple(str(value) for value in row) for row in rows)


def strict_rows_match(
    gold_columns: list[str],
    gold_rows: list[list[Any]],
    generated_columns: list[str],
    generated_rows: list[list[Any]],
) -> bool:
    """Compare exact columns and row values for diagnosis."""
    return (
        [column.lower() for column in gold_columns]
        == [column.lower() for column in generated_columns]
        and canonical_rows(gold_rows) == canonical_rows(generated_rows)
    )


def canonical_column(name: str) -> str:
    """Normalize a result column name for semantic comparison."""
    normalized = name.strip().lower()
    if normalized.startswith("mrr_as_of"):
        return "mrr"
    if normalized.startswith("churn_events"):
        return "churn_events"
    if normalized.startswith("total_"):
        normalized = normalized[len("total_") :]
    return COLUMN_ALIASES.get(normalized, normalized)


def canonical_value(column: str, value: Any) -> Any:
    """Normalize a field value for semantic comparison."""
    if column == "month" and isinstance(value, str) and len(value) >= 7:
        return value[:7]
    if isinstance(value, float):
        return round(value, 4)
    return value


def values_equal(left: Any, right: Any) -> bool:
    """Compare scalar values with numeric tolerance."""
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), abs_tol=1e-3)
    return str(left) == str(right)


def project_rows(
    columns: list[str],
    rows: list[list[Any]],
    target_columns: list[str],
) -> list[tuple[Any, ...]]:
    """Project generated columns onto expected semantic columns."""
    indexes: dict[str, int] = {}
    for index, column in enumerate(columns):
        indexes.setdefault(canonical_column(column), index)
    projected = []
    for row in rows:
        values = []
        for target in target_columns:
            key = canonical_column(target)
            if key not in indexes:
                raise KeyError(key)
            values.append(canonical_value(key, row[indexes[key]]))
        projected.append(tuple(values))
    return sorted(projected, key=repr)


def semantic_rows_match(
    gold_columns: list[str],
    gold_rows: list[list[Any]],
    generated_columns: list[str],
    generated_rows: list[list[Any]],
) -> bool:
    """Compare results by meaning rather than exact column shape."""
    try:
        expected = sorted(
            [
                tuple(canonical_value(canonical_column(column), row[index]) for index, column in enumerate(gold_columns))
                for row in gold_rows
            ],
            key=repr,
        )
        actual = project_rows(generated_columns, generated_rows, gold_columns)
    except (KeyError, IndexError):
        return False
    if len(expected) != len(actual):
        return False
    return all(
        all(values_equal(left, right) for left, right in zip(expected_row, actual_row))
        for expected_row, actual_row in zip(expected, actual)
    )


def execute_gold_sql(sql: str) -> tuple[list[str], list[list[Any]]]:
    """Execute an expected SQL query for evaluation."""
    connection = connect_readonly(DEFAULT_DB)
    try:
        cursor = connection.execute(sql)
        columns = [description[0] for description in cursor.description or []]
        rows = [list(row) for row in cursor.fetchall()]
    finally:
        connection.close()
    return columns, rows


def evaluate(graph, limit: int | None = None) -> int:
    """Run Gold questions and report execution and semantic accuracy."""
    payload = yaml.safe_load(GOLD_QUESTIONS.read_text(encoding="utf-8"))
    questions = payload["questions"]
    if limit is not None:
        questions = questions[:limit]

    execution_passes = 0
    strict_passes = 0
    semantic_passes = 0
    for question in questions:
        result = graph.invoke({"question": question["prompt"]})
        execution_ok = result.get("execution_status") == "success"
        strict_ok = False
        semantic_ok = False
        if execution_ok:
            try:
                gold_columns, gold_rows = execute_gold_sql(question["expected_sql"])
                strict_ok = strict_rows_match(
                    gold_columns,
                    gold_rows,
                    result.get("columns", []),
                    result.get("rows", []),
                )
                semantic_ok = semantic_rows_match(
                    gold_columns,
                    gold_rows,
                    result.get("columns", []),
                    result.get("rows", []),
                )
            except Exception:
                strict_ok = False
                semantic_ok = False

        execution_passes += int(execution_ok)
        strict_passes += int(strict_ok)
        semantic_passes += int(semantic_ok)
        print(
            f"{'PASS' if semantic_ok else 'FAIL'} {question['id']} "
            f"execution={execution_ok} strict={strict_ok} semantic={semantic_ok} "
            f"rows={result.get('row_count', 0)}"
        )
        if result.get("error"):
            print(f"  {result['error']}")
            print(f"  generated_sql={result.get('sql', '')}")
        elif execution_ok and not semantic_ok:
            print(f"  generated_sql={result.get('sql', '')}")

    total = len(questions)
    print(f"\nexecution: {execution_passes}/{total}")
    print(f"strict_result_match: {strict_passes}/{total}")
    print(f"semantic_result_match: {semantic_passes}/{total}")
    return 0 if semantic_passes == total else 1


def cli_approval(question: str, sql: str, reasons: list[str]) -> str | dict[str, str]:
    """Collect an interactive SQL review decision."""
    print("\n--- SQL review required ---")
    print(f"Question: {question}")
    print(f"Reasons: {'; '.join(reasons) or 'manual review'}")
    print(f"SQL:\n{sql}\n")
    choice = input("Approve? [y]es / [e]dit / [N]o: ").strip().lower()
    if choice in {"y", "yes"}:
        return "approve"
    if choice in {"e", "edit"}:
        edited = input("Enter edited SQL: ").strip()
        return {"decision": "edit", "sql": edited}
    return "reject"


def main() -> int:
    """Run the real-model Text2SQL CLI or semantic evaluation."""
    parser = argparse.ArgumentParser(description="Run the B2.2 LLM Text2SQL graph.")
    parser.add_argument("question", nargs="?", help="Question to run.")
    parser.add_argument("--eval", action="store_true", help="Run Gold Questions.")
    parser.add_argument("--limit", type=int, default=None, help="Limit evaluation size.")
    parser.add_argument(
        "--review",
        action="store_true",
        help="Enable the rule-based SQL confidence review gate.",
    )
    args = parser.parse_args()

    try:
        planner = DeepSeekPlanner()
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 2

    graph = build_graph(
        planner=planner,
        enable_confidence_gate=args.review,
        approval_fn=cli_approval if args.review else None,
    )
    if args.eval:
        return evaluate(graph, limit=args.limit)
    if not args.question:
        parser.error("Provide a question or use --eval")

    result = graph.invoke({"question": args.question})
    if result.get("error"):
        print(format_result(result))
        return 1
    print(f"tables: {result.get('tables', [])}")
    print(f"sql:\n{result.get('sql', '')}\n")
    print(format_result(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
