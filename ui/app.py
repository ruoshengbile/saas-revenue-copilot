#!/usr/bin/env python3
"""Streamlit evidence UI for the SaaS Revenue Copilot API."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from typing import Any

import streamlit as st

# ``streamlit run ui/app.py`` puts ``ui/`` rather than the project root on
# sys.path. Add the root explicitly so the package imports are deterministic.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ui.api_client import ApiClientError, SaasApiClient
from ui.charts import figures_from_events


st.set_page_config(
    page_title="SaaS Revenue Copilot",
    page_icon="📊",
    layout="wide",
)


def _new_thread_id() -> str:
    """Generate a unique conversation thread identifier."""
    return f"thread-{uuid.uuid4().hex}"


def _ensure_state() -> None:
    """Initialize Streamlit session defaults."""
    defaults: dict[str, Any] = {
        "thread_id": _new_thread_id(),
        "loaded_thread": None,
        "messages": [],
        "api_url": os.getenv("SAAS_API_URL", "http://127.0.0.1:8000"),
        "api_token": os.getenv("SAAS_API_TOKEN", ""),
        "user_id": os.getenv("SAAS_USER_ID", "default"),
        "memory_items": [],
        "memory_loaded": False,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _event_summary(event: dict[str, Any]) -> str:
    """Describe one stream event for the UI."""
    event_type = event.get("type", "unknown")
    stage = event.get("stage", "")
    if event_type == "route":
        return f"Route: {event.get('data', {}).get('route')}"
    if event_type == "step":
        return f"Step: {stage} ({event.get('data', {}).get('status', '')})"
    if event_type == "sql":
        return "Generated SQL"
    if event_type == "rows":
        return f"Rows: {event.get('data', {}).get('row_count', 0)}"
    if event_type == "analysis":
        return f"Analysis: {event.get('data', {}).get('action', '')}"
    if event_type == "verification":
        return (
            "Verification: "
            f"{event.get('data', {}).get('status', 'unknown')}"
        )
    if event_type == "error":
        return f"Error: {event.get('data', {}).get('message', '')}"
    if event_type == "final":
        return "Completed"
    return f"{event_type}: {stage}"


def _render_events(
    events: list[dict[str, Any]],
    *,
    key_prefix: str,
) -> None:
    """Render agent evidence and its best available chart."""
    if not events:
        return
    with st.expander("Agent evidence", expanded=False):
        for event in events:
            if event.get("type") == "sql":
                st.code(event.get("data", {}).get("sql", ""), language="sql")
            elif event.get("type") == "rows":
                columns = event.get("data", {}).get("columns", [])
                rows = event.get("data", {}).get("rows", [])
                if columns:
                    st.dataframe(
                        [dict(zip(columns, row)) for row in rows],
                        width="stretch",
                    )
            elif event.get("type") == "error":
                st.error(event.get("data", {}).get("message", "Unknown error"))
            elif event.get("type") == "verification":
                data = event.get("data", {})
                st.markdown(
                    "**Verification:** "
                    f"`{data.get('status', 'unknown')}` — "
                    f"{data.get('summary', '')}"
                )
                for check in data.get("checks", []):
                    st.caption(
                        f"{check.get('status', 'unknown')} · "
                        f"{check.get('message', check.get('id', ''))}"
                    )
                for limitation in data.get("limitations", []):
                    st.caption(f"Limitation: {limitation}")
            else:
                st.markdown(f"- {_event_summary(event)}")

    for index, figure in enumerate(figures_from_events(events)):
        st.plotly_chart(
            figure,
            width="stretch",
            key=f"{key_prefix}-plot-{index}",
        )


def _render_message(message: dict[str, Any], key_prefix: str) -> None:
    """Render one user or assistant chat message."""
    role = message["role"]
    with st.chat_message(role):
        st.markdown(message.get("content", ""))
        _render_events(
            message.get("events", []),
            key_prefix=key_prefix,
        )


def _restore_history(client: SaasApiClient, thread_id: str) -> None:
    """Load and convert persisted thread history into chat messages."""
    try:
        payload = client.history(thread_id)
    except ApiClientError as error:
        st.warning(
            f"{error}\n\nStart the API in another terminal or run "
            "`powershell -ExecutionPolicy Bypass -File scripts\\run_dev.ps1`."
        )
        return
    messages: list[dict[str, Any]] = []
    for turn in payload.get("history", []):
        messages.append({"role": "user", "content": turn.get("question", "")})
        messages.append(
            {
                "role": "assistant",
                "content": turn.get("answer", ""),
                "events": [],
            }
        )
    st.session_state.messages = messages


_ensure_state()
sidebar = st.sidebar
sidebar.title("Copilot settings")
st.session_state.api_url = sidebar.text_input(
    "API URL",
    value=st.session_state.api_url,
)
st.session_state.thread_id = sidebar.text_input(
    "Thread ID",
    value=st.session_state.thread_id,
)
st.session_state.api_token = sidebar.text_input(
    "API token",
    value=st.session_state.api_token,
    type="password",
    help="Optional when SAAS_AUTH_ENABLED=false.",
)
new_user_id = sidebar.text_input(
    "User ID",
    value=st.session_state.user_id,
)
if new_user_id != st.session_state.user_id:
    st.session_state.user_id = new_user_id
    st.session_state.memory_items = []
    st.session_state.memory_loaded = False

if sidebar.button("New thread", width="stretch"):
    st.session_state.thread_id = _new_thread_id()
    st.session_state.loaded_thread = None
    st.session_state.messages = []
    st.rerun()

client = SaasApiClient(
    st.session_state.api_url,
    api_token=st.session_state.api_token or None,
)

if sidebar.button("Reload history", width="stretch"):
    _restore_history(client, st.session_state.thread_id)
    st.session_state.loaded_thread = st.session_state.thread_id

if sidebar.button("Check API", width="stretch"):
    try:
        health = client.health()
        sidebar.success(f"API {health.get('status', 'unknown')}")
    except ApiClientError as error:
        sidebar.error(
            f"{error}\n\nRun scripts\\run_dev.ps1 to start both services."
        )

with sidebar.expander("Long-term memory", expanded=False):
    memory_content = st.text_input(
        "Preference or fact",
        placeholder="Example: Default to APAC unless another region is named.",
        key="memory_content",
    )
    memory_category = st.selectbox(
        "Category",
        ["preference", "fact", "constraint"],
        key="memory_category",
    )
    if st.button("Save memory", width="stretch"):
        try:
            client.add_memory(
                st.session_state.user_id,
                memory_content,
                category=memory_category,
            )
            st.session_state.memory_items = client.list_memories(
                st.session_state.user_id
            )
            st.session_state.memory_loaded = True
            st.success("Memory saved.")
        except ApiClientError as error:
            st.error(str(error))

    if st.button("Load memories", width="stretch"):
        try:
            st.session_state.memory_items = client.list_memories(
                st.session_state.user_id
            )
            st.session_state.memory_loaded = True
        except ApiClientError as error:
            st.error(str(error))

    if st.session_state.memory_loaded:
        if not st.session_state.memory_items:
            st.caption("No long-term memories for this user.")
        for memory in st.session_state.memory_items:
            st.caption(
                f"[{memory.get('category')}] {memory.get('text')}"
            )
        memory_key = st.text_input("Memory key to delete", key="memory_key")
        if st.button("Delete memory", width="stretch"):
            try:
                client.delete_memory(
                    st.session_state.user_id,
                    memory_key,
                )
                st.session_state.memory_items = client.list_memories(
                    st.session_state.user_id
                )
                st.success("Memory deleted.")
            except ApiClientError as error:
                st.error(str(error))

if st.session_state.loaded_thread != st.session_state.thread_id:
    _restore_history(client, st.session_state.thread_id)
    st.session_state.loaded_thread = st.session_state.thread_id

st.title("📊 SaaS Revenue Copilot")
st.caption(
    "Text2SQL, MRR forecasting, churn anomaly detection and MRR attribution "
    "with traceable agent evidence."
)

for message_index, stored_message in enumerate(st.session_state.messages):
    _render_message(stored_message, f"stored-message-{message_index}")

prompt = st.chat_input("Ask about MRR, churn or revenue drivers...")
if prompt:
    user_message = {"role": "user", "content": prompt}
    st.session_state.messages.append(user_message)
    with st.chat_message("user"):
        st.markdown(prompt)

    events: list[dict[str, Any]] = []
    with st.chat_message("assistant"):
        status = st.empty()
        status.info("Running agent...")
        try:
            for event in client.stream_chat(
                prompt,
                st.session_state.thread_id,
                st.session_state.user_id,
            ):
                events.append(event)
                status.info(_event_summary(event))
                if event.get("type") == "error":
                    st.error(event.get("data", {}).get("message", "Agent error"))
        except ApiClientError as error:
            events.append(
                {
                    "type": "error",
                    "stage": "ui_client",
                    "data": {"message": str(error)},
                }
            )
            st.error(str(error))

        final_event = next(
            (event for event in reversed(events) if event.get("type") == "final"),
            None,
        )
        final_data = final_event.get("data", {}) if final_event else {}
        final = final_data.get("answer", "")
        if final_data.get("status") == "error" or not final:
            status.error("Agent request failed")
        else:
            status.success("Completed")
        if final:
            st.markdown(final)
        turn_id = (
            final_event.get("turn_id", "")
            if final_event
            else f"{st.session_state.thread_id}-{len(st.session_state.messages)}"
        )
        _render_events(events, key_prefix=f"live-turn-{turn_id}")

    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": final or "No final answer received.",
            "events": events,
        }
    )
