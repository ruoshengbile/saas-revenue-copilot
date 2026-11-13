from __future__ import annotations

import unittest

from agent.pgvector_memory import PgVectorConfig, PgVectorMemoryStore


class FakeCursor:
    def __init__(self, rows=None) -> None:
        self.rows = rows or []
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def execute(self, sql, params):
        self.executed.append((sql, params))

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, rows=None) -> None:
        self.cursor_instance = FakeCursor(rows)
        self.committed = False
        self.closed = False

    def cursor(self):
        return self.cursor_instance

    def commit(self) -> None:
        self.committed = True

    def close(self) -> None:
        self.closed = True


class PgVectorMemoryTest(unittest.TestCase):
    def test_search_always_filters_by_user(self) -> None:
        connection = FakeConnection(
            [("mem-1", "preference", "Prefer APAC.", 0.91)]
        )
        store = PgVectorMemoryStore(
            PgVectorConfig(dsn="postgresql://secret", embedding_dimensions=3),
            connection_factory=lambda dsn: connection,
        )

        hits = store.search(
            user_id="user-a",
            query_embedding=[0.1, 0.2, 0.3],
        )

        sql, params = connection.cursor_instance.executed[0]
        self.assertIn("WHERE user_id = %s", sql)
        self.assertEqual(params[1], "user-a")
        self.assertEqual(hits[0].memory_id, "mem-1")
        self.assertTrue(connection.closed)
        self.assertNotIn("secret", repr(store.config))

    def test_upsert_uses_parameterized_values(self) -> None:
        connection = FakeConnection()
        store = PgVectorMemoryStore(
            PgVectorConfig(dsn="postgresql://secret", embedding_dimensions=3),
            connection_factory=lambda dsn: connection,
        )

        store.upsert(
            user_id="user-a",
            memory_id="mem-1",
            category="preference",
            content="Prefer APAC.",
            embedding=[0.1, 0.2, 0.3],
        )

        sql, params = connection.cursor_instance.executed[0]
        self.assertIn("ON CONFLICT (memory_id)", sql)
        self.assertEqual(params[:3], ("mem-1", "user-a", "preference"))
        self.assertTrue(connection.committed)

    def test_embedding_dimension_mismatch_fails_before_query(self) -> None:
        store = PgVectorMemoryStore(
            PgVectorConfig(dsn="postgresql://secret", embedding_dimensions=3),
            connection_factory=lambda dsn: FakeConnection(),
        )

        with self.assertRaises(ValueError):
            store.search(user_id="user-a", query_embedding=[1.0, 2.0])


if __name__ == "__main__":
    unittest.main()
