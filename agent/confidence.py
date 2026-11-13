"""Small, deterministic confidence checks for the MVP."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ConfidenceAssessment:
    score: float
    reasons: list[str]
    requires_review: bool


def assess_sql_confidence(
    question: str,
    sql: str,
    tables: list[str],
    threshold: float = 0.7,
) -> ConfidenceAssessment:
    """Score SQL confidence with deterministic review rules."""
    score = 1.0
    reasons: list[str] = []
    question_lower = question.lower()
    sql_lower = sql.lower()

    if not tables:
        score = 0.0
        reasons.append("No catalog tables were selected")
    if not sql.strip():
        score = 0.0
        reasons.append("SQL is empty")
    if "select *" in sql_lower:
        score -= 0.1
        reasons.append("SELECT * may return unnecessary columns")
    if re.search(r"\b(by|per|each)\b", question_lower) and "group by" not in sql_lower:
        score -= 0.25
        reasons.append("Question implies grouping but SQL has no GROUP BY")
    if re.search(r"\b(monthly|daily|weekly|quarter|trend|over time)\b", question_lower):
        if "strftime" not in sql_lower and "group by" not in sql_lower:
            score -= 0.25
            reasons.append("Question implies time series but SQL has no time grouping")
    if re.search(r"\b(last|past|since|between|quarter|month|2026)\b", question_lower):
        if not re.search(
            r"\b(where|start_date|end_date|invoice_date|paid_at|churned_at|occurred_at)\b",
            sql_lower,
        ):
            score -= 0.2
            reasons.append("Question implies a time window but SQL has no date filter")

    score = max(0.0, min(1.0, score))
    return ConfidenceAssessment(
        score=round(score, 2),
        reasons=reasons,
        requires_review=score < threshold,
    )
