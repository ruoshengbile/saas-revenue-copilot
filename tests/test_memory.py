from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from langgraph.store.sqlite import SqliteStore

from agent.memory import MemoryConfig, SqliteMemoryStore


class SqliteMemoryTest(unittest.TestCase):
    def test_crud_and_deduplication(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with SqliteStore.from_conn_string(
                str(Path(directory) / "memories.sqlite")
            ) as store:
                memory = SqliteMemoryStore(store)
                first = memory.remember(
                    "user-1",
                    "Default to APAC unless another region is named.",
                )
                duplicate = memory.remember(
                    "user-1",
                    "Default to APAC unless another region is named.",
                )
                self.assertEqual(first.key, duplicate.key)
                self.assertEqual(len(memory.list("user-1")), 1)
                self.assertTrue(memory.delete("user-1", first.key))
                self.assertEqual(memory.list("user-1"), [])
                self.assertFalse(memory.delete("user-1", first.key))

    def test_memories_are_isolated_by_user(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with SqliteStore.from_conn_string(
                str(Path(directory) / "memories.sqlite")
            ) as store:
                memory = SqliteMemoryStore(store)
                memory.remember("user-a", "Prefer APAC.")
                memory.remember("user-b", "Prefer Europe.")

                self.assertEqual(len(memory.list("user-a")), 1)
                self.assertIn("APAC", memory.list("user-a")[0].text)
                self.assertIn("Europe", memory.list("user-b")[0].text)

    def test_relevant_memory_and_context_are_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with SqliteStore.from_conn_string(
                str(Path(directory) / "memories.sqlite")
            ) as store:
                memory = SqliteMemoryStore(
                    store,
                    MemoryConfig(
                        max_context_items=2,
                        max_context_chars=120,
                    ),
                )
                memory.remember("user-1", "Prefer APAC region.")
                memory.remember("user-1", "Prefer monthly charts.")
                memory.remember("user-1", "Always show USD.")

                relevant = memory.relevant(
                    "user-1",
                    "Show the APAC situation",
                )
                context = memory.context_for(
                    "user-1",
                    "Show the APAC situation",
                )

                self.assertIn("APAC", relevant[0].text)
                self.assertLessEqual(len(context), 120)
                self.assertIn("Long-term user memory", context)


if __name__ == "__main__":
    unittest.main()
