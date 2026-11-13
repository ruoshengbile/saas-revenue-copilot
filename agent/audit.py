"""Append-only JSONL audit log for SQL executions."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AUDIT_PATH = PROJECT_ROOT / "data" / "audit" / "sql_audit.jsonl"
_STRING_LITERAL = re.compile(r"'(?:''|[^'])*'")
_NUMBER_LITERAL = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_SECRET = re.compile(
    r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+|(api[_-]?key\s*[=:]\s*)\S+"
)


def mask_sql(sql: str) -> str:
    """Mask string and numeric SQL literals before audit persistence."""

    masked = _STRING_LITERAL.sub("'?'", sql)
    return _NUMBER_LITERAL.sub("?", masked)


def redact_text(text: str) -> str:
    """Redact common PII and credential patterns from audit text."""

    redacted = _EMAIL.sub("<email>", text)
    return _SECRET.sub(lambda match: f"{match.group(1) or match.group(2)}<redacted>", redacted)


class AuditLogger:
    def __init__(
        self,
        path: Path | None = None,
        enabled: bool = True,
        mask_literals: bool = True,
        max_bytes: int = 5_000_000,
    ) -> None:
        """Initialize the instance with its required dependencies."""
        self.path = path or DEFAULT_AUDIT_PATH
        self.enabled = enabled
        self.mask_literals = mask_literals
        self.max_bytes = max_bytes

    def log_execution(
        self,
        *,
        question: str,
        sql: str,
        status: str,
        row_count: int | None,
        duration_ms: float,
        retry_count: int,
        error_type: str = "",
        error: str = "",
        request_id: str = "",
        user_id: str = "",
        thread_id: str = "",
        tool_name: str = "text2sql",
    ) -> None:
        """Append one correlated SQL execution audit record."""
        if not self.enabled:
            return

        record: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "question": question,
            "sql": mask_sql(sql) if self.mask_literals else sql,
            "status": status,
            "row_count": row_count,
            "duration_ms": round(duration_ms, 2),
            "retry_count": retry_count,
            "error_type": error_type,
            "error": redact_text(error),
            "request_id": request_id,
            "user_id": user_id,
            "thread_id": thread_id,
            "tool_name": tool_name,
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size >= self.max_bytes:
                backup = self.path.with_name(self.path.name + ".1")
                if backup.exists():
                    backup.unlink()
                self.path.replace(backup)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            # Auditing must never break the user-facing query path.
            return
