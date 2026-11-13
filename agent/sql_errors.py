"""Execution-error taxonomy for the Text2SQL graph."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ErrorCategory(str, Enum):
    SYNTAX = "syntax"
    MISSING_TABLE = "missing_table"
    MISSING_COLUMN = "missing_column"
    TIMEOUT = "timeout"
    LOCKED = "locked"
    SECURITY = "security"
    UNKNOWN = "unknown"


class RecoveryStrategy(str, Enum):
    RETRY = "retry"
    RETRY_WITH_NEW_TABLE = "retry_with_new_table"
    SURFACE_TO_USER = "surface_to_user"
    ABORT = "abort"


@dataclass(frozen=True)
class SQLFailure:
    category: ErrorCategory
    recovery: RecoveryStrategy
    message: str

    @property
    def repair_allowed(self) -> bool:
        """Return whether the classified error supports SQL repair."""
        return self.recovery in {
            RecoveryStrategy.RETRY,
            RecoveryStrategy.RETRY_WITH_NEW_TABLE,
        }


def classify_sql_error(error: BaseException) -> SQLFailure:
    """Classify a database error and select a recovery strategy."""
    text = f"{type(error).__name__}: {error}".lower()

    if "no such table" in text:
        return SQLFailure(
            ErrorCategory.MISSING_TABLE,
            RecoveryStrategy.RETRY_WITH_NEW_TABLE,
            str(error),
        )
    if "no such column" in text:
        return SQLFailure(
            ErrorCategory.MISSING_COLUMN,
            RecoveryStrategy.RETRY,
            str(error),
        )
    if "syntax error" in text or "near \"" in text:
        return SQLFailure(
            ErrorCategory.SYNTAX,
            RecoveryStrategy.RETRY,
            str(error),
        )
    if "timeout" in text or "timed out" in text:
        return SQLFailure(
            ErrorCategory.TIMEOUT,
            RecoveryStrategy.ABORT,
            str(error),
        )
    if "database is locked" in text:
        return SQLFailure(
            ErrorCategory.LOCKED,
            RecoveryStrategy.ABORT,
            str(error),
        )
    if any(
        marker in text
        for marker in ("not authorized", "readonly", "read-only", "permission denied")
    ):
        return SQLFailure(
            ErrorCategory.SECURITY,
            RecoveryStrategy.SURFACE_TO_USER,
            str(error),
        )
    return SQLFailure(
        ErrorCategory.UNKNOWN,
        RecoveryStrategy.RETRY,
        str(error),
    )
