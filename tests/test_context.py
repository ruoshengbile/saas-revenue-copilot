from __future__ import annotations

import unittest

from agent.context import ContextConfig, ConversationContextManager


def _turn(index: int) -> dict:
    return {
        "question": f"Question {index}: analyze MRR " + "x" * 400,
        "route": "text2sql",
        "status": "success",
        "answer": f"Answer {index}: " + "y" * 1200,
    }


class ConversationContextTest(unittest.TestCase):
    def test_stays_under_configured_context_budget(self) -> None:
        manager = ConversationContextManager(
            ContextConfig(
                max_context_tokens=250,
                keep_recent_turns=3,
                summary_max_chars=1000,
                turn_excerpt_chars=300,
            )
        )
        snapshot = manager.build([_turn(index) for index in range(20)])

        self.assertTrue(snapshot.compacted)
        self.assertEqual(snapshot.omitted_turn_count, 17)
        self.assertEqual(len(snapshot.recent_turns), 3)
        self.assertLessEqual(snapshot.estimated_tokens, 250)
        self.assertLessEqual(len(snapshot.rendered), 1000)

    def test_short_history_is_not_summarized(self) -> None:
        manager = ConversationContextManager(
            ContextConfig(keep_recent_turns=4)
        )
        snapshot = manager.build([_turn(1), _turn(2)])

        self.assertFalse(snapshot.compacted)
        self.assertEqual(snapshot.omitted_turn_count, 0)
        self.assertEqual(len(snapshot.recent_turns), 2)

    def test_empty_history_has_empty_context(self) -> None:
        snapshot = ConversationContextManager().build([])

        self.assertEqual(snapshot.rendered, "")
        self.assertEqual(snapshot.estimated_tokens, 0)
        self.assertFalse(snapshot.compacted)

    def test_recent_turn_exposes_analysis_action_statuses(self) -> None:
        turn = _turn(1)
        turn["analysis_actions"] = [
            {
                "action": "forecast",
                "status": "success",
                "request": {"action": "forecast"},
            },
            {
                "action": "attribution",
                "status": "error",
                "request": {"action": "attribution"},
            },
        ]

        snapshot = ConversationContextManager().build([turn])

        self.assertEqual(
            snapshot.recent_turns[0]["analysis_actions"][1]["status"],
            "error",
        )
        self.assertIn("forecast:success", snapshot.rendered)
        self.assertIn("attribution:error", snapshot.rendered)


if __name__ == "__main__":
    unittest.main()
