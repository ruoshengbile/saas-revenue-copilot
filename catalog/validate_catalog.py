#!/usr/bin/env python3
"""Validate catalog files against the generated SQLite database."""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_ROOT / "data" / "saas.db"
DEFAULT_CATALOG = PROJECT_ROOT / "catalog"


def load_csv(path: Path) -> list[dict[str, str]]:
    """Load one catalog CSV into dictionaries."""
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def parse_sql_examples(path: Path) -> dict[str, str]:
    """Extract each table's reference SQL answer from the YAML examples."""
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))[""]
    examples: dict[str, str] = {}
    for table, text in payload.items():
        answer_lines: list[str] = []
        for line in text.strip().splitlines():
            if line.startswith("A:"):
                answer_lines = [line[2:].strip()]
            elif answer_lines:
                answer_lines.append(line)
        examples[table] = "\n".join(answer_lines).strip()
    return examples


def main() -> int:
    """Validate catalog tables, columns, metrics and examples."""
    parser = argparse.ArgumentParser(description="Validate catalog consistency.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    args = parser.parse_args()

    table_info = yaml.safe_load(
        (args.catalog / "table_info.yaml").read_text(encoding="utf-8")
    )[""]
    metrics = yaml.safe_load(
        (args.catalog / "metrics.yaml").read_text(encoding="utf-8")
    )["metrics"]
    table_columns = load_csv(args.catalog / "table_columns.csv")
    table_spec_columns = load_csv(args.catalog / "table_spec_columns.csv")
    common_columns = load_csv(args.catalog / "common_columns.csv")
    selection_examples = load_csv(args.catalog / "table_selection_example.csv")
    sql_examples = parse_sql_examples(args.catalog / "sql_example.yaml")

    expected_tables = set(table_info)
    mapped_tables = {row["table_name"] for row in table_columns}
    spec_tables = {row["table_name"] for row in table_spec_columns}

    common_by_name = {
        row["column_name"]: row
        for row in common_columns
        if row.get("column_name") and row.get("type")
    }
    spec_by_key = {
        (row["table_name"], row["column_name"]): row
        for row in table_spec_columns
        if row.get("column_name")
    }
    columns_by_table: dict[str, list[str]] = defaultdict(list)
    for row in table_columns:
        columns_by_table[row["table_name"]].append(row["column_name"])

    connection = sqlite3.connect(args.db)
    try:
        actual_tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
            if not row[0].startswith("sqlite_")
        }

        failures: list[str] = []
        if expected_tables != mapped_tables:
            failures.append(
                f"table_info/table_columns mismatch: {expected_tables ^ mapped_tables}"
            )
        if expected_tables != spec_tables:
            failures.append(
                f"table_info/table_spec_columns mismatch: {expected_tables ^ spec_tables}"
            )
        if expected_tables != actual_tables:
            failures.append(
                f"catalog/sqlite tables mismatch: {expected_tables ^ actual_tables}"
            )

        for table, columns in columns_by_table.items():
            for column in columns:
                if (table, column) not in spec_by_key and column not in common_by_name:
                    failures.append(f"missing column metadata: {table}.{column}")

        expected_metrics = {
            "mrr",
            "arr",
            "customer_churn_rate",
            "mrr_churn_rate",
            "nrr",
        }
        if set(metrics) != expected_metrics:
            failures.append(
                f"metric keys mismatch: {set(metrics) ^ expected_metrics}"
            )

        if set(sql_examples) != expected_tables:
            failures.append(
                f"sql_example tables mismatch: {set(sql_examples) ^ expected_tables}"
            )

        for example in selection_examples:
            try:
                selected_tables = json.loads(example["selected_tables"])
            except (KeyError, json.JSONDecodeError) as error:
                failures.append(f"invalid table selection row: {error}")
                continue
            unknown = set(selected_tables) - expected_tables
            if unknown:
                failures.append(
                    f"unknown selected tables in example: {sorted(unknown)}"
                )

        for table, sql in sql_examples.items():
            try:
                connection.execute(sql).fetchall()
            except Exception as error:  # noqa: BLE001 - report all broken examples
                failures.append(f"sql_example failed for {table}: {error}")

        if failures:
            for failure in failures:
                print(f"FAIL {failure}")
            return 1

        print(f"PASS tables: {len(expected_tables)}")
        print(f"PASS columns: {sum(len(value) for value in columns_by_table.values())}")
        print(f"PASS metrics: {sorted(metrics)}")
        print(f"PASS SQL examples: {len(sql_examples)}")
        print(f"PASS table-selection examples: {len(selection_examples)}")
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
