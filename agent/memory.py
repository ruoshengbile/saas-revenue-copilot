#!/usr/bin/env python3
"""Explicit, user-scoped long-term memory for the SaaS copilot."""

from __future__ import annotations

import re
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class MemoryConfig:
    max_items: int = 100
    max_context_items: int = 5
    max_item_chars: int = 1000
    max_context_chars: int = 1500


@dataclass(frozen=True)
class MemoryItem:
    key: str
    text: str
    category: str
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, str]:
        """Convert the structured value into a JSON-friendly dictionary."""
        return {
            "key": self.key,
            "text": self.text,
            "category": self.category,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def _tokens(text: str) -> set[str]:
    """Tokenize text for lexical long-term memory matching."""
    return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", text.lower()))


_QUERY_STOP_WORDS = {
    "a",
    "an",
    "are",
    "by",
    "for",
    "is",
    "me",
    "of",
    "please",
    "show",
    "the",
    "to",
    "what",
}


class SqliteMemoryStore:
    """Thin deterministic wrapper around a LangGraph SqliteStore."""

    def __init__(self, store: Any, config: MemoryConfig | None = None) -> None:
        """Initialize the instance with its required dependencies."""
        self.store = store
        self.config = config or MemoryConfig()
        self._lock = threading.RLock()

    @staticmethod
    def _namespace(user_id: str) -> tuple[str, str]:
        """Return the user-scoped long-term memory namespace."""
        return ("memories", user_id)

    def _list(self, user_id: str) -> list[MemoryItem]:
        """Read and sort all memory records for a user."""
        items = self.store.search(
            self._namespace(user_id),
            limit=self.config.max_items,
        )
        memories = []
        for item in items:
            value = item.value or {}
            memories.append(
                MemoryItem(
                    key=item.key,
                    text=str(value.get("text", "")),
                    category=str(value.get("category", "fact")),
                    created_at=str(value.get("created_at", "")),
                    updated_at=str(value.get("updated_at", "")),
                )
            )
        return sorted(memories, key=lambda item: item.updated_at, reverse=True)

    def list(self, user_id: str) -> list[MemoryItem]:
        """List all memory records for a user."""
        with self._lock:
            return self._list(user_id)

    def remember(
        self,
        user_id: str,
        content: str,
        *,
        category: str = "preference",
        key: str | None = None,
    ) -> MemoryItem:
        """Persist a deduplicated user preference or fact."""
        text = " ".join(content.split()).strip()
        if not text:
            raise ValueError("memory content must not be empty")
        if len(text) > self.config.max_item_chars:
            raise ValueError(
                f"memory content exceeds {self.config.max_item_chars} characters"
            )
        normalized_category = " ".join(category.split()).strip() or "preference"
        if len(normalized_category) > 40:
            raise ValueError("memory category is too long")

        with self._lock:
            existing = next(
                (
                    item
                    for item in self._list(user_id)
                    if item.text.casefold() == text.casefold()
                    and item.category.casefold() == normalized_category.casefold()
                ),
                None,
            )
            if existing is not None:
                return existing

            now = datetime.now(timezone.utc).isoformat()
            memory_key = key or f"memory-{uuid.uuid4().hex}"
            existing_keys = {item.key for item in self._list(user_id)}
            if memory_key in existing_keys:
                raise ValueError(f"memory key already exists: {memory_key}")
            self.store.put(
                self._namespace(user_id),
                memory_key,
                {
                    "text": text,
                    "category": normalized_category,
                    "created_at": now,
                    "updated_at": now,
                },
                index=False,
            )
            return MemoryItem(
                key=memory_key,
                text=text,
                category=normalized_category,
                created_at=now,
                updated_at=now,
            )

    def delete(self, user_id: str, key: str) -> bool:
        """Delete one user-scoped memory record by key."""
        with self._lock:
            existing = {item.key for item in self._list(user_id)}
            if key not in existing:
                return False
            self.store.delete(self._namespace(user_id), key)
            return True

    def relevant(self, user_id: str, question: str) -> list[MemoryItem]:
        """Rank user memories by lexical relevance to the question."""
        query_tokens = _tokens(question) - _QUERY_STOP_WORDS
        with self._lock:
            memories = self._list(user_id)
        if not query_tokens:
            return memories[: self.config.max_context_items]

        scored: list[tuple[float, MemoryItem]] = []
        lowered_question = question.casefold()
        for memory in memories:
            lowered_text = memory.text.casefold()
            overlap = len(query_tokens & _tokens(memory.text))
            exact = 3 if lowered_text in lowered_question else 0
            score = overlap * 2 + exact
            if score > 0:
                scored.append((score, memory))
        scored.sort(key=lambda pair: (pair[0], pair[1].updated_at), reverse=True)
        selected = [memory for _, memory in scored]
        if not selected:
            selected = memories
        return selected[: self.config.max_context_items]

    def context_for(self, user_id: str, question: str) -> str:
        """Render the bounded memory context for a question."""
        selected = self.relevant(user_id, question)
        if not selected:
            return ""
        lines = ["Long-term user memory:"]
        for memory in selected:
            lines.append(f"- [{memory.category}] {memory.text}")
        rendered = "\n".join(lines)
        if len(rendered) <= self.config.max_context_chars:
            return rendered
        return rendered[: self.config.max_context_chars - 1] + "…"
