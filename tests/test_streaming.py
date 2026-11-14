from __future__ import annotations

import json
import unittest

from agent.analysis.data_analysis import data_analysis_tool
from agent.fake_llm import FakeLLM
from agent.main_agent import build_agent_graph
from agent.minimal_text2sql import build_graph as build_text2sql_graph
from agent.streaming import stream_graph_events, stream_graph_ndjson


class MainAgentStreamingTest(unittest.TestCase):
    def test_analysis_stream_has_stable_order(self) -> None:
        graph = build_agent_graph()
        events = list(
            stream_graph_events(
                graph,
                question="Forecast MRR for the next 3 months",
                thread_id="thread-analysis",
            )
        )

        self.assertEqual(
            [event.type for event in events],
            ["route", "step", "analysis", "verification", "final"],
        )
        self.assertEqual([event.sequence for event in events], [0, 1, 2, 3, 4])
        self.assertTrue(all(event.thread_id == "thread-analysis" for event in events))
        self.assertEqual(events[-1].data["route"], "data_analysis")
        self.assertEqual(events[-1].data["status"], "success")

    def test_text2sql_stream_exposes_sql_and_rows(self) -> None:
        sql_graph = build_text2sql_graph(
            planner=FakeLLM(),
            audit_path=False,
        )
        graph = build_agent_graph(text2sql_graph=sql_graph)
        events = list(
            stream_graph_events(
                graph,
                question="What is the MRR as of 2026-09-30?",
                thread_id="thread-sql",
            )
        )

        self.assertEqual(
            [event.type for event in events],
            ["route", "step", "sql", "rows", "verification", "final"],
        )
        rows_event = next(event for event in events if event.type == "rows")
        self.assertEqual(rows_event.data["row_count"], 1)
        self.assertEqual(rows_event.data["columns"], ["mrr"])
        verification_event = next(
            event for event in events if event.type == "verification"
        )
        self.assertEqual(
            verification_event.data["status"],
            "contract_consistent",
        )

    def test_multi_analysis_stream_emits_one_result_per_action(self) -> None:
        events = list(
            stream_graph_events(
                build_agent_graph(),
                question=(
                    "Forecast MRR for the next 3 months, detect APAC churn "
                    "anomalies, and explain the September MRR drop."
                ),
                thread_id="thread-multi-analysis",
            )
        )

        self.assertEqual(
            [event.type for event in events],
            [
                "route",
                "step",
                "analysis",
                "step",
                "analysis",
                "step",
                "analysis",
                "verification",
                "final",
            ],
        )
        self.assertEqual(
            [
                event.data["action"]
                for event in events
                if event.type == "analysis"
            ],
            ["forecast", "anomaly", "attribution"],
        )
        self.assertEqual(events[-1].data["status"], "success")
        self.assertEqual(len(events[-1].data["analysis_actions"]), 3)

    def test_multi_analysis_stream_preserves_partial_failure(self) -> None:
        class SelectiveTool:
            def invoke(self, request):
                if request["action"] == "attribution":
                    raise RuntimeError("attribution unavailable")
                return data_analysis_tool.invoke(request)

        events = list(
            stream_graph_events(
                build_agent_graph(analysis_tool=SelectiveTool()),
                question=(
                    "Forecast MRR for the next 3 months, detect APAC churn "
                    "anomalies, and explain the September MRR drop."
                ),
                thread_id="thread-partial-analysis",
            )
        )

        self.assertEqual(
            [event.type for event in events],
            [
                "route",
                "step",
                "analysis",
                "step",
                "analysis",
                "step",
                "error",
                "verification",
                "final",
            ],
        )
        self.assertEqual(events[-3].data["action"], "attribution")
        self.assertEqual(events[-2].type, "verification")
        self.assertEqual(events[-2].data["status"], "needs_review")
        self.assertEqual(events[-1].data["status"], "partial_success")
        self.assertIn("attribution unavailable", events[-1].data["error"])

    def test_tool_error_emits_error_then_final(self) -> None:
        class BrokenTool:
            def invoke(self, request):
                raise RuntimeError("broken analysis")

        graph = build_agent_graph(analysis_tool=BrokenTool())
        events = list(
            stream_graph_events(
                graph,
                question="Forecast MRR for the next 3 months",
                thread_id="thread-error",
            )
        )

        self.assertEqual(
            [event.type for event in events],
            ["route", "step", "error", "verification", "final"],
        )
        self.assertEqual(events[-1].data["status"], "error")
        self.assertIn("broken analysis", events[-1].data["error"])

    def test_ndjson_lines_are_ordered_json(self) -> None:
        graph = build_agent_graph()
        lines = list(
            stream_graph_ndjson(
                graph,
                question="Forecast MRR for the next 3 months",
                thread_id="thread-json",
            )
        )
        payloads = [json.loads(line) for line in lines]

        self.assertEqual(
            [payload["sequence"] for payload in payloads],
            list(range(len(payloads))),
        )
        self.assertTrue(all(payload["thread_id"] == "thread-json" for payload in payloads))
        self.assertEqual(payloads[-1]["type"], "final")

    def test_event_ids_are_unique_across_turns(self) -> None:
        graph = build_agent_graph()
        first = list(
            stream_graph_events(
                graph,
                question="Forecast MRR for the next 3 months",
                thread_id="same-thread",
            )
        )
        second = list(
            stream_graph_events(
                graph,
                question="Detect APAC churn anomalies",
                thread_id="same-thread",
            )
        )

        event_ids = [event.event_id for event in first + second]
        self.assertEqual(len(event_ids), len(set(event_ids)))
        self.assertNotEqual(first[0].turn_id, second[0].turn_id)


if __name__ == "__main__":
    unittest.main()
