from __future__ import annotations

import sqlite3
import unittest

from agent.db import connect_readonly
from agent.minimal_text2sql import DEFAULT_DB


class ReadOnlyDatabaseTest(unittest.TestCase):
    def test_connection_allows_select_and_rejects_writes(self) -> None:
        connection = connect_readonly(DEFAULT_DB)
        try:
            count = connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
            with self.assertRaises(sqlite3.OperationalError):
                connection.execute(
                    "INSERT INTO accounts VALUES "
                    "('x', 'x', 'x', 'x', '2026-01-01', 'REP-01')"
                )
        finally:
            connection.close()

        self.assertGreater(count, 0)


if __name__ == "__main__":
    unittest.main()
