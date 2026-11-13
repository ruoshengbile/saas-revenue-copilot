#!/usr/bin/env python3
"""Registry-backed access to configured analytics data sources."""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from agent.db import connect_readonly


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "catalog" / "data_sources.yaml"


@dataclass(frozen=True)
class DataSourceConfig:
    """One named, allowlisted data source."""

    source_id: str
    name: str
    kind: str
    location: Path
    capabilities: frozenset[str]
    allowed_tables: frozenset[str]

    @classmethod
    def from_dict(
        cls,
        value: dict[str, Any],
        *,
        base_dir: Path = PROJECT_ROOT,
    ) -> "DataSourceConfig":
        """Validate and normalize one YAML source entry."""
        source_id = str(value.get("id", "")).strip()
        if not source_id or any(
            character not in "abcdefghijklmnopqrstuvwxyz0123456789_-"
            for character in source_id
        ):
            raise ValueError("data source id must use lowercase letters, digits, _ or -")
        kind = str(value.get("kind", "")).strip().lower()
        if kind not in {"sqlite", "csv_directory"}:
            raise ValueError(f"unsupported data source kind: {kind}")
        location_value = str(value.get("location", "")).strip()
        if not location_value:
            raise ValueError(f"data source {source_id} requires a location")
        location = Path(location_value)
        if not location.is_absolute():
            location = base_dir / location
        capabilities = frozenset(
            str(item).strip().lower()
            for item in value.get("capabilities", [])
            if str(item).strip()
        )
        allowed_tables = frozenset(
            str(item).strip()
            for item in value.get("allowed_tables", [])
            if str(item).strip()
        )
        if not capabilities:
            raise ValueError(f"data source {source_id} requires capabilities")
        return cls(
            source_id=source_id,
            name=str(value.get("name", source_id)).strip() or source_id,
            kind=kind,
            location=location.resolve(),
            capabilities=capabilities,
            allowed_tables=allowed_tables,
        )

    def public_dict(self) -> dict[str, Any]:
        """Return non-sensitive source metadata for APIs and prompts."""
        return {
            "id": self.source_id,
            "name": self.name,
            "kind": self.kind,
            "capabilities": sorted(self.capabilities),
            "tables": sorted(self.allowed_tables),
            "available": self.location.exists(),
        }


class DataSourceRegistry:
    """Resolve source ids without accepting arbitrary connection paths."""

    def __init__(self, sources: list[DataSourceConfig]) -> None:
        """Store sources by unique id."""
        self._sources = {source.source_id: source for source in sources}
        if len(self._sources) != len(sources):
            raise ValueError("data source ids must be unique")

    @classmethod
    def from_yaml(cls, path: Path | None = None) -> "DataSourceRegistry":
        """Load a registry from YAML, resolving locations beside the project root."""
        config_path = (path or DEFAULT_CONFIG_PATH).resolve()
        payload = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        base_dir = config_path.parent
        sources = [
            DataSourceConfig.from_dict(item, base_dir=base_dir)
            for item in payload.get("sources", [])
            if isinstance(item, dict)
        ]
        return cls(sources)

    def list(self) -> list[dict[str, Any]]:
        """Return public metadata for every configured source."""
        return [source.public_dict() for source in self._sources.values()]

    def get(self, source_id: str) -> DataSourceConfig:
        """Return one source or reject an unknown id."""
        source = self._sources.get(source_id)
        if source is None:
            raise PermissionError(f"unknown data source: {source_id}")
        return source

    def resolve_sqlite(self, source_id: str) -> Path:
        """Resolve a read-only-capable SQLite source to its validated path."""
        source = self.get(source_id)
        if source.kind != "sqlite":
            raise ValueError(f"data source is not queryable as SQLite: {source_id}")
        if "analysis" not in source.capabilities:
            raise PermissionError(f"data source lacks analysis capability: {source_id}")
        if not source.location.is_file():
            raise FileNotFoundError(f"data source is unavailable: {source_id}")
        return source.location

    def inventory(self, source_id: str) -> list[dict[str, Any]]:
        """List allowlisted tables and columns without exposing storage paths."""
        source = self.get(source_id)
        if source.kind == "sqlite":
            connection = connect_readonly(source.location)
            try:
                rows = connection.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' ORDER BY name"
                ).fetchall()
            finally:
                connection.close()
            tables: list[dict[str, Any]] = []
            connection = connect_readonly(source.location)
            try:
                for row in rows:
                    table = str(row[0])
                    if table not in source.allowed_tables:
                        continue
                    escaped = table.replace('"', '""')
                    columns = connection.execute(
                        f'PRAGMA table_info("{escaped}")'
                    ).fetchall()
                    tables.append(
                        {
                            "table": table,
                            "columns": [str(column[1]) for column in columns],
                        }
                    )
            finally:
                connection.close()
            return tables
        if source.kind == "csv_directory":
            tables: list[dict[str, Any]] = []
            for table in sorted(source.allowed_tables):
                path = source.location / f"{table}.csv"
                if not path.is_file():
                    continue
                with path.open(encoding="utf-8", newline="") as handle:
                    columns = next(csv.reader(handle), [])
                tables.append({"table": table, "columns": columns})
            return tables
        raise ValueError(f"unsupported data source kind: {source.kind}")

    def health(self) -> list[dict[str, Any]]:
        """Report source availability without returning connection details."""
        return [
            {
                "id": source.source_id,
                "kind": source.kind,
                "available": source.location.exists(),
                "capabilities": sorted(source.capabilities),
            }
            for source in self._sources.values()
        ]


def load_data_source_registry(path: Path | None = None) -> DataSourceRegistry:
    """Load the configured registry, allowing an environment override."""
    configured = path or (
        Path(os.environ["SAAS_DATA_SOURCES_FILE"])
        if os.getenv("SAAS_DATA_SOURCES_FILE")
        else DEFAULT_CONFIG_PATH
    )
    return DataSourceRegistry.from_yaml(configured)
