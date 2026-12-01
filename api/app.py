#!/usr/bin/env python3
"""Streaming FastAPI application with SQLite-backed conversation recovery."""

from __future__ import annotations

import json
import os
import re
import threading
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import Response, StreamingResponse
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.sqlite import SqliteStore
from pydantic import BaseModel, Field

from agent.analysis.data_analysis import analysis_cache_stats, data_analysis_tool
from agent.auth import AuthError, AuthManager, AuthUser
from agent.data_sources import load_data_source_registry
from agent.main_agent import _build_text2sql_factory, build_agent_graph
from agent.memory import MemoryConfig, SqliteMemoryStore
from agent.pgvector_memory import PgVectorMemoryStore
from agent.rate_limit import UserRateLimiter
from agent.streaming import stream_graph_ndjson
from agent.tracing import TraceContext, TraceLogger


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CHECKPOINT_DB = Path(
    os.getenv(
        "SAAS_CHECKPOINT_DB",
        str(PROJECT_ROOT / "data" / "checkpoints.sqlite"),
    )
)
DEFAULT_MEMORY_DB = Path(
    os.getenv(
        "SAAS_MEMORY_DB",
        str(PROJECT_ROOT / "data" / "memories.sqlite"),
    )
)
DEFAULT_TRACE_PATH = Path(
    os.getenv(
        "SAAS_TRACE_PATH",
        str(PROJECT_ROOT / "data" / "observability" / "traces.jsonl"),
    )
)
THREAD_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    user_id: str = Field(
        default="default",
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$",
    )
    thread_id: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$",
    )


class MemoryCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=1000)
    category: str = Field(default="preference", min_length=1, max_length=40)


class ThreadLockRegistry:
    """Serialize writes to the same checkpoint thread."""

    def __init__(self) -> None:
        """Initialize the instance with its required dependencies."""
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}

    def get(self, thread_id: str) -> threading.Lock:
        """Return the per-thread lock, creating it on first use."""
        with self._guard:
            return self._locks.setdefault(thread_id, threading.Lock())


@dataclass
class Runtime:
    graph: Any
    thread_locks: ThreadLockRegistry
    memory: SqliteMemoryStore
    trace_logger: TraceLogger
    auth: AuthManager
    rate_limiter: UserRateLimiter


def _thread_config(thread_id: str) -> dict[str, Any]:
    """Build the LangGraph thread configuration."""
    return {"configurable": {"thread_id": thread_id}}


def _validate_thread_id(thread_id: str) -> str:
    """Reject unsafe or malformed thread identifiers."""
    if not THREAD_ID_RE.fullmatch(thread_id):
        raise HTTPException(status_code=422, detail="invalid thread_id")
    return thread_id


def _validate_user_id(user_id: str) -> str:
    """Reject unsafe or malformed user identifiers."""
    if not THREAD_ID_RE.fullmatch(user_id):
        raise HTTPException(status_code=422, detail="invalid user_id")
    return user_id


def create_app(
    *,
    checkpoint_path: Path | str | None = None,
    memory_path: Path | str | None = None,
    trace_path: Path | str | None = None,
    memory_config: MemoryConfig | None = None,
    text2sql_graph: Any | None = None,
    text2sql_factory: Any | None = None,
    analysis_tool: Any = data_analysis_tool,
    auth_manager: AuthManager | None = None,
    rate_limiter: UserRateLimiter | None = None,
) -> FastAPI:
    """Create an app suitable for production or isolated API tests."""

    checkpoint_db = Path(checkpoint_path or DEFAULT_CHECKPOINT_DB)
    auth = auth_manager or AuthManager.from_env()
    limiter = rate_limiter or UserRateLimiter(
        capacity=float(os.getenv("SAAS_RATE_LIMIT_CAPACITY", "20")),
        refill_per_second=float(
            os.getenv("SAAS_RATE_LIMIT_REFILL_PER_SECOND", "1")
        ),
    )
    memory_db = Path(
        memory_path
        or (
            checkpoint_db.with_name("memories.sqlite")
            if checkpoint_path is not None
            else DEFAULT_MEMORY_DB
        )
    )
    trace_db = Path(
        trace_path
        or (
            checkpoint_db.with_name("traces.jsonl")
            if checkpoint_path is not None
            else DEFAULT_TRACE_PATH
        )
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Open persistent stores and build the API runtime for its lifetime."""
        checkpoint_db.parent.mkdir(parents=True, exist_ok=True)
        memory_db.parent.mkdir(parents=True, exist_ok=True)
        with SqliteSaver.from_conn_string(str(checkpoint_db)) as saver:
            with SqliteStore.from_conn_string(str(memory_db)) as memory_store:
                graph = build_agent_graph(
                    text2sql_graph=text2sql_graph,
                    text2sql_factory=(
                        text2sql_factory
                        if text2sql_factory is not None
                        else _build_text2sql_factory(False)
                    ),
                    analysis_tool=analysis_tool,
                    checkpointer=saver,
                )
                app.state.runtime = Runtime(
                    graph=graph,
                    thread_locks=ThreadLockRegistry(),
                    memory=SqliteMemoryStore(memory_store, memory_config),
                    trace_logger=TraceLogger(trace_db),
                    auth=auth,
                    rate_limiter=limiter,
                )
                yield
                app.state.runtime = None

    application = FastAPI(
        title="SaaS Revenue Copilot",
        version="0.1.1",
        lifespan=lifespan,
    )

    def get_runtime() -> Runtime:
        """Return the initialized API runtime or a service error."""
        runtime = getattr(application.state, "runtime", None)
        if runtime is None:
            raise HTTPException(status_code=503, detail="agent runtime unavailable")
        return runtime

    def authenticate(
        authorization: str | None,
        *,
        fallback_user_id: str | None = None,
    ) -> AuthUser:
        """Resolve the request identity and translate auth failures to HTTP."""

        try:
            return auth.authenticate(
                authorization,
                fallback_user_id=fallback_user_id,
            )
        except AuthError as error:
            raise HTTPException(
                status_code=error.status_code,
                detail=str(error),
            ) from error

    def require_thread_owner(runtime: Runtime, thread_id: str, user: AuthUser) -> None:
        """Reject access to another user's checkpoint thread."""

        if not auth.enabled or user.policy.is_admin:
            return
        snapshot = runtime.graph.get_state(_thread_config(thread_id))
        values = getattr(snapshot, "values", None) or {}
        owner = str(values.get("user_id", ""))
        if owner and owner != user.user_id:
            raise HTTPException(status_code=403, detail="thread access denied")

    def enforce_rate_limit(runtime: Runtime, user: AuthUser) -> None:
        """Reject requests that exceed the authenticated user's token bucket."""

        if not runtime.rate_limiter.allow(user.user_id):
            raise HTTPException(
                status_code=429,
                detail="rate limit exceeded",
                headers={"Retry-After": "1"},
            )

    @application.get("/health")
    def health() -> dict[str, Any]:
        """Report API, Checkpoint and memory availability."""
        get_runtime()
        return {
            "status": "ok",
            "checkpointer": "sqlite",
            "memory": "sqlite",
            "auth_enabled": auth.enabled,
            "version": application.version,
        }

    @application.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        """Describe the API, docs and UI entry points."""
        get_runtime()
        return {
            "service": "SaaS Revenue Copilot API",
            "status": "running",
            "docs": "/docs",
            "ui": os.getenv("SAAS_UI_URL", "http://127.0.0.1:8501"),
            "stream": "POST /chat/stream",
            "history": "GET /threads/{thread_id}/history",
            "memories": "GET/POST /users/{user_id}/memories",
            "data_sources": "GET /data-sources",
            "traces": "GET /observability/traces/{thread_id}",
        }

    @application.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        """Return an empty favicon response."""
        return Response(status_code=204)

    @application.get("/data-sources")
    def list_data_sources(
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """List configured sources visible to the current user."""
        get_runtime()
        user = authenticate(authorization)
        registry = load_data_source_registry()
        sources = registry.list()
        if user.policy.allowed_sources is not None:
            sources = [
                source
                for source in sources
                if source["id"] in user.policy.allowed_sources
            ]
        return {"sources": sources}

    @application.get("/data-sources/{source_id}/inventory")
    def source_inventory(
        source_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """List allowlisted tables for one source after policy authorization."""
        get_runtime()
        user = authenticate(authorization)
        if (
            user.policy.allowed_sources is not None
            and source_id not in user.policy.allowed_sources
        ):
            raise HTTPException(status_code=403, detail="data source access denied")
        try:
            tables = load_data_source_registry().inventory(source_id)
        except (FileNotFoundError, PermissionError, ValueError) as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return {"source_id": source_id, "tables": tables}

    @application.get("/users/{user_id}/memories")
    def list_memories(
        user_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """List long-term memories for a user."""
        runtime = get_runtime()
        normalized = _validate_user_id(user_id)
        user = authenticate(authorization, fallback_user_id=normalized)
        try:
            auth.require_user(user, normalized)
        except AuthError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        if not user.policy.can_manage_memory:
            raise HTTPException(status_code=403, detail="memory access denied")
        memories = runtime.memory.list(normalized)
        return {
            "user_id": normalized,
            "memories": [memory.to_dict() for memory in memories],
        }

    @application.post("/users/{user_id}/memories")
    def create_memory(
        user_id: str,
        req: MemoryCreateRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """Validate and persist a user memory."""
        runtime = get_runtime()
        normalized = _validate_user_id(user_id)
        user = authenticate(authorization, fallback_user_id=normalized)
        try:
            auth.require_user(user, normalized)
        except AuthError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        if not user.policy.can_manage_memory:
            raise HTTPException(status_code=403, detail="memory access denied")
        try:
            memory = runtime.memory.remember(
                normalized,
                req.content,
                category=req.category,
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return {"user_id": normalized, "memory": memory.to_dict()}

    @application.delete("/users/{user_id}/memories/{key}")
    def delete_memory(
        user_id: str,
        key: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """Delete a user memory and report a missing key."""
        runtime = get_runtime()
        normalized = _validate_user_id(user_id)
        user = authenticate(authorization, fallback_user_id=normalized)
        try:
            auth.require_user(user, normalized)
        except AuthError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        if not user.policy.can_manage_memory:
            raise HTTPException(status_code=403, detail="memory access denied")
        if not runtime.memory.delete(normalized, key):
            raise HTTPException(status_code=404, detail="memory not found")
        return {"user_id": normalized, "deleted": key}

    @application.post("/chat/stream")
    def chat_stream(
        req: ChatRequest,
        authorization: str | None = Header(default=None),
    ):
        """Run one question and stream ordered NDJSON events."""
        runtime = get_runtime()
        user = authenticate(authorization, fallback_user_id=req.user_id)
        user_id = _validate_user_id(user.user_id)
        try:
            auth.require_user(user, req.user_id)
        except AuthError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        enforce_rate_limit(runtime, user)
        thread_id = _validate_thread_id(
            req.thread_id or f"thread-{uuid.uuid4().hex}"
        )
        config = _thread_config(thread_id)
        lock = runtime.thread_locks.get(thread_id)
        require_thread_owner(runtime, thread_id, user)
        memory_context = runtime.memory.context_for(user_id, req.question)
        request_id = uuid.uuid4().hex
        trace_context = TraceContext.create(
            request_id=request_id,
            thread_id=thread_id,
            user_id=user_id,
        )

        def event_generator():
            """Yield NDJSON while recording a request-level trace."""
            events: list[dict[str, Any]] = []
            final_status = "error"
            final_error = ""
            with lock:
                try:
                    for line in stream_graph_ndjson(
                        runtime.graph,
                        question=req.question,
                        thread_id=thread_id,
                        config=config,
                        input_state={
                            "request_id": request_id,
                            "thread_id": thread_id,
                            "user_id": user_id,
                            "long_term_memory": memory_context,
                            "access_policy": user.policy.to_dict(),
                        },
                    ):
                        payload = json.loads(line)
                        events.append(payload)
                        if payload.get("type") == "final":
                            data = payload.get("data", {})
                            final_status = str(data.get("status", "error"))
                            final_error = str(data.get("error", ""))
                        yield line
                finally:
                    runtime.trace_logger.write(
                        trace_context,
                        events=events,
                        status=final_status,
                        error=final_error,
                    )

        return StreamingResponse(
            event_generator(),
            media_type="application/x-ndjson",
            headers={
                "X-Thread-Id": thread_id,
                "X-Request-ID": request_id,
            },
        )

    @application.get("/observability/traces/{thread_id}")
    def thread_traces(
        thread_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """Read recent request traces for a conversation thread."""
        runtime = get_runtime()
        _validate_thread_id(thread_id)
        user = authenticate(authorization)
        require_thread_owner(runtime, thread_id, user)
        traces = runtime.trace_logger.for_thread(thread_id)
        return {"thread_id": thread_id, "count": len(traces), "traces": traces}

    @application.get("/metrics/runtime")
    def runtime_metrics(
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """Return non-secret runtime cache, auth and storage metrics."""

        authenticate(authorization)
        pgvector_store = PgVectorMemoryStore.from_env()
        return {
            "auth_enabled": auth.enabled,
            "analysis_cache": analysis_cache_stats(),
            "rate_limit": {
                "capacity": limiter.capacity,
                "refill_per_second": limiter.refill_per_second,
            },
            "storage": {
                "checkpoint": "sqlite",
                "memory": "sqlite",
            },
            "pgvector": {
                "configured": pgvector_store is not None,
                "dimensions": (
                    pgvector_store.config.embedding_dimensions
                    if pgvector_store
                    else None
                ),
            },
        }

    @application.get("/threads/{thread_id}/history")
    def thread_history(
        thread_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """Load checkpoint history and context metadata for a thread."""
        runtime = get_runtime()
        _validate_thread_id(thread_id)
        user = authenticate(authorization)
        require_thread_owner(runtime, thread_id, user)
        config = _thread_config(thread_id)
        lock = runtime.thread_locks.get(thread_id)
        with lock:
            snapshot = runtime.graph.get_state(config)
        values = getattr(snapshot, "values", None) or {}
        history = list(values.get("history", []))
        conversation_context = values.get("conversation_context", {})
        return {
            "thread_id": thread_id,
            "exists": bool(values),
            "history": history,
            "context": {
                "compacted": bool(conversation_context.get("compacted")),
                "estimated_tokens": conversation_context.get(
                    "estimated_tokens",
                    0,
                ),
                "omitted_turn_count": conversation_context.get(
                    "omitted_turn_count",
                    0,
                ),
                "recent_turn_count": len(
                    conversation_context.get("recent_turns", [])
                ),
            },
        }

    return application


app = create_app()
