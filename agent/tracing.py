#!/usr/bin/env python3
"""Request-level trace persistence for the API and agent graph."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRACE_PATH = PROJECT_ROOT / "data" / "observability" / "traces.jsonl"


@dataclass(frozen=True)
class TraceContext:
    request_id: str
    thread_id: str
    user_id: str
    started_at: str

    @classmethod
    def create(cls, request_id: str, thread_id: str, user_id: str) -> "TraceContext":
        """Create trace identifiers and a start timestamp for one request."""
        return cls(
            request_id=request_id,
            thread_id=thread_id,
            user_id=user_id,
            started_at=datetime.now(timezone.utc).isoformat(),
        )


def summarize_event(event: dict[str, Any]) -> dict[str, Any]:
    """Reduce a stream event to trace-safe diagnostic fields."""
    event_type = event.get("type")
    data = event.get("data", {}) if isinstance(event.get("data"), dict) else {}
    summary = {
        "type": event_type,
        "stage": event.get("stage"),
        "sequence": event.get("sequence"),
        "timestamp": event.get("timestamp"),
    }
    if event_type == "sql":
        summary.update({"sql": data.get("sql"), "tables": data.get("tables", [])})
    elif event_type == "rows":
        summary.update(
            {
                "columns": data.get("columns", []),
                "row_count": data.get("row_count", 0),
            }
        )
    elif event_type == "analysis":
        summary.update(
            {
                "action": data.get("action"),
                "status": data.get("status"),
                "method": data.get("method"),
            }
        )
    elif event_type == "verification":
        summary.update(
            {
                "verification_status": data.get("status"),
                "summary": str(data.get("summary", ""))[:1000],
                "check_count": len(data.get("checks", [])),
                "failed_checks": [
                    {
                        "id": check.get("id"),
                        "status": check.get("status"),
                        "message": str(check.get("message", ""))[:500],
                    }
                    for check in data.get("checks", [])
                    if check.get("status") != "pass"
                ],
                "evidence_refs": data.get("evidence_refs", []),
                "limitations": data.get("limitations", []),
            }
        )
    elif event_type == "error":
        summary["message"] = str(data.get("message", ""))[:1000]
    elif event_type == "final":
        summary.update(
            {
                "status": data.get("status"),
                "route": data.get("route"),
                "error": str(data.get("error", ""))[:1000],
            }
        )
    else:
        summary["data"] = {
            key: str(value)[:500] for key, value in data.items()
        }
    return summary


class TraceLogger:
    def __init__(self, path: Path | None = None, enabled: bool = True) -> None:
        """Initialize the instance with its required dependencies."""
        self.path = path or DEFAULT_TRACE_PATH
        self.enabled = enabled
        self._lock = threading.Lock()

    def write(
        self,
        context: TraceContext,
        *,
        events: list[dict[str, Any]],
        status: str,
        error: str = "",
    ) -> dict[str, Any]:
        """Persist one request trace using payload-reduced events."""
        record = {
            "request_id": context.request_id,
            "thread_id": context.thread_id,
            "user_id": context.user_id,
            "started_at": context.started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "status": status,
            "error": error,
            "events": [summarize_event(event) for event in events],
        }
        if not self.enabled:
            return record
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            # Tracing must never break the user-facing request.
            pass
        return record

    def for_thread(self, thread_id: str, limit: int = 50) -> list[dict[str, Any]]:
        """Read recent trace records for one thread."""
        if not self.path.exists():
            return []
        records: list[dict[str, Any]] = []
        with self._lock:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if record.get("thread_id") == thread_id:
                    records.append(record)
        return records[-limit:]
