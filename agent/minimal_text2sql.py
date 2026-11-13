#!/usr/bin/env python3
"""B2.1: a minimal Text2SQL graph with a fixture-backed LLM.

The graph is:
    extract_question -> select_tables -> generate_sql -> execute_sql

The LLM is a fake fixture reader for now. B2.2 will replace it with a real
model while keeping the same graph and state contract.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from agent.fake_llm import FakeLLM
from agent.audit import AuditLogger
from agent.confidence import assess_sql_confidence
from agent.db import connect_readonly
from agent.sql_access import validate_sql_access
from agent.sql_errors import classify_sql_error
from agent.sql_guard import validate_readonly_sql


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_ROOT / "data" / "saas.db"
TABLE_COLUMNS = PROJECT_ROOT / "catalog" / "table_columns.csv"
GOLD_QUESTIONS = PROJECT_ROOT / "evals" / "gold_questions.yaml"

TABLE_REFERENCE = re.compile(
    r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)",
    re.IGNORECASE,
)
MAX_SQL_RETRIES = 2


class Text2SQLState(TypedDict, total=False):
    question: str
    request_id: str
    user_id: str
    thread_id: str
    category: str
    tables: list[str]
    planned_tables: list[str]
    raw_sql: str
    sql: str
    execution_status: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    error: str
    sql_retry_count: int
    confidence_score: float
    confidence_reasons: list[str]
    human_sql_decision: str
    sql_error_type: str
    recovery_strategy: str
    repair_allowed: bool
    access_policy: dict[str, Any]
    planner_route: str


def load_catalog_tables() -> set[str]:
    """Load the validated catalog table-name set."""
    with TABLE_COLUMNS.open(encoding="utf-8", newline="") as handle:
        return {row["table_name"] for row in csv.DictReader(handle)}


def infer_tables(sql: str, catalog_tables: set[str]) -> list[str]:
    """Infer catalog tables referenced by a SQL query."""
    found = {
        name.lower()
        for name in TABLE_REFERENCE.findall(sql)
        if name.lower() in catalog_tables
    }
    return sorted(found)


def make_nodes(
    db_path: Path,
    planner,
    catalog_tables: set[str],
    audit_logger: AuditLogger,
    enable_confidence_gate: bool,
    approval_fn,
    confidence_threshold: float,
):
    """Create Text2SQL graph nodes and conditional routers."""
    def extract_question(state: Text2SQLState) -> dict[str, Any]:
        """Ask the planner to turn a question into a query plan."""
        question = state.get("question", "").strip()
        try:
            plan = planner.plan(question)
        except Exception as error:  # noqa: BLE001 - keep provider failures in state
            return {
                "error": f"LLM provider unavailable: {type(error).__name__}: {error}",
                "execution_status": "error",
            }
        if plan is None:
            return {
                "error": "Planner could not produce a valid query plan.",
                "execution_status": "error",
            }
        return {
            "category": plan["category"],
            "raw_sql": plan["sql"],
            "planned_tables": plan.get("tables", []),
            "sql_retry_count": 0,
            "planner_route": str(getattr(planner, "last_route", "primary")),
            "error": "",
        }

    def select_tables(state: Text2SQLState) -> dict[str, Any]:
        """Validate the tables selected by the generated plan."""
        raw_sql = state.get("raw_sql", "")
        tables = state.get("planned_tables") or infer_tables(raw_sql, catalog_tables)
        if not tables:
            return {"error": "Could not infer any catalog table from the SQL"}
        unknown = set(tables) - catalog_tables
        if unknown:
            return {"error": f"Unknown tables selected: {sorted(unknown)}"}
        return {"tables": tables}

    def generate_sql(state: Text2SQLState) -> dict[str, Any]:
        """Validate and commit read-only SQL to graph state."""
        raw_sql = state.get("raw_sql", "").strip().rstrip(";").strip()
        is_safe, reason = validate_readonly_sql(raw_sql)
        if not is_safe:
            return {"error": reason}
        access = validate_sql_access(raw_sql, state.get("access_policy"))
        if not access.allowed:
            return {
                "error": access.reason,
                "execution_status": "error",
                "sql_error_type": "access_control",
            }
        return {"sql": raw_sql, "error": ""}

    def execute_sql(state: Text2SQLState) -> dict[str, Any]:
        """Execute safe SQL and record correlated audit evidence."""
        sql = state.get("sql", "")
        question = state.get("question", "")
        started = time.perf_counter()
        try:
            connection = connect_readonly(db_path)
            try:
                cursor = connection.execute(sql)
                columns = [description[0] for description in cursor.description or []]
                rows = [list(row) for row in cursor.fetchmany(1000)]
            finally:
                connection.close()
            duration_ms = (time.perf_counter() - started) * 1000.0
            audit_logger.log_execution(
                question=question,
                sql=sql,
                status="success",
                row_count=len(rows),
                duration_ms=duration_ms,
                retry_count=int(state.get("sql_retry_count", 0)),
                request_id=state.get("request_id", ""),
                user_id=state.get("user_id", ""),
                thread_id=state.get("thread_id", ""),
            )
            return {
                "execution_status": "success",
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "error": "",
                "sql_error_type": "",
                "recovery_strategy": "",
                "repair_allowed": False,
            }
        except Exception as error:  # noqa: BLE001 - surface the failure in state
            failure = classify_sql_error(error)
            duration_ms = (time.perf_counter() - started) * 1000.0
            audit_logger.log_execution(
                question=question,
                sql=sql,
                status="error",
                row_count=0,
                duration_ms=duration_ms,
                retry_count=int(state.get("sql_retry_count", 0)),
                error_type=failure.category.value,
                error=failure.message,
                request_id=state.get("request_id", ""),
                user_id=state.get("user_id", ""),
                thread_id=state.get("thread_id", ""),
            )
            return {
                "execution_status": "error",
                "error": f"{type(error).__name__}: {error}",
                "sql_error_type": failure.category.value,
                "recovery_strategy": failure.recovery.value,
                "repair_allowed": failure.repair_allowed,
                "rows": [],
                "row_count": 0,
            }

    def confidence_gate(state: Text2SQLState) -> dict[str, Any]:
        """Apply optional SQL confidence review before execution."""
        if not enable_confidence_gate:
            return {}

        question = state.get("question", "")
        sql = state.get("sql", "")
        tables = state.get("tables", [])
        assessment = assess_sql_confidence(
            question,
            sql,
            tables,
            threshold=confidence_threshold,
        )
        updates: dict[str, Any] = {
            "confidence_score": assessment.score,
            "confidence_reasons": assessment.reasons,
        }
        if not assessment.requires_review:
            updates["human_sql_decision"] = "auto_approve"
            return updates

        if approval_fn is None:
            updates.update(
                {
                    "human_sql_decision": "reject",
                    "execution_status": "error",
                    "error": (
                        f"Low-confidence SQL ({assessment.score:.2f}) requires review: "
                        f"{'; '.join(assessment.reasons) or 'review required'}"
                    ),
                }
            )
            return updates

        decision = approval_fn(question, sql, assessment.reasons)
        if isinstance(decision, dict):
            if decision.get("decision") == "edit":
                edited_sql = str(decision.get("sql", "")).strip()
                is_safe, reason = validate_readonly_sql(edited_sql)
                if not is_safe:
                    updates["execution_status"] = "error"
                    updates["error"] = f"Edited SQL is not read-only: {reason}"
                    return updates
                updates["human_sql_decision"] = "edit"
                updates["sql"] = edited_sql
                return updates

        if str(decision).lower() == "approve":
            updates["human_sql_decision"] = "approve"
            return updates

        updates["human_sql_decision"] = "reject"
        updates["execution_status"] = "error"
        updates["error"] = "SQL was rejected by the human reviewer."
        return updates

    def route_after_confidence(state: Text2SQLState) -> str:
        """Choose execution or termination after confidence review."""
        return END if state.get("error") else "execute_sql"

    def repair_sql(state: Text2SQLState) -> dict[str, Any]:
        """Repair a retryable SQL failure within the configured budget."""
        retry_count = int(state.get("sql_retry_count", 0)) + 1
        repair = getattr(planner, "repair", None)
        if not callable(repair):
            return {
                "sql_retry_count": retry_count,
                "error": "SQL execution failed and the planner does not support repair.",
            }

        try:
            plan = repair(
                state.get("question", ""),
                state.get("sql", ""),
                state.get("error", ""),
            )
        except Exception as error:  # noqa: BLE001 - keep provider failures in state
            return {
                "sql_retry_count": retry_count,
                "error": f"LLM repair unavailable: {type(error).__name__}: {error}",
                "execution_status": "error",
            }
        if not plan:
            return {
                "sql_retry_count": retry_count,
                "error": "SQL repair did not produce a valid corrected query.",
            }

        raw_sql = str(plan.get("sql", "")).strip().rstrip(";").strip()
        is_safe, reason = validate_readonly_sql(raw_sql)
        if not is_safe:
            return {
                "sql_retry_count": retry_count,
                "error": f"Repaired SQL failed safety validation: {reason}",
            }

        access = validate_sql_access(raw_sql, state.get("access_policy"))
        if not access.allowed:
            return {
                "sql_retry_count": retry_count,
                "error": f"Repaired SQL failed access validation: {access.reason}",
                "execution_status": "error",
                "sql_error_type": "access_control",
            }

        tables = plan.get("tables") or infer_tables(raw_sql, catalog_tables)
        unknown = set(tables) - catalog_tables
        if not tables or unknown:
            return {
                "sql_retry_count": retry_count,
                "error": f"Repaired SQL selected invalid tables: {sorted(unknown) or 'none'}",
            }

        return {
            "raw_sql": raw_sql,
            "planned_tables": tables,
            "tables": tables,
            "sql_retry_count": retry_count,
            "error": "",
            "sql_error_type": "",
            "recovery_strategy": "",
            "repair_allowed": False,
            "planner_route": str(getattr(planner, "last_route", "primary")),
        }

    def route_after_execute(state: Text2SQLState) -> str:
        """Choose repair or termination after SQL execution."""
        if state.get("execution_status") == "success":
            return END
        if not state.get("repair_allowed", False):
            return END
        if int(state.get("sql_retry_count", 0)) >= MAX_SQL_RETRIES:
            return END
        if not callable(getattr(planner, "repair", None)):
            return END
        return "repair_sql"

    return (
        extract_question,
        select_tables,
        generate_sql,
        execute_sql,
        confidence_gate,
        route_after_confidence,
        repair_sql,
        route_after_execute,
    )


def route_if_error(next_node: str):
    """Route to the next node unless graph state contains an error."""
    def route(state: Text2SQLState) -> str:
        """Select the next graph node or classify the user intent."""
        return END if state.get("error") else next_node

    return route


def build_graph(
    db_path: Path = DEFAULT_DB,
    planner=None,
    audit_path: Path | None | bool = None,
    enable_confidence_gate: bool = False,
    approval_fn=None,
    confidence_threshold: float = 0.7,
):
    """Compile the configured Text2SQL LangGraph."""
    catalog_tables = load_catalog_tables()
    planner = planner or FakeLLM()
    audit_logger = (
        AuditLogger(enabled=False)
        if audit_path is False
        else AuditLogger(audit_path)
    )
    (
        extract,
        select,
        generate,
        execute,
        confidence_gate,
        route_after_confidence,
        repair,
        route_after_execute,
    ) = make_nodes(
        db_path=db_path,
        planner=planner,
        catalog_tables=catalog_tables,
        audit_logger=audit_logger,
        enable_confidence_gate=enable_confidence_gate,
        approval_fn=approval_fn,
        confidence_threshold=confidence_threshold,
    )

    builder = StateGraph(Text2SQLState)
    builder.add_node("extract_question", extract)
    builder.add_node("select_tables", select)
    builder.add_node("generate_sql", generate)
    builder.add_node("execute_sql", execute)
    builder.add_node("confidence_gate", confidence_gate)
    builder.add_node("repair_sql", repair)

    builder.add_edge(START, "extract_question")
    builder.add_conditional_edges(
        "extract_question",
        route_if_error("select_tables"),
        {"select_tables": "select_tables", END: END},
    )
    builder.add_conditional_edges(
        "select_tables",
        route_if_error("generate_sql"),
        {"generate_sql": "generate_sql", END: END},
    )
    builder.add_conditional_edges(
        "generate_sql",
        route_if_error("confidence_gate"),
        {"confidence_gate": "confidence_gate", END: END},
    )
    builder.add_conditional_edges(
        "confidence_gate",
        route_after_confidence,
        {"execute_sql": "execute_sql", END: END},
    )
    builder.add_conditional_edges(
        "execute_sql",
        route_after_execute,
        {"repair_sql": "repair_sql", END: END},
    )
    builder.add_conditional_edges(
        "repair_sql",
        route_if_error("generate_sql"),
        {"generate_sql": "generate_sql", END: END},
    )
    return builder.compile()


def format_result(result: Text2SQLState) -> str:
    """Render SQL rows as a compact text table."""
    if result.get("error"):
        return f"ERROR: {result['error']}"
    rows = result.get("rows", [])
    columns = result.get("columns", [])
    if not rows:
        return "Query executed successfully, but returned no rows."
    lines = [" | ".join(columns), "-" * 48]
    for row in rows[:20]:
        lines.append(" | ".join(str(value) for value in row))
    if len(rows) > 20:
        lines.append(f"... {len(rows) - 20} more rows")
    return "\n".join(lines)


def run_evaluation(graph, limit: int | None = None) -> int:
    """Run Gold evaluation and print pass statistics."""
    import yaml

    payload = yaml.safe_load(GOLD_QUESTIONS.read_text(encoding="utf-8"))
    questions = payload["questions"]
    if limit is not None:
        questions = questions[:limit]

    failures = 0
    for question in questions:
        result = graph.invoke({"question": question["prompt"]})
        success = result.get("execution_status") == "success"
        print(
            f"{'PASS' if success else 'FAIL'} {question['id']} "
            f"rows={result.get('row_count', 0)}"
        )
        if not success:
            print(f"  {result.get('error')}")
            failures += 1
    print(f"\n{len(questions) - failures}/{len(questions)} passed")
    return 0 if failures == 0 else 1


def main() -> int:
    """Run the fixture Text2SQL CLI or Gold evaluation."""
    parser = argparse.ArgumentParser(description="Run the B2.1 Text2SQL graph.")
    parser.add_argument("question", nargs="?", help="Question to run.")
    parser.add_argument("--eval", action="store_true", help="Run the Gold Questions.")
    parser.add_argument("--limit", type=int, default=None, help="Limit evaluation size.")
    args = parser.parse_args()

    graph = build_graph()
    if args.eval:
        return run_evaluation(graph, limit=args.limit)

    if not args.question:
        parser.error("Provide a question or use --eval")

    result = graph.invoke({"question": args.question})
    print(format_result(result))
    return 0 if not result.get("error") else 1


if __name__ == "__main__":
    raise SystemExit(main())
