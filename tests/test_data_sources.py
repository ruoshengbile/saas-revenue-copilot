from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from agent.data_sources import DataSourceRegistry


class DataSourceRegistryTest(unittest.TestCase):
    def test_resolves_allowlisted_sqlite_and_public_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = root / "analytics.db"
            connection = sqlite3.connect(database)
            connection.execute("CREATE TABLE metrics (value INTEGER)")
            connection.close()
            config = root / "config" / "sources.yaml"
            config.parent.mkdir()
            config.write_text(
                f"""
version: 1
sources:
  - id: finance_ro
    name: Finance read replica
    kind: sqlite
    location: ../analytics.db
    capabilities: [analysis]
    allowed_tables: [metrics]
""",
                encoding="utf-8",
            )

            registry = DataSourceRegistry.from_yaml(config)
            resolved = registry.resolve_sqlite("finance_ro")
            public = registry.list()[0]

        self.assertEqual(resolved, database.resolve())
        self.assertEqual(public["id"], "finance_ro")
        self.assertEqual(public["capabilities"], ["analysis"])
        self.assertNotIn("location", public)

    def test_rejects_unknown_or_non_analysis_sources(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = root / "raw"
            raw.mkdir()
            (raw / "accounts.csv").write_text(
                "account_id,region\nACC-1,APAC\n",
                encoding="utf-8",
            )
            config = root / "sources.yaml"
            config.write_text(
                """
version: 1
sources:
  - id: raw_files
    name: Raw files
    kind: csv_directory
    location: raw
    capabilities: [inventory, sample]
    allowed_tables: [accounts]
""",
                encoding="utf-8",
            )
            registry = DataSourceRegistry.from_yaml(config)

            with self.assertRaises(PermissionError):
                registry.resolve_sqlite("missing")
            with self.assertRaises(ValueError):
                registry.resolve_sqlite("raw_files")
            self.assertEqual(
                registry.inventory("raw_files"),
                [{"table": "accounts", "columns": ["account_id", "region"]}],
            )


if __name__ == "__main__":
    unittest.main()
