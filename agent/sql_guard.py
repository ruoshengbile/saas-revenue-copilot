"""Read-only SQL guard shared by the fixture and LLM-backed agents."""

from __future__ import annotations

import re


BLOCKED_SQL = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|"
    r"ATTACH|DETACH|PRAGMA|VACUUM)\b",
    re.IGNORECASE,
)


def _has_multiple_statements(sql: str) -> bool:
    """Detect an additional executable SQL statement."""
    quote: str | None = None
    index = 0
    while index < len(sql):
        char = sql[index]
        if quote is not None:
            if char == quote:
                if index + 1 < len(sql) and sql[index + 1] == quote:
                    index += 2
                    continue
                quote = None
        elif char in {"'", '"', "`"}:
            quote = char
        elif char == ";":
            return bool(sql[index + 1 :].strip())
        index += 1
    return False


def validate_readonly_sql(sql: str) -> tuple[bool, str]:
    """Validate that SQL is one read-only SELECT or CTE."""
    normalized = sql.strip().rstrip(";").strip()
    if not normalized:
        return False, "SQL is empty"
    if _has_multiple_statements(normalized):
        return False, "Only one read-only SQL statement is allowed"
    if BLOCKED_SQL.search(normalized):
        return False, "Only read-only SELECT/CTE queries are allowed"
    if not re.match(r"^(SELECT|WITH)\b", normalized, re.IGNORECASE):
        return False, "SQL must start with SELECT or WITH"
    return True, ""
