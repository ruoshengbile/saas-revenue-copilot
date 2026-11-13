#!/usr/bin/env python3
"""Execute every Gold SQL against the generated SQLite database."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.db import connect_readonly


DEFAULT_DB = PROJECT_ROOT / "data" / "saas.db"
DEFAULT_QUESTIONS = PROJECT_ROOT / "evals" / "gold_questions.yaml"


def main() -> int:
    """Execute all Gold SQL statements and report query validation results."""
    parser = argparse.ArgumentParser(description="Validate Gold SQL questions.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    args = parser.parse_args()

    if not args.db.exists():
        print(f"Database not found: {args.db}", file=sys.stderr)
        return 2

    payload = yaml.safe_load(args.questions.read_text(encoding="utf-8"))
    questions = payload.get("questions", [])
    if not questions:
        print("No questions found.", file=sys.stderr)
        return 2

    seen_ids: set[str] = set()
    failures = 0
    connection = connect_readonly(args.db)
    try:
        for question in questions:
            question_id = question.get("id", "<missing-id>")
            if question_id in seen_ids:
                print(f"FAIL {question_id}: duplicate id")
                failures += 1
                continue
            seen_ids.add(question_id)

            try:
                cursor = connection.execute(question["expected_sql"])
                rows = cursor.fetchall()
                columns = [description[0] for description in cursor.description or []]
            except Exception as error:  # noqa: BLE001 - report every invalid SQL
                print(f"FAIL {question_id}: {error}")
                failures += 1
                continue

            expected_columns = question.get("expected_columns") or []
            missing_columns = [
                column for column in expected_columns if column not in columns
            ]
            min_rows = int(question.get("min_rows", 1))
            if missing_columns:
                print(f"FAIL {question_id}: missing columns {missing_columns}")
                failures += 1
                continue
            if len(rows) < min_rows:
                print(f"FAIL {question_id}: {len(rows)} rows < min_rows={min_rows}")
                failures += 1
                continue

            print(f"PASS {question_id}: rows={len(rows)}, columns={columns}")
    finally:
        connection.close()

    print(f"\n{len(questions) - failures}/{len(questions)} questions passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
