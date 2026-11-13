"""DeepSeek/OpenAI-compatible planner for the B2.2 Text2SQL agent."""

from __future__ import annotations

import csv
import json
import os
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from agent.observability import LLMUsageAccumulator
from agent.sql_guard import validate_readonly_sql


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOG_DIR = PROJECT_ROOT / "catalog"

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

if load_dotenv is not None:
    load_dotenv(PROJECT_ROOT / ".env", override=True)


class LLMProviderError(RuntimeError):
    """Raised when the model provider is unavailable or rejects the request."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        """Initialize the instance with its required dependencies."""
        super().__init__(message)
        self.retryable = retryable


def _is_retryable_provider_error(error: BaseException) -> bool:
    """Return whether a provider error is transient and safe to retry."""
    text = f"{type(error).__name__}: {error}".lower()
    if any(marker in text for marker in ("401", "403", "unauthorized", "invalid api key")):
        return False
    return any(
        marker in text
        for marker in (
            "timeout",
            "timed out",
            "connection",
            "connecterror",
            "rate limit",
            "429",
            "500",
            "502",
            "503",
            "504",
            "temporarily unavailable",
        )
    )

SYSTEM_PROMPT = """You are a careful Text2SQL planner for a SaaS revenue database.

You must return one JSON object only, with these keys:
- reasoning: short explanation of the metric, tables and filters
- tables: list of exact table names used
- sql: one SQLite SELECT or WITH...SELECT query

Hard rules:
- Use only the tables and columns in the provided catalog.
- Use SQLite syntax.
- Never generate INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, PRAGMA or DDL.
- Use subscriptions.mrr_amount for MRR.
- Active subscription at a date means:
  start_date <= date AND (end_date IS NULL OR end_date > date).
- Prefer explicit JOINs or window functions over correlated subqueries.
- Do not use a correlated subquery whose ORDER BY references an outer-query column.
- ARR = MRR * 12.
- Invoice amount and payment amount are not MRR.
- Customer region is accounts.region.
- Churn uses churn_events.churned_at and churn_events.mrr_lost.
- NRR uses the same cohort of accounts at start and end; exclude new accounts.
- Use the data window 2024-10-01 through 2026-09-30.
- Do not wrap SQL in markdown fences.
"""


def load_catalog_context() -> str:
    """Load catalog context for this module."""
    table_info = yaml.safe_load(
        (CATALOG_DIR / "table_info.yaml").read_text(encoding="utf-8")
    )[""]
    with (CATALOG_DIR / "table_spec_columns.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        columns = list(csv.DictReader(handle))

    columns_by_table: dict[str, list[dict[str, str]]] = defaultdict(list)
    for column in columns:
        columns_by_table[column["table_name"]].append(column)

    lines: list[str] = []
    for table_name, info in table_info.items():
        lines.append(f"## {table_name}")
        lines.append(str(info.get("description", "")).strip())
        lines.append(f"SQL rule: {info.get('sql_rule', '')}")
        lines.append("Columns:")
        for column in columns_by_table[table_name]:
            lines.append(
                "- "
                f"{column['column_name']} "
                f"({column['type']}, {column['category']}): "
                f"{column['description']}"
            )
        lines.append("")
    return "\n".join(lines)


def load_metric_context() -> str:
    """Load metric context for this module."""
    metrics = yaml.safe_load(
        (CATALOG_DIR / "metrics.yaml").read_text(encoding="utf-8")
    )["metrics"]
    lines: list[str] = []
    for name, metric in metrics.items():
        lines.append(f"## {name}: {metric['description']}")
        lines.append(f"Formula: {metric['formula']}")
        for note in metric.get("notes", []):
            lines.append(f"- {note}")
    return "\n".join(lines)


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract json object for this module."""
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        candidate = text[start : end + 1]
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {}
    return {}


class DeepSeekPlanner:
    """OpenAI-compatible DeepSeek planner.

    Environment variables:
      DEEPSEEK_API_KEY
      DEEPSEEK_BASE_URL (default: https://api.deepseek.com)
      DEEPSEEK_MODEL    (default: deepseek-flash)
    """

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        temperature: float = 0.0,
    ) -> None:
        """Initialize the instance with its required dependencies."""
        self.model = model or os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
        self.base_url = base_url or os.getenv(
            "DEEPSEEK_BASE_URL", "https://api.deepseek.com"
        )
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY")
        if not self.api_key:
            raise RuntimeError(
                "DEEPSEEK_API_KEY is not set. Set it before running the LLM agent."
            )

        self.llm = ChatOpenAI(
            model=self.model,
            api_key=self.api_key,
            base_url=self.base_url,
            temperature=temperature,
            max_tokens=2048,
        )
        self.catalog_context = load_catalog_context()
        self.metric_context = load_metric_context()
        self.usage = LLMUsageAccumulator(self.model)

    def _invoke_with_retry(self, messages, max_attempts: int = 3):
        """Invoke the chat model with bounded retry and usage accounting."""
        last_error: BaseException | None = None
        for attempt in range(1, max_attempts + 1):
            started = time.perf_counter()
            try:
                response = self.llm.invoke(messages)
                self.usage.record_response(response, started)
                return response
            except Exception as error:  # noqa: BLE001 - provider errors are classified below
                self.usage.record_failure()
                last_error = error
                retryable = _is_retryable_provider_error(error)
                if attempt >= max_attempts or not retryable:
                    raise LLMProviderError(
                        f"LLM provider failed after {attempt} attempt(s): "
                        f"{type(error).__name__}: {error}",
                        retryable=retryable,
                    ) from error
                self.usage.record_retry()
                time.sleep(0.5 * (2 ** (attempt - 1)))
        raise LLMProviderError(
            f"LLM provider failed: {last_error}",
            retryable=False,
        )

    def _build_messages(self, question: str, feedback: str | None = None):
        """Build catalog, metric and correction messages for the planner."""
        user_prompt = f"""Catalog:
                            {self.catalog_context}

                            Metric definitions:
                            {self.metric_context}
                            
                            Question:
                            {question}
                        """
        if feedback:
            user_prompt += f"\nCorrection context:\n{feedback}\nReturn corrected JSON only."
        return [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]

    def _request(self, question: str, feedback: str | None = None) -> dict[str, Any] | None:
        """Request and validate one safe SQL plan from the provider."""
        for _ in range(2):
            response = self._invoke_with_retry(self._build_messages(question, feedback))
            data = extract_json_object(str(response.content))
            sql = str(data.get("sql", "")).strip()
            tables = data.get("tables") or []
            if not isinstance(tables, list) or not tables:
                feedback = "tables must be a non-empty JSON array"
                continue
            if not sql:
                feedback = "sql must be a non-empty string"
                continue
            is_safe, reason = validate_readonly_sql(sql)
            if not is_safe:
                feedback = reason
                continue
            return {
                "category": "llm_generated",
                "reasoning": str(data.get("reasoning", "")),
                "tables": [str(table) for table in tables],
                "sql": sql.rstrip(";"),
            }
        return None

    def plan(self, question: str) -> dict[str, Any] | None:
        """Generate or return a validated query plan."""
        return self._request(question)

    def reset_usage(self) -> None:
        """Reset accumulated LLM usage for the next case."""
        self.usage.reset()

    def usage_snapshot(self) -> dict[str, Any]:
        """Return the current LLM usage and cost accounting snapshot."""
        return self.usage.snapshot().to_dict()

    def repair(
        self,
        question: str,
        previous_sql: str,
        execution_error: str,
    ) -> dict[str, Any] | None:
        """Ask the planner to repair a previously failed SQL query."""
        feedback = f"""The previous SQL failed to execute.
Previous SQL:
{previous_sql}

Execution error:
{execution_error}

Return a corrected SQLite query. Keep the same business intent, use only
catalog tables/columns, avoid the exact failed pattern, and return JSON only.
"""
        return self._request(question, feedback)
