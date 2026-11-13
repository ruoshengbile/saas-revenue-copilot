"""Fixture-backed LLM used to validate graph mechanics before connecting a model."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
GOLD_QUESTIONS = PROJECT_ROOT / "evals" / "gold_questions.yaml"


class FakeLLM:
    """Return a recorded query plan for a known Gold Question.

    This is intentionally not a language model. It lets us validate the graph,
    state transitions, table selection, SQL guard, and execution path without
    spending tokens or depending on an external provider.
    """

    def __init__(self, questions_path: Path = GOLD_QUESTIONS) -> None:
        """Initialize the instance with its required dependencies."""
        payload = yaml.safe_load(questions_path.read_text(encoding="utf-8"))
        self._by_prompt = {
            question["prompt"]: question for question in payload["questions"]
        }

    def plan(self, question: str) -> dict[str, Any] | None:
        """Generate or return a validated query plan."""
        fixture = self._by_prompt.get(question.strip())
        if fixture is None:
            return None
        return {
            "category": fixture["category"],
            "sql": fixture["expected_sql"].strip(),
        }
