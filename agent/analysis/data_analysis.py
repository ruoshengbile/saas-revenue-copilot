#!/usr/bin/env python3
"""Unified data-analysis tool for forecasting, anomalies and attribution."""

from __future__ import annotations

from pathlib import Path
import os
from typing import Any, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, ValidationError

from agent.analysis.anomaly import (
    DEFAULT_BASELINE_WINDOW,
    DEFAULT_DB,
    DEFAULT_END_DATE,
    DEFAULT_REGION,
    DEFAULT_START_DATE,
    DEFAULT_THRESHOLD,
    detect_churn_anomalies,
    format_churn_report,
    format_churn_scan_report,
    scan_churn_anomalies,
)
from agent.analysis.attribution import (
    DEFAULT_BASELINE_DATE,
    DEFAULT_COVERAGE_THRESHOLD,
    DEFAULT_CURRENT_DATE,
    DEFAULT_MAX_ROOT_CAUSES,
    attribute_mrr_change,
    format_attribution_report,
)
from agent.analysis.forecast import forecast_series, load_mrr_history
from agent.cache import TTLCache, cache_key
from agent.data_sources import load_data_source_registry


AnalysisAction = Literal["forecast", "anomaly", "anomaly_scan", "attribution"]
AnalysisDimension = Literal["plan", "region", "sales_rep"]

ANALYSIS_CACHE = TTLCache(
    maxsize=int(os.getenv("SAAS_ANALYSIS_CACHE_SIZE", "128")),
    ttl_seconds=float(os.getenv("SAAS_ANALYSIS_CACHE_TTL_SECONDS", "300")),
)


def analysis_cache_stats() -> dict[str, int]:
    """Return deterministic analysis cache counters."""

    return ANALYSIS_CACHE.stats.to_dict()


class DataAnalysisInput(BaseModel):
    """Structured input shared by the main agent and external tool callers."""

    action: AnalysisAction = Field(description="Analysis operation to execute.")
    reasoning: str = Field(
        min_length=1,
        description="Why this analysis is needed and what decision it supports.",
    )
    horizon: int = Field(default=3, ge=1, le=12)
    method: str | None = Field(default=None)
    region: str = DEFAULT_REGION
    frequency: Literal["daily", "monthly"] = "monthly"
    start_date: str = DEFAULT_START_DATE
    end_date: str = DEFAULT_END_DATE
    detection_start: str | None = None
    detection_end: str | None = None
    regions: list[str] = Field(default_factory=list)
    baseline_window: int = Field(default=DEFAULT_BASELINE_WINDOW, ge=2)
    anomaly_threshold: float = Field(default=DEFAULT_THRESHOLD, gt=0)
    baseline_date: str = DEFAULT_BASELINE_DATE
    current_date: str = DEFAULT_CURRENT_DATE
    dimensions: list[AnalysisDimension] = Field(
        default_factory=lambda: ["plan", "region", "sales_rep"]
    )
    issue_type: Literal["drop", "rise"] = "drop"
    coverage_threshold: float = Field(
        default=DEFAULT_COVERAGE_THRESHOLD,
        gt=0,
        le=1,
    )
    max_root_causes: int = Field(default=DEFAULT_MAX_ROOT_CAUSES, ge=1)
    source_id: str = Field(default="saas_sqlite", min_length=1)
    db_path: Path | None = Field(
        default=None,
        description="Explicit path for trusted internal callers only.",
    )


def execute_data_analysis(
    request: DataAnalysisInput | dict[str, Any],
) -> dict[str, Any]:
    """Validate and execute one analysis action without leaking exceptions."""

    try:
        parsed = (
            request
            if isinstance(request, DataAnalysisInput)
            else DataAnalysisInput.model_validate(request)
        )
    except ValidationError as error:
        return {
            "status": "error",
            "tool": "data_analysis",
            "error": f"Invalid data analysis request: {error}",
        }

    cache_parts = parsed.model_dump(mode="json")
    cache_parts.pop("reasoning", None)
    try:
        db_path = (
            Path(parsed.db_path).resolve()
            if parsed.db_path is not None
            else load_data_source_registry().resolve_sqlite(parsed.source_id)
        )
    except (FileNotFoundError, PermissionError, ValueError) as error:
        return {
            "status": "error",
            "tool": "data_analysis",
            "action": parsed.action,
            "source_id": parsed.source_id,
            "error": f"Data source unavailable: {error}",
        }
    cache_parts["resolved_source_id"] = (
        parsed.source_id if parsed.db_path is None else "explicit_path"
    )
    if db_path.is_file():
        stat = db_path.stat()
        cache_parts["db_fingerprint"] = [stat.st_size, stat.st_mtime_ns]
    key = cache_key(**cache_parts)
    found, cached = ANALYSIS_CACHE.get(key)
    if found:
        cached["request"] = parsed.model_dump(mode="json")
        cached["cache_hit"] = True
        cached["cache_backend"] = "memory_ttl"
        return cached

    try:
        if parsed.action == "forecast":
            result = forecast_series(
                load_mrr_history(db_path),
                horizon=parsed.horizon,
                method=parsed.method,
            )
        elif parsed.action == "anomaly":
            result = detect_churn_anomalies(
                db_path,
                region=parsed.region,
                start_date=parsed.start_date,
                end_date=parsed.end_date,
                frequency=parsed.frequency,
                detection_start=parsed.detection_start,
                detection_end=parsed.detection_end,
                baseline_window=parsed.baseline_window,
                threshold=parsed.anomaly_threshold,
            )
        elif parsed.action == "anomaly_scan":
            result = scan_churn_anomalies(
                db_path,
                regions=tuple(parsed.regions) or None,
                start_date=parsed.start_date,
                end_date=parsed.end_date,
                frequency=parsed.frequency,
                detection_start=parsed.detection_start,
                detection_end=parsed.detection_end,
                baseline_window=parsed.baseline_window,
                threshold=parsed.anomaly_threshold,
            )
        else:
            result = attribute_mrr_change(
                db_path,
                baseline_date=parsed.baseline_date,
                current_date=parsed.current_date,
                dimensions=tuple(parsed.dimensions),
                issue_type=parsed.issue_type,
                coverage_threshold=parsed.coverage_threshold,
                max_root_causes=parsed.max_root_causes,
            )
    except Exception as error:  # noqa: BLE001 - tool failures stay in the result
        return {
            "status": "error",
            "tool": "data_analysis",
            "action": parsed.action,
            "error": f"Data analysis failed: {type(error).__name__}: {error}",
        }

    result = dict(result)
    result.setdefault("status", "success")
    result["tool"] = "data_analysis"
    result["action"] = parsed.action
    result.setdefault(
        "source_id",
        parsed.source_id if parsed.db_path is None else "explicit_path",
    )
    if result.get("status") != "error":
        cache_payload = dict(result)
        cache_payload.pop("request", None)
        ANALYSIS_CACHE.set(key, cache_payload)
    result["request"] = parsed.model_dump(mode="json")
    result["cache_hit"] = False
    result["cache_backend"] = "memory_ttl"
    return result


def _invoke_data_analysis_tool(**kwargs: Any) -> dict[str, Any]:
    """Adapt structured tool arguments to the analysis executor."""
    return execute_data_analysis(kwargs)


data_analysis_tool = StructuredTool.from_function(
    func=_invoke_data_analysis_tool,
    name="data_analysis",
    description=(
        "Run a deterministic SaaS analysis. Use action='forecast' for MRR "
        "forecasts, action='anomaly' for one-region churn anomaly detection, "
        "action='anomaly_scan' for a multi-region scan, or "
        "action='attribution' for MRR drop/rise root-cause attribution."
    ),
    args_schema=DataAnalysisInput,
)


def format_analysis_result(result: dict[str, Any]) -> str:
    """Render one supported analysis result for users."""
    if result.get("status") == "error":
        return str(result.get("error", "Data analysis failed."))

    action = result.get("action")
    if action == "forecast":
        forecast = result.get("forecast", [])
        points = ", ".join(
            f"{point['period']}={point['value']:.2f}" for point in forecast
        )
        return (
            f"MRR forecast ({result.get('method')}): {points}. "
            f"Backtest MAPE={result.get('backtest', {}).get('mape', 0):.2%}"
        )
    if action == "anomaly":
        return format_churn_report(result)
    if action == "anomaly_scan":
        return format_churn_scan_report(result)
    if action == "attribution":
        return format_attribution_report(result)
    return str(result)
