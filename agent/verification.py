#!/usr/bin/env python3
"""Deterministic runtime checks for agent tool results.

The verifier does not modify SQL, analysis values or rendered answers. It only
records whether the result satisfies the reproducible contracts that can be
checked without an independent production truth source.
"""

from __future__ import annotations

import math
import re
from datetime import date
from typing import Any

from sqlglot import exp, parse_one
from sqlglot.errors import ParseError


VerificationStatus = str

METRIC_ALIASES = {
    "mrr": ("mrr", "monthly_recurring_revenue"),
    "mrr_lost": ("mrr_lost", "mrr"),
    "arr": ("arr", "annual_recurring_revenue"),
    "active_accounts": ("active_accounts", "accounts"),
    "invoice_amount": ("invoice_amount", "amount"),
    "payment_amount": ("payment_amount", "amount", "cash"),
    "churn_events": ("churn_events", "churn_count"),
    "customer_churn_rate": ("customer_churn_rate", "churn_rate"),
    "mrr_churn_rate": ("mrr_churn_rate",),
    "nrr": ("nrr", "net_revenue_retention"),
    "new_subscriptions": ("new_subscriptions", "subscriptions"),
}


def verify_turn(
    *,
    route: str,
    question: str,
    answer: str,
    turn_status: str,
    error: str = "",
    text2sql_result: dict[str, Any] | None = None,
    analysis_requests: list[dict[str, Any]] | None = None,
    analysis_results: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Verify one completed turn without changing its tool evidence."""
    if route == "unsupported":
        return {
            "tool": "result_verifier",
            "status": "not_applicable",
            "checks": [],
            "evidence_refs": [],
            "limitations": [
                "No supported data or analysis action was executed.",
            ],
            "summary": "No tool result required verification.",
        }

    checks: list[dict[str, Any]] = []
    limitations: list[str] = []
    evidence_refs: list[str] = []

    checks.append(
        _check(
            "turn.status",
            "fail"
            if turn_status == "error"
            else "review"
            if turn_status == "partial_success"
            else "pass",
            f"Turn status is {turn_status}.",
            {"status": turn_status, "error": error},
        )
    )
    checks.append(
        _check(
            "answer.present",
            "pass" if bool(answer.strip()) else "fail",
            "A user-facing answer is present."
            if answer.strip()
            else "The turn has no user-facing answer.",
            {"answer_length": len(answer)},
        )
    )

    if route == "text2sql":
        result = text2sql_result or {}
        checks.extend(_verify_text2sql(question, result, answer))
        evidence_refs.extend(["text2sql.sql", "text2sql.rows"])
        limitations.append(
            "No independent production metric service was queried; SQL checks "
            "establish contract consistency, not an independently verified "
            "business value."
        )
    elif route == "data_analysis":
        requests = analysis_requests or []
        results = analysis_results or []
        analysis_checks, analysis_limitations = _verify_analysis(
            requests,
            results,
            answer,
        )
        checks.extend(analysis_checks)
        limitations.extend(analysis_limitations)
        evidence_refs.extend(
            f"analysis.{index}.{result.get('action', 'unknown')}"
            for index, result in enumerate(results)
            if result.get("status") != "error"
        )
    else:
        checks.append(
            _check(
                "route.supported",
                "review",
                f"Route {route!r} has no verification contract.",
            )
        )

    status = _aggregate_status(checks)
    summary = {
        "contract_consistent": (
            "Tool output satisfies the available deterministic contracts."
        ),
        "needs_review": (
            "Some evidence is incomplete or the deterministic contract could "
            "not fully classify the result."
        ),
        "inconsistent": (
            "At least one critical result contract failed."
        ),
        "not_applicable": "No tool result required verification.",
    }[status]
    return {
        "tool": "result_verifier",
        "status": status,
        "checks": checks,
        "evidence_refs": evidence_refs,
        "limitations": list(dict.fromkeys(limitations)),
        "summary": summary,
    }


def _verify_text2sql(
    question: str,
    result: dict[str, Any],
    answer: str,
) -> list[dict[str, Any]]:
    """Check a Text2SQL result against SQL, shape and question contracts."""
    checks: list[dict[str, Any]] = []
    execution_success = result.get("execution_status") == "success"
    checks.append(
        _check(
            "sql.execution",
            "pass" if execution_success else "fail",
            "SQL execution succeeded."
            if execution_success
            else f"SQL execution failed: {result.get('error', '')}",
            {
                "sql_error_type": result.get("sql_error_type", ""),
                "row_count": result.get("row_count", 0),
            },
        )
    )
    if not execution_success:
        return checks

    columns = result.get("columns")
    rows = result.get("rows")
    shape_valid = (
        isinstance(columns, list)
        and isinstance(rows, list)
        and all(isinstance(row, list) for row in rows)
        and int(result.get("row_count", 0)) == len(rows)
    )
    checks.append(
        _check(
            "sql.result_shape",
            "pass" if shape_valid else "fail",
            "Columns, rows and row_count are internally consistent."
            if shape_valid
            else "Columns, rows or row_count are inconsistent.",
            {
                "columns": columns or [],
                "row_count": len(rows or []),
            },
        )
    )

    tables = [str(table).lower() for table in result.get("tables", [])]
    checks.append(
        _check(
            "sql.catalog_tables",
            "pass" if tables else "fail",
            "At least one catalog table was identified."
            if tables
            else "No catalog table was identified.",
            {"tables": tables},
        )
    )

    sql = str(result.get("sql", "")).strip()
    try:
        statement = parse_one(sql, read="sqlite")
    except ParseError as error:
        statement = None
        checks.append(
            _check(
                "sql.ast",
                "fail",
                f"SQL AST parsing failed: {error}",
            )
        )
    else:
        checks.append(
            _check(
                "sql.ast",
                "pass" if isinstance(statement, (exp.Select, exp.Union)) else "fail",
                "SQL is a SELECT/Union expression."
                if isinstance(statement, (exp.Select, exp.Union))
                else "SQL AST is not a SELECT/Union expression.",
            )
        )

    if not isinstance(statement, (exp.Select, exp.Union)):
        return checks

    metric = _expected_metric(question)
    if metric is None:
        checks.append(
            _check(
                "question.metric_contract",
                "review",
                "No deterministic metric contract was recognized for this question.",
            )
        )
        return checks

    checks.append(
        _check(
            "question.metric_contract",
            "pass",
            f"Recognized expected metric: {metric}.",
            {"metric": metric},
        )
    )
    formula_ok, formula_message = _metric_formula_check(metric, statement)
    checks.append(
        _check(
            "sql.metric_formula",
            "pass" if formula_ok else "fail",
            formula_message,
            {"metric": metric},
        )
    )

    alias_blob = " ".join(str(column).lower() for column in columns or [])
    aliases = METRIC_ALIASES.get(metric, (metric,))
    alias_ok = any(alias in alias_blob for alias in aliases)
    checks.append(
        _check(
            "sql.metric_alias",
            "pass" if alias_ok else "review",
            "A result alias matches the expected metric."
            if alias_ok
            else "No result alias clearly matches the expected metric.",
            {"aliases": list(aliases)},
        )
    )

    requires_grouping = bool(
        re.search(r"\b(?:by|per|each)\b|按|每个", question, re.IGNORECASE)
    )
    if requires_grouping:
        has_grouping = any(True for _ in statement.find_all(exp.Group))
        checks.append(
            _check(
                "sql.grouping",
                "pass" if has_grouping else "fail",
                "Grouping requested by the question is present."
                if has_grouping
                else "The question asks for grouping but SQL has no GROUP BY.",
            )
        )

    limit_match = re.search(
        r"\btop\s+(\d+)\b|\b(\d+)\s+(?:accounts|invoices|reps)\b",
        question,
        re.IGNORECASE,
    )
    if limit_match:
        expected_limit = int(limit_match.group(1) or limit_match.group(2))
        limits = list(statement.find_all(exp.Limit))
        actual_limit = (
            int(limits[0].expression.this)
            if limits and isinstance(limits[0].expression, exp.Literal)
            else None
        )
        checks.append(
            _check(
                "sql.limit",
                "pass" if actual_limit == expected_limit else "fail",
                f"Expected LIMIT {expected_limit}, found {actual_limit}."
                if actual_limit != expected_limit
                else f"LIMIT {expected_limit} is present.",
                {"expected": expected_limit, "actual": actual_limit},
            )
        )

    if metric == "mrr" and re.search(r"\bas of\b|截至", question, re.IGNORECASE):
        columns_used = {
            column.name.lower()
            for column in statement.find_all(exp.Column)
        }
        has_as_of_filter = {"start_date", "end_date"} <= columns_used
        checks.append(
            _check(
                "sql.as_of_filter",
                "pass" if has_as_of_filter else "fail",
                "MRR as-of query references active-subscription start/end dates."
                if has_as_of_filter
                else "MRR as-of query lacks start_date/end_date contract columns.",
            )
        )

    if _question_has_time_scope(question):
        date_literals = [
            str(literal.this)
            for literal in statement.find_all(exp.Literal)
            if literal.is_string
            and re.search(r"\d{4}-\d{2}(?:-\d{2})?", str(literal.this))
        ]
        checks.append(
            _check(
                "sql.time_scope",
                "pass" if date_literals else "review",
                "The question has a time scope and SQL contains date literals."
                if date_literals
                else "The question has a time scope without explicit SQL date literals.",
                {"date_literals": date_literals},
            )
        )

    if columns and rows:
        rendered_columns = " ".join(str(column).lower() for column in columns)
        named_evidence = any(
            token in answer.lower()
            for token in {metric, *aliases}
            if token
        )
        checks.append(
            _check(
                "answer.result_reference",
                "pass" if named_evidence else "review",
                "The answer references the result metric."
                if named_evidence
                else "The answer does not clearly reference the result metric.",
                {"columns": rendered_columns},
            )
        )
    return checks


def _verify_analysis(
    requests: list[dict[str, Any]],
    results: list[dict[str, Any]],
    answer: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Check analysis request/result contracts for every action."""
    checks: list[dict[str, Any]] = []
    limitations: list[str] = []
    checks.append(
        _check(
            "analysis.action_count",
            "pass" if len(requests) == len(results) and bool(results) else "fail",
            "Every requested analysis has one result."
            if len(requests) == len(results) and bool(results)
            else "Analysis request and result counts differ.",
            {"requests": len(requests), "results": len(results)},
        )
    )

    for index, result in enumerate(results):
        action = str(result.get("action", "unknown"))
        request = requests[index] if index < len(requests) else result.get("request", {})
        status = str(result.get("status", "success"))
        if status == "error":
            checks.append(
                _check(
                    f"analysis.{index}.status",
                    "review",
                    f"{action} failed and produced no verified evidence.",
                    {"action": action, "error": result.get("error", "")},
                )
            )
            continue

        checks.append(
            _check(
                f"analysis.{index}.action",
                "pass" if result.get("action") == request.get("action") else "fail",
                "Result action matches the normalized request."
                if result.get("action") == request.get("action")
                else "Result action does not match the normalized request.",
                {"expected": request.get("action"), "actual": result.get("action")},
            )
        )
        if action == "forecast":
            checks.extend(_verify_forecast(index, request, result))
            limitations.append(
                "Forecast checks establish method and horizon consistency, not "
                "the truth of a future outcome."
            )
        elif action == "anomaly":
            checks.extend(_verify_anomaly(index, request, result))
            limitations.append(
                "Anomaly detection checks statistical construction, not causal "
                "business significance."
            )
        elif action == "anomaly_scan":
            checks.extend(_verify_anomaly_scan(index, request, result))
            limitations.append(
                "Regional scanning checks completeness and ranking shape, not "
                "causal business significance."
            )
        elif action == "attribution":
            checks.extend(_verify_attribution(index, request, result))
            limitations.append(
                "Attribution checks reconciled arithmetic and coverage, not "
                "causal proof."
            )
        else:
            checks.append(
                _check(
                    f"analysis.{index}.contract",
                    "review",
                    f"No verification contract exists for action {action!r}.",
                )
            )

    checks.append(
        _check(
            "answer.analysis_evidence",
            "pass" if answer.strip() and results else "fail",
            "The answer contains analysis output."
            if answer.strip() and results
            else "No analysis answer evidence is present.",
        )
    )
    return checks, list(dict.fromkeys(limitations))


def _verify_forecast(
    index: int,
    request: dict[str, Any],
    result: dict[str, Any],
) -> list[dict[str, Any]]:
    """Verify forecast horizon, period continuity and backtest fields."""
    checks: list[dict[str, Any]] = []
    horizon = int(request.get("horizon", 3))
    forecast = result.get("forecast", [])
    checks.append(
        _check(
            f"analysis.{index}.forecast_horizon",
            "pass" if len(forecast) == horizon else "fail",
            f"Forecast contains {len(forecast)} of {horizon} requested periods.",
            {"horizon": horizon, "actual": len(forecast)},
        )
    )
    periods = [str(point.get("period", "")) for point in forecast]
    values_finite = all(
        isinstance(point.get("value"), (int, float))
        and math.isfinite(float(point["value"]))
        for point in forecast
    )
    checks.append(
        _check(
            f"analysis.{index}.forecast_values",
            "pass" if values_finite and bool(forecast) else "fail",
            "Forecast values are finite numbers."
            if values_finite and forecast
            else "Forecast values are missing or non-finite.",
        )
    )
    contiguous = _periods_are_monthly_contiguous(periods)
    checks.append(
        _check(
            f"analysis.{index}.forecast_periods",
            "pass" if contiguous else "fail",
            "Forecast periods are unique and monthly-contiguous."
            if contiguous
            else "Forecast periods are invalid or non-contiguous.",
            {"periods": periods},
        )
    )
    backtest = result.get("backtest", {})
    backtest_ok = (
        int(backtest.get("train_points", 0)) > 0
        and int(backtest.get("test_points", 0)) > 0
        and isinstance(backtest.get("mape"), (int, float))
        and math.isfinite(float(backtest["mape"]))
        and float(backtest["mape"]) >= 0
    )
    checks.append(
        _check(
            f"analysis.{index}.forecast_backtest",
            "pass" if backtest_ok else "fail",
            "Backtest split and error metrics are present."
            if backtest_ok
            else "Backtest split or error metrics are invalid.",
            {
                "train_points": backtest.get("train_points"),
                "test_points": backtest.get("test_points"),
                "mape": backtest.get("mape"),
            },
        )
    )
    return checks


def _verify_anomaly(
    index: int,
    request: dict[str, Any],
    result: dict[str, Any],
) -> list[dict[str, Any]]:
    """Verify finite single-region anomaly evidence and requested scope."""
    checks: list[dict[str, Any]] = []
    region = str(request.get("region", "")).strip()
    metadata = result.get("metadata", {})
    checks.append(
        _check(
            f"analysis.{index}.anomaly_region",
            "pass" if not region or metadata.get("region") == region else "fail",
            "Anomaly output matches the requested region."
            if not region or metadata.get("region") == region
            else "Anomaly output region does not match the request.",
            {"expected": region, "actual": metadata.get("region")},
        )
    )
    points = result.get("points", [])
    detection_window = result.get("detection_window", {})
    point_count = int(detection_window.get("points", 0))
    checks.append(
        _check(
            f"analysis.{index}.anomaly_series",
            "pass" if points and len(points) == point_count else "fail",
            "Anomaly points match the reported detection window."
            if points and len(points) == point_count
            else "Anomaly points are missing or inconsistent with the window.",
            {"actual": len(points), "expected": point_count},
        )
    )
    score = result.get("score")
    threshold = result.get("threshold")
    score_valid = (
        isinstance(score, (int, float))
        and math.isfinite(float(score))
        and 0 <= float(score) <= 1
        and isinstance(threshold, (int, float))
        and float(threshold) > 0
    )
    checks.append(
        _check(
            f"analysis.{index}.anomaly_score",
            "pass" if score_valid else "fail",
            "Anomaly score and threshold are valid."
            if score_valid
            else "Anomaly score or threshold is invalid.",
            {"score": score, "threshold": threshold},
        )
    )
    return checks


def _verify_anomaly_scan(
    index: int,
    request: dict[str, Any],
    result: dict[str, Any],
) -> list[dict[str, Any]]:
    """Verify ranked regional scan completeness and finite field values."""
    checks: list[dict[str, Any]] = []
    scanned = list(result.get("scanned_regions", []))
    successful = int(result.get("successful_regions", -1))
    checks.append(
        _check(
            f"analysis.{index}.scan_regions",
            "pass" if scanned and 0 <= successful <= len(scanned) else "fail",
            "The regional scan reports a valid region population."
            if scanned and 0 <= successful <= len(scanned)
            else "The regional scan region population is invalid.",
            {"scanned": scanned, "successful": successful},
        )
    )
    incidents = result.get("incidents", [])
    incidents_valid = all(
        incident.get("region") in scanned
        and bool(incident.get("period"))
        and isinstance(incident.get("score"), (int, float))
        and math.isfinite(float(incident["score"]))
        for incident in incidents
    )
    checks.append(
        _check(
            f"analysis.{index}.scan_incidents",
            "pass" if incidents_valid else "fail",
            "Every incident has a scanned region, period and finite score."
            if incidents_valid
            else "One or more incidents have invalid fields.",
            {"incident_count": len(incidents)},
        )
    )
    return checks


def _verify_attribution(
    index: int,
    request: dict[str, Any],
    result: dict[str, Any],
) -> list[dict[str, Any]]:
    """Verify date scope and reconciled MRR attribution evidence."""
    checks: list[dict[str, Any]] = []
    source = result.get("source", {})
    expected_baseline = request.get("baseline_date")
    expected_current = request.get("current_date")
    dates_match = (
        source.get("baseline_date") == expected_baseline
        and source.get("current_date") == expected_current
    )
    checks.append(
        _check(
            f"analysis.{index}.attribution_dates",
            "pass" if dates_match else "fail",
            "Attribution source dates match the request."
            if dates_match
            else "Attribution source dates differ from the request.",
            {
                "expected": [expected_baseline, expected_current],
                "actual": [
                    source.get("baseline_date"),
                    source.get("current_date"),
                ],
            },
        )
    )
    reconciled = result.get("reconciliation", {}).get("valid") is True
    checks.append(
        _check(
            f"analysis.{index}.attribution_reconciliation",
            "pass" if reconciled else "fail",
            "Every requested dimension reconciles to the net MRR change."
            if reconciled
            else "At least one dimension does not reconcile.",
            result.get("reconciliation", {}),
        )
    )
    requested_dimensions = {
        str(dimension) for dimension in request.get("dimensions", [])
    }
    actual_dimensions = set(result.get("dimension_details", {}))
    dimensions_match = requested_dimensions <= actual_dimensions
    checks.append(
        _check(
            f"analysis.{index}.attribution_dimensions",
            "pass" if dimensions_match else "fail",
            "All requested attribution dimensions are present."
            if dimensions_match
            else "One or more requested dimensions are missing.",
            {
                "requested": sorted(requested_dimensions),
                "actual": sorted(actual_dimensions),
            },
        )
    )
    net_delta = result.get("net_delta")
    checks.append(
        _check(
            f"analysis.{index}.attribution_delta",
            "pass"
            if isinstance(net_delta, (int, float))
            and math.isfinite(float(net_delta))
            else "fail",
            "Attribution net delta is a finite number."
            if isinstance(net_delta, (int, float))
            and math.isfinite(float(net_delta))
            else "Attribution net delta is missing or non-finite.",
            {"net_delta": net_delta},
        )
    )
    return checks


def _expected_metric(question: str) -> str | None:
    """Extract a deterministic metric name from the supported question text."""
    normalized = " ".join(question.lower().split())
    metric_patterns = (
        ("mrr_churn_rate", r"\bmrr churn rate\b|mrr流失率"),
        ("customer_churn_rate", r"\bcustomer churn rate\b|客户流失率"),
        ("nrr", r"\bnrr\b|\bnet revenue retention\b"),
        ("arr", r"\barr\b|\bannual recurring revenue\b"),
        ("invoice_amount", r"\binvoice amount\b|发票金额"),
        (
            "payment_amount",
            r"\bpayment amount\b|\bcollected cash\b|回款金额|收款金额",
        ),
        ("active_accounts", r"\bactive (?:customer )?accounts?\b|活跃客户"),
        ("churn_events", r"\bchurn events?\b|\bchurn count\b|流失事件"),
        ("new_subscriptions", r"\bnew subscriptions?\b|新订阅"),
        ("mrr_lost", r"\blost mrr\b|\bmrr lost\b|流失mrr"),
        ("mrr", r"\bmrr\b|月度经常性收入"),
    )
    for metric, pattern in metric_patterns:
        if re.search(pattern, normalized, re.IGNORECASE):
            return metric
    return None


def _metric_formula_check(
    metric: str,
    statement: exp.Expression,
) -> tuple[bool, str]:
    """Check metric-specific formula markers in the SQL AST."""
    sums = list(statement.find_all(exp.Sum))
    counts = list(statement.find_all(exp.Count))
    divisions = list(statement.find_all(exp.Div))

    def has_sum(column_name: str) -> bool:
        """Return whether a SUM references the requested source column."""
        return any(
            any(
                isinstance(column, exp.Column)
                and column.name.lower() == column_name
                for column in aggregate.find_all(exp.Column)
            )
            for aggregate in sums
        )

    if metric == "mrr":
        ok = has_sum("mrr_amount")
        return ok, (
            "SQL sums subscriptions.mrr_amount for MRR."
            if ok
            else "MRR contract requires SUM(subscriptions.mrr_amount)."
        )
    if metric == "mrr_lost":
        ok = has_sum("mrr_lost")
        return ok, (
            "SQL sums churn_events.mrr_lost for lost MRR."
            if ok
            else "Lost-MRR contract requires SUM(churn_events.mrr_lost)."
        )
    if metric == "arr":
        multiplies_twelve = any(
            any(
                isinstance(literal, exp.Literal)
                and literal.is_number
                and float(literal.this) == 12
                for literal in multiplication.find_all(exp.Literal)
            )
            for multiplication in statement.find_all(exp.Mul)
        )
        ok = has_sum("mrr_amount") and multiplies_twelve
        return ok, (
            "SQL derives ARR from MRR multiplied by 12."
            if ok
            else "ARR contract requires SUM(mrr_amount) multiplied by 12."
        )
    if metric in {"invoice_amount"}:
        ok = has_sum("amount")
        return ok, (
            "SQL sums invoice amount."
            if ok
            else "Invoice amount contract requires SUM(amount)."
        )
    if metric == "payment_amount":
        ok = has_sum("amount")
        return ok, (
            "SQL sums payment amount."
            if ok
            else "Payment amount contract requires SUM(amount)."
        )
    if metric in {"active_accounts", "churn_events", "new_subscriptions"}:
        ok = bool(counts)
        return ok, (
            f"SQL uses a count for {metric}."
            if ok
            else f"{metric} contract requires a COUNT aggregate."
        )
    if metric in {
        "customer_churn_rate",
        "mrr_churn_rate",
        "nrr",
    }:
        ok = bool(divisions)
        return ok, (
            f"SQL computes {metric} through division."
            if ok
            else f"{metric} contract requires a ratio computation."
        )
    return False, f"No formula contract exists for {metric}."


def _question_has_time_scope(question: str) -> bool:
    """Return whether the question contains an explicit time constraint."""
    return bool(
        re.search(
            r"\b20\d{2}(?:-\d{2}(?:-\d{2})?)?\b|"
            r"\b(?:january|february|march|april|may|june|july|august|"
            r"september|october|november|december)\b|"
            r"\bq[1-4]\b|\blast\s+(?:six|6)\b|"
            r"2026年|季度|过去.*月",
            question,
            re.IGNORECASE,
        )
    )


def _periods_are_monthly_contiguous(periods: list[str]) -> bool:
    """Return whether YYYY-MM periods are unique and consecutive."""
    if not periods:
        return False
    try:
        parsed = [
            date(int(period[:4]), int(period[5:]), 1)
            for period in periods
        ]
    except (TypeError, ValueError):
        return False
    if len(parsed) != len(set(parsed)):
        return False
    return all(
        (current.year * 12 + current.month)
        - (previous.year * 12 + previous.month)
        == 1
        for previous, current in zip(parsed, parsed[1:])
    )


def _check(
    check_id: str,
    status: str,
    message: str,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create one deterministic verification check record."""
    return {
        "id": check_id,
        "status": status,
        "message": message,
        "evidence": evidence or {},
    }


def _aggregate_status(checks: list[dict[str, Any]]) -> VerificationStatus:
    """Aggregate check outcomes without allowing false-positive verification."""
    statuses = {check.get("status") for check in checks}
    if "fail" in statuses:
        return "inconsistent"
    if "review" in statuses:
        return "needs_review"
    return "contract_consistent"
