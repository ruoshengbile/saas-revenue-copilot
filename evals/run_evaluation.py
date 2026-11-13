#!/usr/bin/env python3
"""Run a reproducible evaluation ledger over the Gold suite."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.audit import AuditLogger
from agent.fake_llm import FakeLLM
from agent.llm_planner import DeepSeekPlanner
from agent.minimal_text2sql import build_graph
from agent.observability import classify_failure
from agent.llm_text2sql import (
    DEFAULT_DB,
    GOLD_QUESTIONS,
    execute_gold_sql,
    semantic_rows_match,
    strict_rows_match,
)


DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "data" / "eval"


def _now() -> str:
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


def _rate(passed: int, total: int) -> float:
    """Calculate a rounded pass rate."""
    return round(passed / total, 6) if total else 0.0


def _percentile(values: list[float], percentile: float) -> float:
    """Calculate a nearest-rank latency percentile."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[index], 2)


def _category_summary(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate evaluation metrics by Gold category."""
    summary: dict[str, Any] = {}
    categories = sorted({str(case["category"]) for case in cases})
    for category in categories:
        group = [case for case in cases if case["category"] == category]
        semantic_passed = sum(case["semantic_match"] for case in group)
        execution_passed = sum(case["execution_success"] for case in group)
        summary[category] = {
            "total": len(group),
            "execution_passed": execution_passed,
            "execution_rate": _rate(execution_passed, len(group)),
            "semantic_passed": semantic_passed,
            "semantic_rate": _rate(semantic_passed, len(group)),
        }
    return summary


def summarize_cases(
    cases: list[dict[str, Any]],
    *,
    run_id: str,
    suite: str,
    mode: str,
    started_at: str,
    finished_at: str,
) -> dict[str, Any]:
    """Aggregate case metrics, usage and failure taxonomy."""
    total = len(cases)
    execution_passed = sum(case["execution_success"] for case in cases)
    semantic_passed = sum(case["semantic_match"] for case in cases)
    strict_passed = sum(case["strict_match"] for case in cases)
    latencies = [float(case["latency_ms"]) for case in cases]
    retries = sum(int(case["retry_count"]) for case in cases)
    usage_totals = {
        key: sum(int(case.get("usage", {}).get(key, 0) or 0) for case in cases)
        for key in (
            "calls",
            "failed_calls",
            "retries",
            "input_tokens",
            "output_tokens",
            "total_tokens",
        )
    }
    costs = [float(case.get("usage", {}).get("cost_usd", 0.0)) for case in cases]
    cost_configured = any(
        case.get("usage", {}).get("cost_configured") for case in cases
    )
    usage_observed = any(
        case.get("usage", {}).get("usage_observed") for case in cases
    )
    failure_taxonomy: dict[str, int] = {}
    for case in cases:
        failure = str(case["failure_category"])
        failure_taxonomy[failure] = failure_taxonomy.get(failure, 0) + 1

    return {
        "run_id": run_id,
        "suite": suite,
        "mode": mode,
        "started_at": started_at,
        "finished_at": finished_at,
        "overall": {
            "total": total,
            "execution_passed": execution_passed,
            "execution_accuracy": _rate(execution_passed, total),
            "semantic_passed": semantic_passed,
            "semantic_result_match": _rate(semantic_passed, total),
            "strict_passed": strict_passed,
            "strict_result_match_diagnostic": _rate(strict_passed, total),
            "retry_count": retries,
            "avg_latency_ms": round(statistics.fmean(latencies), 2)
            if latencies
            else 0.0,
            "p95_latency_ms": _percentile(latencies, 0.95),
            "input_tokens": usage_totals["input_tokens"],
            "output_tokens": usage_totals["output_tokens"],
            "total_tokens": usage_totals["total_tokens"],
            "llm_calls": usage_totals["calls"],
            "llm_failed_calls": usage_totals["failed_calls"],
            "estimated_cost_usd": round(sum(costs), 8),
            "cost_configured": cost_configured,
            "usage_observed": usage_observed,
        },
        "by_category": _category_summary(cases),
        "failure_taxonomy": failure_taxonomy,
    }


def compare_baseline(
    report: dict[str, Any],
    baseline: dict[str, Any],
) -> dict[str, Any]:
    """Compare execution and semantic metrics with a baseline."""
    metrics = (
        "execution_accuracy",
        "semantic_result_match",
    )
    comparisons: dict[str, Any] = {}
    regressions: list[str] = []
    for metric in metrics:
        current = report["overall"][metric]
        expected = baseline["overall"][metric]
        delta = round(current - expected, 6)
        comparisons[metric] = {
            "baseline": expected,
            "current": current,
            "delta": delta,
        }
        if delta < 0:
            regressions.append(metric)
    return {
        "passed": not regressions,
        "regressions": regressions,
        "metrics": comparisons,
    }


def evaluate_gold(
    graph: Any,
    questions: list[dict[str, Any]],
    *,
    mode: str,
    output_dir: Path,
    planner: Any | None = None,
    suite: str = "saas_gold_30",
    baseline: dict[str, Any] | None = None,
    audit_path: Path | None = None,
) -> dict[str, Any]:
    """Run cases and write JSONL, audit and summary artifacts."""
    run_id = (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + uuid.uuid4().hex[:8]
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    cases_path = output_dir / f"cases-{run_id}.jsonl"
    summary_path = output_dir / f"summary-{run_id}.json"
    started_at = _now()
    started = time.perf_counter()

    cases: list[dict[str, Any]] = []
    with cases_path.open("w", encoding="utf-8") as ledger:
        for index, question in enumerate(questions, start=1):
            case_started = time.perf_counter()
            reset_usage = getattr(planner, "reset_usage", None)
            if callable(reset_usage):
                reset_usage()
            try:
                result = graph.invoke({"question": question["prompt"]})
            except Exception as error:  # noqa: BLE001 - isolate every case
                result = {
                    "execution_status": "error",
                    "error": f"{type(error).__name__}: {error}",
                }
            latency_ms = (time.perf_counter() - case_started) * 1000.0

            execution_ok = result.get("execution_status") == "success"
            strict_ok = False
            semantic_ok = False
            if execution_ok:
                try:
                    gold_columns, gold_rows = execute_gold_sql(
                        question["expected_sql"]
                    )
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

            usage_snapshot = getattr(planner, "usage_snapshot", None)
            usage = usage_snapshot() if callable(usage_snapshot) else {
                "model": mode,
                "calls": 0,
                "failed_calls": 0,
                "retries": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "latency_ms": round(latency_ms, 2),
                "input_cost_per_million": 0.0,
                "output_cost_per_million": 0.0,
                "cost_usd": 0.0,
                "cost_configured": False,
                "usage_observed": False,
            }
            failure_category = classify_failure(
                result,
                semantic_match=semantic_ok,
                strict_match=strict_ok,
            )
            record = {
                "run_id": run_id,
                "case_id": question["id"],
                "category": question["category"],
                "prompt": question["prompt"],
                "mode": mode,
                "timestamp": _now(),
                "execution_success": execution_ok,
                "strict_match": strict_ok,
                "semantic_match": semantic_ok,
                "failure_category": failure_category,
                "latency_ms": round(latency_ms, 2),
                "retry_count": int(result.get("sql_retry_count", 0) or 0),
                "row_count": int(result.get("row_count", 0) or 0),
                "sql_error_type": result.get("sql_error_type", ""),
                "error": result.get("error", ""),
                "generated_sql": result.get("sql", ""),
                "tables": result.get("tables", []),
                "usage": usage,
            }
            cases.append(record)
            ledger.write(json.dumps(record, ensure_ascii=False) + "\n")
            ledger.flush()
            print(
                f"[{index}/{len(questions)}] {question['id']} "
                f"execution={execution_ok} semantic={semantic_ok} "
                f"latency={latency_ms:.1f}ms"
            )

    finished_at = _now()
    report = summarize_cases(
        cases,
        run_id=run_id,
        suite=suite,
        mode=mode,
        started_at=started_at,
        finished_at=finished_at,
    )
    report["duration_ms"] = round(
        (time.perf_counter() - started) * 1000.0,
        2,
    )
    report["artifacts"] = {
        "cases": str(cases_path),
        "sql_audit": str(audit_path) if audit_path else None,
    }
    if baseline is not None:
        report["baseline_comparison"] = compare_baseline(report, baseline)
    summary_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    latest_path = output_dir / "latest-summary.json"
    latest_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(json.dumps(report["overall"], indent=2, ensure_ascii=False))
    print(f"summary: {summary_path}")
    return report


def main() -> int:
    """Run the Gold evaluation CLI and return a regression exit code."""
    parser = argparse.ArgumentParser(description="Run Gold evaluation ledger.")
    parser.add_argument("--mode", choices=("fixture", "real"), default="fixture")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()

    payload = yaml.safe_load(GOLD_QUESTIONS.read_text(encoding="utf-8"))
    questions = payload["questions"]
    if args.limit is not None:
        questions = questions[: args.limit]

    if args.mode == "fixture":
        planner = FakeLLM()
    else:
        try:
            planner = DeepSeekPlanner()
        except RuntimeError as error:
            print(str(error), file=sys.stderr)
            return 2

    run_dir = args.output_dir / datetime.now(timezone.utc).strftime("%Y%m%d")
    audit_path = run_dir / f"sql-audit-{uuid.uuid4().hex[:8]}.jsonl"
    graph = build_graph(
        planner=planner,
        audit_path=audit_path,
    )
    baseline = (
        json.loads(args.baseline.read_text(encoding="utf-8"))
        if args.baseline
        else None
    )
    report = evaluate_gold(
        graph,
        questions,
        mode=args.mode,
        output_dir=run_dir,
        planner=planner,
        baseline=baseline,
        audit_path=audit_path,
    )
    passed = report["overall"]["semantic_passed"] == report["overall"]["total"]
    if "baseline_comparison" in report:
        passed = passed and report["baseline_comparison"]["passed"]
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
