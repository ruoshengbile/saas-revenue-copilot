#!/usr/bin/env python3
"""Convert main-agent graph updates into stable NDJSON stream events."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


StreamEventType = Literal[
    "route",
    "step",
    "sql",
    "rows",
    "analysis",
    "verification",
    "error",
    "final",
]


class StreamEvent(BaseModel):
    """One ordered event sent to an API or UI consumer."""

    event_id: str
    thread_id: str
    turn_id: str
    sequence: int = Field(ge=0)
    type: StreamEventType
    stage: str
    timestamp: str
    data: dict[str, Any] = Field(default_factory=dict)


class EventFactory:
    """Create monotonically sequenced events for one conversation turn."""

    def __init__(self, thread_id: str, turn_id: str | None = None) -> None:
        """Initialize the instance with its required dependencies."""
        self.thread_id = thread_id
        self.turn_id = turn_id or uuid.uuid4().hex
        self._sequence = 0

    def create(
        self,
        event_type: StreamEventType,
        stage: str,
        data: dict[str, Any] | None = None,
    ) -> StreamEvent:
        """Create the next sequenced event for the current turn."""
        sequence = self._sequence
        self._sequence += 1
        return StreamEvent(
            event_id=f"{self.thread_id}:{self.turn_id}:{sequence}",
            thread_id=self.thread_id,
            turn_id=self.turn_id,
            sequence=sequence,
            type=event_type,
            stage=stage,
            timestamp=datetime.now(timezone.utc).isoformat(),
            data=data or {},
        )


def _json_safe(value: Any) -> Any:
    """Recursively convert values into JSON-safe primitives."""
    if hasattr(value, "model_dump"):
        return _json_safe(value.model_dump(mode="json"))
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def event_to_dict(event: StreamEvent) -> dict[str, Any]:
    """Convert a stream event into a JSON-safe dictionary."""
    return _json_safe(event.model_dump(mode="json"))


def event_to_ndjson(event: StreamEvent) -> str:
    """Serialize one event as a single newline-delimited JSON record."""

    return json.dumps(event_to_dict(event), ensure_ascii=False) + "\n"


def stream_graph_events(
    graph: Any,
    *,
    question: str,
    thread_id: str = "default",
    config: dict[str, Any] | None = None,
    input_state: dict[str, Any] | None = None,
) -> Iterator[StreamEvent]:
    """Stream graph updates as ordered route/step/result/final events.

    The graph contract uses ``stream_mode="updates"`` so consumers can observe
    progress without depending on model tokens. Error state is converted into
    an error event and still followed by a final event, allowing the API stream
    to terminate with an explicit outcome.
    """

    turn_id = str((input_state or {}).get("request_id", "")).strip() or None
    events = EventFactory(thread_id, turn_id=turn_id)
    combined_state: dict[str, Any] = {}

    try:
        graph_input = {"question": question}
        if input_state:
            graph_input.update(input_state)
        for update in graph.stream(
            graph_input,
            config=config,
            stream_mode="updates",
        ):
            if not isinstance(update, dict):
                combined_state["stream_update"] = update
                continue
            for node, node_update in update.items():
                if not isinstance(node_update, dict):
                    combined_state[node] = node_update
                    continue
                combined_state.update(node_update)

                if node == "route_request":
                    yield events.create(
                        "route",
                        node,
                        {
                            "route": node_update.get("route"),
                            "reason": node_update.get("route_reason"),
                        },
                    )
                    continue

                if node == "text2sql":
                    result = node_update.get("text2sql_result", {})
                    yield events.create(
                        "step",
                        node,
                        {
                            "status": node_update.get("status"),
                            "rows": result.get("row_count", 0),
                        },
                    )
                    if result.get("sql"):
                        yield events.create(
                            "sql",
                            node,
                            {
                                "sql": result.get("sql"),
                                "tables": result.get("tables", []),
                                "planner_route": result.get("planner_route", ""),
                            },
                        )
                    if result.get("columns") is not None:
                        yield events.create(
                            "rows",
                            node,
                            {
                                "columns": result.get("columns", []),
                                "rows": result.get("rows", []),
                                "row_count": result.get("row_count", 0),
                            },
                        )
                    if node_update.get("status") == "error":
                        yield events.create(
                            "error",
                            node,
                            {"message": node_update.get("error", "Text2SQL failed")},
                        )
                    continue

                if node == "data_analysis":
                    results = node_update.get("analysis_results") or []
                    if not results and node_update.get("analysis_result"):
                        results = [node_update["analysis_result"]]
                    for index, result in enumerate(results):
                        result_status = result.get("status", "success")
                        action = result.get("action")
                        yield events.create(
                            "step",
                            node,
                            {
                                "status": result_status,
                                "action": action,
                                "index": index,
                            },
                        )
                        if result_status != "error":
                            yield events.create(
                                "analysis",
                                node,
                                result,
                            )
                        else:
                            yield events.create(
                                "error",
                                node,
                                {
                                    "action": action,
                                    "index": index,
                                    "message": result.get(
                                        "error",
                                        "Data analysis failed",
                                    ),
                                },
                            )
                    continue

                if node == "verify_result":
                    verification = node_update.get(
                        "verification_result",
                        {},
                    )
                    yield events.create(
                        "verification",
                        node,
                        {
                            "status": verification.get(
                                "status",
                                "needs_review",
                            ),
                            "summary": verification.get("summary", ""),
                            "checks": verification.get("checks", []),
                            "evidence_refs": verification.get(
                                "evidence_refs",
                                [],
                            ),
                            "limitations": verification.get(
                                "limitations",
                                [],
                            ),
                        },
                    )
                    continue

                if node == "unsupported":
                    yield events.create(
                        "step",
                        node,
                        {"status": node_update.get("status", "unsupported")},
                    )
                    if node_update.get("error"):
                        yield events.create(
                            "error",
                            node,
                            {"message": node_update["error"]},
                        )

        yield events.create(
            "final",
            "main_agent",
            {
                "status": combined_state.get("status", "success"),
                "answer": combined_state.get("answer", ""),
                "route": combined_state.get("route"),
                "error": combined_state.get("error", ""),
                "verification": combined_state.get(
                    "verification_result",
                    {},
                ),
                "analysis_actions": [
                    {
                        "index": index,
                        "action": result.get("action", ""),
                        "status": result.get("status", "success"),
                    }
                    for index, result in enumerate(
                        combined_state.get("analysis_results", [])
                    )
                ],
            },
        )
    except Exception as error:  # noqa: BLE001 - stream must end explicitly
        message = f"Streaming failed: {type(error).__name__}: {error}"
        yield events.create("error", "stream", {"message": message})
        yield events.create(
            "final",
            "main_agent",
            {
                "status": "error",
                "answer": f"ERROR: {message}",
                "route": combined_state.get("route"),
                "error": message,
            },
        )


def stream_graph_ndjson(
    graph: Any,
    *,
    question: str,
    thread_id: str = "default",
    config: dict[str, Any] | None = None,
    input_state: dict[str, Any] | None = None,
) -> Iterator[str]:
    """Yield the Graph event stream as NDJSON lines."""
    for event in stream_graph_events(
        graph,
        question=question,
        thread_id=thread_id,
        config=config,
        input_state=input_state,
    ):
        yield event_to_ndjson(event)
