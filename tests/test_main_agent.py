from __future__ import annotations

import unittest

from agent.analysis.data_analysis import data_analysis_tool
from agent.fake_llm import FakeLLM
from agent.main_agent import build_agent_graph
from agent.minimal_text2sql import build_graph as build_text2sql_graph


COMBINED_ANALYSIS_QUESTION = (
    "Forecast MRR for the next 3 months, detect APAC churn anomalies, "
    "and explain the September MRR drop."
)


class MainAgentRoutingTest(unittest.TestCase):
    def test_routes_forecast_to_data_analysis(self) -> None:
        result = build_agent_graph().invoke(
            {"question": "Forecast MRR for the next 3 months"}
        )

        self.assertEqual(result["route"], "data_analysis")
        self.assertEqual(result["analysis_request"]["action"], "forecast")
        self.assertEqual(result["analysis_request"]["horizon"], 3)
        self.assertEqual(len(result["analysis_result"]["forecast"]), 3)
        self.assertEqual(
            result["verification_result"]["status"],
            "contract_consistent",
        )

    def test_routes_anomaly_to_data_analysis(self) -> None:
        result = build_agent_graph().invoke(
            {
                "question": (
                    "Detect APAC churn anomalies between "
                    "2025-10-01 and 2026-09-30"
                )
            }
        )

        self.assertEqual(result["route"], "data_analysis")
        self.assertEqual(result["analysis_request"]["action"], "anomaly")
        self.assertEqual(
            result["analysis_result"]["anomalies"][0]["period"],
            "2026-07",
        )

    def test_routes_mrr_drop_to_attribution(self) -> None:
        result = build_agent_graph().invoke(
            {
                "question": (
                    "Why did MRR drop between "
                    "2026-08-31 and 2026-09-30?"
                )
            }
        )

        self.assertEqual(result["route"], "data_analysis")
        self.assertEqual(result["analysis_request"]["action"], "attribution")
        self.assertEqual(
            result["analysis_result"]["root_causes"]["plan"],
            ["Enterprise"],
        )

    def test_routes_regular_question_to_text2sql(self) -> None:
        sql_graph = build_text2sql_graph(
            planner=FakeLLM(),
            audit_path=False,
        )
        graph = build_agent_graph(text2sql_graph=sql_graph)
        result = graph.invoke(
            {"question": "What is the MRR as of 2026-09-30?"}
        )

        self.assertEqual(result["route"], "text2sql")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["text2sql_result"]["row_count"], 1)
        self.assertEqual(
            result["verification_result"]["status"],
            "contract_consistent",
        )

    def test_tool_exception_is_isolated(self) -> None:
        class BrokenTool:
            def invoke(self, request):
                raise RuntimeError("boom")

        result = build_agent_graph(analysis_tool=BrokenTool()).invoke(
            {"question": "Forecast MRR for the next 3 months"}
        )

        self.assertEqual(result["route"], "data_analysis")
        self.assertEqual(result["status"], "error")
        self.assertIn("boom", result["error"])

    def test_empty_question_is_unsupported(self) -> None:
        result = build_agent_graph().invoke({"question": "  "})

        self.assertEqual(result["route"], "unsupported")
        self.assertEqual(result["status"], "unsupported")

    def test_follow_up_question_receives_compacted_context(self) -> None:
        class RecordingPlanner:
            def __init__(self) -> None:
                self.questions: list[str] = []

            def plan(self, question: str):
                self.questions.append(question)
                return {
                    "category": "fixture",
                    "tables": ["subscriptions", "accounts"],
                    "sql": (
                        "SELECT a.region, ROUND(SUM(s.mrr_amount), 2) AS mrr "
                        "FROM subscriptions AS s "
                        "JOIN accounts AS a ON a.account_id = s.account_id "
                        "WHERE s.start_date <= '2026-09-30' "
                        "AND (s.end_date IS NULL OR s.end_date > '2026-09-30') "
                        "GROUP BY a.region ORDER BY mrr DESC"
                    ),
                }

        planner = RecordingPlanner()
        sql_graph = build_text2sql_graph(planner=planner, audit_path=False)
        graph = build_agent_graph(text2sql_graph=sql_graph)
        result = graph.invoke(
            {
                "question": "What about by region?",
                "long_term_memory": (
                    "Long-term user memory:\n"
                    "- [preference] Default to APAC."
                ),
                "history": [
                    {
                        "question": "Show monthly MRR for 2026",
                        "route": "text2sql",
                        "status": "success",
                        "answer": "Monthly MRR table",
                    }
                ],
            }
        )

        self.assertEqual(result["route"], "text2sql")
        self.assertIn("Show monthly MRR for 2026", result["effective_question"])
        self.assertIn("Show monthly MRR for 2026", planner.questions[0])
        self.assertIn("Default to APAC", planner.questions[0])
        self.assertEqual(len(result["history"]), 2)

    def test_follow_up_horizon_comes_from_current_question(self) -> None:
        result = build_agent_graph().invoke(
            {
                "question": "What about the next 6 months?",
                "history": [
                    {
                        "question": "Forecast MRR for the next 3 months",
                        "route": "data_analysis",
                        "status": "success",
                        "answer": "Three-month forecast",
                    }
                ],
            }
        )

        self.assertEqual(result["route"], "data_analysis")
        self.assertEqual(result["analysis_request"]["action"], "forecast")
        self.assertEqual(result["analysis_request"]["horizon"], 6)

    def test_runs_three_analyses_in_user_order(self) -> None:
        result = build_agent_graph().invoke(
            {"question": COMBINED_ANALYSIS_QUESTION}
        )

        self.assertEqual(result["route"], "data_analysis")
        self.assertEqual(result["status"], "success")
        self.assertEqual(
            [request["action"] for request in result["analysis_requests"]],
            ["forecast", "anomaly", "attribution"],
        )
        self.assertEqual(
            [analysis["action"] for analysis in result["analysis_results"]],
            ["forecast", "anomaly", "attribution"],
        )
        self.assertIn("1. MRR forecast", result["answer"])
        self.assertIn("2. Churn anomaly detection", result["answer"])
        self.assertIn("3. MRR change attribution", result["answer"])
        self.assertEqual(len(result["history"][0]["analysis_actions"]), 3)
        self.assertEqual(
            result["history"][0]["verification"]["status"],
            "contract_consistent",
        )

    def test_repeated_action_is_deduplicated(self) -> None:
        result = build_agent_graph().invoke(
            {
                "question": (
                    "Forecast MRR for the next 3 months and predict "
                    "the next-quarter MRR again."
                )
            }
        )

        self.assertEqual(
            [request["action"] for request in result["analysis_requests"]],
            ["forecast"],
        )
        self.assertEqual(len(result["analysis_results"]), 1)

    def test_one_failed_action_returns_partial_success(self) -> None:
        class SelectiveTool:
            def invoke(self, request):
                if request["action"] == "attribution":
                    raise RuntimeError("attribution unavailable")
                return data_analysis_tool.invoke(request)

        result = build_agent_graph(analysis_tool=SelectiveTool()).invoke(
            {"question": COMBINED_ANALYSIS_QUESTION}
        )

        self.assertEqual(result["status"], "partial_success")
        self.assertEqual(
            [item["status"] for item in result["analysis_results"]],
            ["success", "success", "error"],
        )
        self.assertIn("attribution unavailable", result["error"])
        self.assertIn("MRR forecast", result["answer"])
        self.assertIn("Churn Anomaly Detection Report", result["answer"])

    def test_unauthorized_action_is_not_executed(self) -> None:
        calls: list[str] = []

        class RecordingTool:
            def invoke(self, request):
                calls.append(request["action"])
                return data_analysis_tool.invoke(request)

        result = build_agent_graph(analysis_tool=RecordingTool()).invoke(
            {
                "question": COMBINED_ANALYSIS_QUESTION,
                "access_policy": {
                    "allowed_tables": ["accounts", "churn_events"],
                    "allowed_regions": ["APAC"],
                },
            }
        )

        self.assertEqual(calls, ["anomaly"])
        self.assertEqual(result["status"], "partial_success")
        self.assertEqual(
            [item["status"] for item in result["analysis_results"]],
            ["error", "success", "error"],
        )
        self.assertIn("outside the user's permission", result["error"])

    def test_all_failed_actions_return_error(self) -> None:
        class BrokenTool:
            def invoke(self, request):
                raise RuntimeError(f"{request['action']} failed")

        result = build_agent_graph(analysis_tool=BrokenTool()).invoke(
            {"question": COMBINED_ANALYSIS_QUESTION}
        )

        self.assertEqual(result["status"], "error")
        self.assertEqual(len(result["analysis_results"]), 3)
        self.assertTrue(
            all(item["status"] == "error" for item in result["analysis_results"])
        )
        self.assertIn("forecast failed", result["error"])
        self.assertIn("anomaly failed", result["error"])
        self.assertIn("attribution failed", result["error"])

    def test_follow_up_can_select_analysis_missing_from_prior_turn(self) -> None:
        result = build_agent_graph().invoke(
            {
                "question": "Continue the missing analysis.",
                "history": [
                    {
                        "question": (
                            "Forecast MRR and detect APAC churn anomalies."
                        ),
                        "route": "data_analysis",
                        "status": "partial_success",
                        "answer": "Forecast and anomaly results.",
                        "analysis_actions": [
                            {"action": "forecast", "status": "success"},
                            {"action": "anomaly", "status": "success"},
                            {
                                "action": "attribution",
                                "status": "error",
                                "request": {
                                    "action": "attribution",
                                    "reasoning": "Explain the MRR drop.",
                                    "baseline_date": "2026-08-31",
                                    "current_date": "2026-09-30",
                                    "dimensions": ["plan", "region"],
                                },
                            },
                        ],
                    }
                ],
            }
        )

        self.assertEqual(
            [request["action"] for request in result["analysis_requests"]],
            ["attribution"],
        )
        self.assertEqual(
            result["analysis_request"]["current_date"],
            "2026-09-30",
        )
        self.assertEqual(
            result["analysis_request"]["dimensions"],
            ["plan", "region"],
        )
        self.assertEqual(result["status"], "success")

    def test_routes_all_region_anomaly_request_to_scan(self) -> None:
        result = build_agent_graph().invoke(
            {
                "question": (
                    "Detect churn anomalies across all regions between "
                    "2025-10-01 and 2026-09-30."
                )
            }
        )

        self.assertEqual(
            result["analysis_request"]["action"],
            "anomaly_scan",
        )
        self.assertEqual(result["status"], "success")
        self.assertIn("Regional Churn Anomaly Scan", result["answer"])

    def test_region_policy_restricts_regional_scan(self) -> None:
        result = build_agent_graph().invoke(
            {
                "question": (
                    "Detect churn anomalies across all regions between "
                    "2025-10-01 and 2026-09-30."
                ),
                "access_policy": {
                    "allowed_tables": ["accounts", "churn_events"],
                    "allowed_regions": ["APAC"],
                    "allowed_sources": ["saas_sqlite"],
                },
            }
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(
            result["analysis_result"]["scanned_regions"],
            ["APAC"],
        )

    def test_unknown_or_disallowed_data_source_fails_closed(self) -> None:
        result = build_agent_graph().invoke(
            {
                "question": (
                    "Forecast MRR for the next 3 months from data source "
                    "saas_csv_inventory."
                ),
                "access_policy": {
                    "allowed_sources": ["saas_sqlite"],
                },
            }
        )

        self.assertEqual(result["status"], "error")
        self.assertIn("data source is not permitted", result["error"])


if __name__ == "__main__":
    unittest.main()
