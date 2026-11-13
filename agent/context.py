#!/usr/bin/env python3
"""Bounded conversation context for follow-up questions.

The checkpoint retains the full turn history. Before routing a new question,
this module derives a compact deterministic summary plus the most recent turns,
so planner context stays bounded without discarding audit history.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ContextConfig:
    enabled: bool = True
    max_context_tokens: int = 3000
    keep_recent_turns: int = 4
    summary_max_chars: int = 5000
    turn_excerpt_chars: int = 500

    @property
    def max_context_chars(self) -> int:
        """Return the configured character budget for context."""
        return max(self.max_context_tokens * 4, 1)


@dataclass(frozen=True)
class ContextSnapshot:
    summary: str
    recent_turns: list[dict[str, Any]]
    omitted_turn_count: int
    estimated_tokens: int
    compacted: bool
    rendered: str

    def to_dict(self) -> dict[str, Any]:
        """Convert the structured value into a JSON-friendly dictionary."""
        return {
            "summary": self.summary,
            "recent_turns": self.recent_turns,
            "omitted_turn_count": self.omitted_turn_count,
            "estimated_tokens": self.estimated_tokens,
            "compacted": self.compacted,
            "rendered": self.rendered,
        }


class ConversationContextManager:
    def __init__(self, config: ContextConfig | None = None) -> None:
        """Initialize the instance with its required dependencies."""
        self.config = config or ContextConfig()

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """Use the same coarse 4-character estimate as the reference MVP."""

        return math.ceil(len(text) / 4)

    def _excerpt(self, value: Any, limit: int | None = None) -> str:
        """Shorten a field while preserving a readable preview."""
        text = " ".join(str(value or "").split())
        max_chars = limit or self.config.turn_excerpt_chars
        return text if len(text) <= max_chars else text[: max_chars - 1] + "…"

    def _compact_turn(self, turn: dict[str, Any]) -> dict[str, Any]:
        """Reduce a conversation turn to bounded context fields."""
        return {
            "question": self._excerpt(turn.get("question")),
            "route": self._excerpt(turn.get("route"), 80),
            "status": self._excerpt(turn.get("status"), 80),
            "answer": self._excerpt(turn.get("answer")),
            "analysis_actions": [
                {
                    "action": self._excerpt(action.get("action"), 80),
                    "status": self._excerpt(action.get("status"), 80),
                    "request": action.get("request", {}),
                }
                for action in turn.get("analysis_actions", [])
                if isinstance(action, dict)
            ],
        }

    def _summarize_turns(self, turns: list[dict[str, Any]]) -> str:
        """Build a deterministic summary for historical turns."""
        if not turns:
            return ""
        lines = []
        for turn in turns:
            question = self._excerpt(turn.get("question"), 180)
            route = turn.get("route", "unknown")
            status = turn.get("status", "unknown")
            answer = self._excerpt(turn.get("answer"), 220)
            actions = ", ".join(
                f"{action.get('action', '')}:{action.get('status', '')}"
                for action in turn.get("analysis_actions", [])
                if isinstance(action, dict)
            )
            action_text = f" | actions={actions}" if actions else ""
            lines.append(
                f"- Q: {question} | route={route} | status={status}"
                f"{action_text} | A: {answer}"
            )
        summary = "\n".join(lines)
        if len(summary) > self.config.summary_max_chars:
            summary = (
                "... earlier turns omitted ...\n"
                + summary[-self.config.summary_max_chars :]
            )
        return summary

    def build(self, history: list[dict[str, Any]]) -> ContextSnapshot:
        """Build a bounded context snapshot from conversation history."""
        keep = max(self.config.keep_recent_turns, 0)
        if not history or not self.config.enabled:
            recent = [
                self._compact_turn(turn)
                for turn in history[-keep:] if keep
            ]
            rendered = self._render("", recent)
            rendered = self._truncate(rendered)
            return ContextSnapshot(
                summary="",
                recent_turns=recent,
                omitted_turn_count=max(len(history) - len(recent), 0),
                estimated_tokens=self.estimate_tokens(rendered),
                compacted=len(history) > len(recent),
                rendered=rendered,
            )

        historical = history[:-keep] if keep else history
        recent_source = history[-keep:] if keep else []
        summary = self._summarize_turns(historical)
        recent = [self._compact_turn(turn) for turn in recent_source]
        rendered = self._truncate(self._render(summary, recent))
        return ContextSnapshot(
            summary=summary,
            recent_turns=recent,
            omitted_turn_count=len(historical),
            estimated_tokens=self.estimate_tokens(rendered),
            compacted=bool(historical),
            rendered=rendered,
        )

    def _truncate(self, rendered: str) -> str:
        """Enforce the configured context character limit."""
        if len(rendered) <= self.config.max_context_chars:
            return rendered
        prefix = "... context truncated ...\n"
        return prefix + rendered[-(self.config.max_context_chars - len(prefix)) :]

    def attach_memory(self, question: str, memory: str) -> str:
        """Attach bounded long-term memory before the current question."""

        memory = memory.strip()
        if not memory:
            return question
        prefix = f"{memory}\n\nCurrent question:\n"
        available = self.config.max_context_chars - len(prefix)
        if available <= 0:
            return question[-self.config.max_context_chars :]
        return prefix + question[-available:]

    @staticmethod
    def _render(summary: str, recent: list[dict[str, Any]]) -> str:
        """Render summary and recent turns into planner context text."""
        lines: list[str] = []
        if summary:
            lines.append("Earlier conversation summary:")
            lines.append(summary)
        if recent:
            lines.append("Recent turns:")
            for turn in recent:
                actions = ", ".join(
                    f"{action.get('action', '')}:{action.get('status', '')}"
                    for action in turn.get("analysis_actions", [])
                    if isinstance(action, dict)
                )
                action_text = f" | actions={actions}" if actions else ""
                lines.append(
                    "- Q: "
                    f"{turn.get('question', '')} | route={turn.get('route', '')} "
                    f"| status={turn.get('status', '')}{action_text} | A: "
                    f"{turn.get('answer', '')}"
                )
        return "\n".join(lines)
