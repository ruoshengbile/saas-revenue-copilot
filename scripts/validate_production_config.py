#!/usr/bin/env python3
"""Fail when production security configuration is incomplete."""

from __future__ import annotations

import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.production_config import validate_production_environment


def main() -> int:
    """Print production configuration problems and return an exit code."""

    problems = validate_production_environment()
    if problems:
        for problem in problems:
            print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    print("Production configuration passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
