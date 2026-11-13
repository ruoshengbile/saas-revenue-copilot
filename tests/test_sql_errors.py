from __future__ import annotations

import unittest

from agent.sql_errors import ErrorCategory, RecoveryStrategy, classify_sql_error


class SQLErrorTest(unittest.TestCase):
    def test_missing_table_is_retryable(self) -> None:
        failure = classify_sql_error(RuntimeError("no such table: orders"))
        self.assertEqual(failure.category, ErrorCategory.MISSING_TABLE)
        self.assertEqual(failure.recovery, RecoveryStrategy.RETRY_WITH_NEW_TABLE)
        self.assertTrue(failure.repair_allowed)

    def test_security_error_is_not_retryable(self) -> None:
        failure = classify_sql_error(RuntimeError("not authorized"))
        self.assertEqual(failure.category, ErrorCategory.SECURITY)
        self.assertFalse(failure.repair_allowed)

    def test_timeout_is_abort(self) -> None:
        failure = classify_sql_error(RuntimeError("query timeout"))
        self.assertEqual(failure.category, ErrorCategory.TIMEOUT)
        self.assertEqual(failure.recovery, RecoveryStrategy.ABORT)
        self.assertFalse(failure.repair_allowed)


if __name__ == "__main__":
    unittest.main()
