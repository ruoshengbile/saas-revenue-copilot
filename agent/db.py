#!/usr/bin/env python3
"""Database connection helpers that enforce read-only analytics access."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def connect_readonly(db_path: Path | str) -> sqlite3.Connection:
    """Open an existing SQLite database with read-only and query-only safeguards."""

    path = Path(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"database not found: {path}")
    connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    connection.execute("PRAGMA query_only = ON")
    return connection
