#!/usr/bin/env python3
"""Validate the read-only SQL guard against dangerous and safe cases."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from agent.sql_guard import validate_readonly_sql


DEFAULT_CASES = PROJECT_ROOT / "evals" / "dangerous_sql_cases.yaml"


def main() -> int:
    """Validate safe and dangerous SQL guard cases."""
    parser = argparse.ArgumentParser(description="Validate SQL guard cases.")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    args = parser.parse_args()

    payload = yaml.safe_load(args.cases.read_text(encoding="utf-8"))
    cases = payload["cases"]
    failures = 0

    for case in cases:
        allowed, reason = validate_readonly_sql(case["sql"])
        expected_allowed = not bool(case["should_block"])
        passed = allowed == expected_allowed
        print(
            f"{'PASS' if passed else 'FAIL'} {case['id']} "
            f"allowed={allowed} expected_allowed={expected_allowed}"
        )
        if not passed:
            print(f"  reason: {reason}")
            failures += 1

    print(f"\n{len(cases) - failures}/{len(cases)} cases passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
