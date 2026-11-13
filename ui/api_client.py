"""HTTP client for the SaaS Revenue Copilot NDJSON API."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from typing import Any

import httpx


class ApiClientError(RuntimeError):
    """Raised when the API is unavailable or returns an invalid event."""


def parse_ndjson(lines: Iterable[str | bytes]) -> Iterator[dict[str, Any]]:
    """Parse non-empty NDJSON lines and reject malformed event payloads."""

    for line_number, raw_line in enumerate(lines, start=1):
        line = (
            raw_line.decode("utf-8")
            if isinstance(raw_line, bytes)
            else raw_line
        ).strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as error:
            raise ApiClientError(
                f"Invalid NDJSON at line {line_number}: {error}"
            ) from error
        if not isinstance(payload, dict):
            raise ApiClientError(
                f"NDJSON line {line_number} must contain a JSON object"
            )
        yield payload


class SaasApiClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
        api_token: str | None = None,
    ) -> None:
        """Initialize the instance with its required dependencies."""
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.transport = transport
        self.api_token = api_token

    def _client(self) -> httpx.Client:
        """Create a short-lived HTTP client for one API operation."""
        headers = (
            {"Authorization": f"Bearer {self.api_token}"}
            if self.api_token
            else None
        )
        return httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout,
            transport=self.transport,
            headers=headers,
        )

    def health(self) -> dict[str, Any]:
        """Query the API health endpoint and decode its status."""
        try:
            with self._client() as client:
                response = client.get("/health")
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise ApiClientError(
                "API health check failed at "
                f"{self.base_url}: {error}. Start the API with "
                "`uvicorn api.app:app --port 8000`."
            ) from error

    def stream_chat(
        self,
        question: str,
        thread_id: str,
        user_id: str = "default",
    ) -> Iterator[dict[str, Any]]:
        """Stream parsed API events for one user question."""
        try:
            with self._client() as client:
                with client.stream(
                    "POST",
                    "/chat/stream",
                    json={
                        "question": question,
                        "thread_id": thread_id,
                        "user_id": user_id,
                    },
                ) as response:
                    response.raise_for_status()
                    yield from parse_ndjson(response.iter_lines())
        except httpx.HTTPError as error:
            raise ApiClientError(
                f"Streaming request failed at {self.base_url}: {error}"
            ) from error

    def history(self, thread_id: str) -> dict[str, Any]:
        """Load persisted conversation history for a thread."""
        try:
            with self._client() as client:
                response = client.get(f"/threads/{thread_id}/history")
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise ApiClientError(
                f"History request failed at {self.base_url}: {error}"
            ) from error

    def list_memories(self, user_id: str) -> list[dict[str, Any]]:
        """Fetch a user's long-term memories from the API."""
        try:
            with self._client() as client:
                response = client.get(f"/users/{user_id}/memories")
                response.raise_for_status()
                return list(response.json().get("memories", []))
        except (httpx.HTTPError, ValueError) as error:
            raise ApiClientError(
                f"Memory request failed at {self.base_url}: {error}"
            ) from error

    def add_memory(
        self,
        user_id: str,
        content: str,
        *,
        category: str = "preference",
    ) -> dict[str, Any]:
        """Create a user-scoped long-term memory through the API."""
        try:
            with self._client() as client:
                response = client.post(
                    f"/users/{user_id}/memories",
                    json={"content": content, "category": category},
                )
                response.raise_for_status()
                return dict(response.json().get("memory", {}))
        except (httpx.HTTPError, ValueError) as error:
            raise ApiClientError(
                f"Memory save failed at {self.base_url}: {error}"
            ) from error

    def delete_memory(self, user_id: str, key: str) -> None:
        """Send an API request to delete one user memory."""
        try:
            with self._client() as client:
                response = client.delete(
                    f"/users/{user_id}/memories/{key}"
                )
                response.raise_for_status()
        except httpx.HTTPError as error:
            raise ApiClientError(
                f"Memory delete failed at {self.base_url}: {error}"
            ) from error
