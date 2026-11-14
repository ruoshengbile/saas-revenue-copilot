from __future__ import annotations

import unittest

from agent.analysis.data_analysis import data_analysis_tool
from agent.fake_llm import FakeLLM
from agent.main_agent import build_agent_graph
from agent.minimal_text2sql import build_graph as build_text2sql_graph
from agent.tracing import summarize_event
from agent.verification import verify_turn


class RuntimeVerificationTest(unittest.TestCase):
    def test_correct_mrr_query_is_contract_consistent(self) -> None:
        sql_graph = build_text2sql_graph(
            planner=FakeLLM(),
            audit_path=False,
        )
        result = build_agent_graph(text2sql_graph=sql_graph).invoke(
            {"question": "What is the MRR as of 2026-09-30?"}
        )

        verification = result["verification_result"]
        self.assertEqual(verification["status"], "contract_consistent")
        self.assertEqual(verification["tool"], "result_verifier")
        self.assertTrue(
            all(check["status"] == "pass" for check in verification["checks"])
        )
        self.assertNotEqual(result["status"], "verified")

    def test_count_labelled_as_mrr_is_inconsistent(self) -> None:
        report = verify_turn(
            route="text2sql",
            question="What is the MRR as of 2026-09-30?",
            answer="mrr\n-----\n42",
            turn_status="success",
            text2sql_result={
                "execution_status": "success",
                "sql": "SELECT COUNT(*) AS mrr FROM subscriptions",
                "tables": ["subscriptions"],
                "columns": ["mrr"],
                "rows": [[42]],
                "row_count": 1,
            },
        )

        self.assertEqual(report["status"], "inconsistent")
        checks = {check["id"]: check for check in report["checks"]}
        self.assertEqual(checks["sql.metric_formula"]["status"], "fail")
        self.assertEqual(checks["sql.as_of_filter"]["status"], "fail")

    def test_forecast_contract_is_consistent(self) -> None:
        result = build_agent_graph().invoke(
            {"question": "Forecast MRR for the next 3 months"}
        )

        self.assertEqual(
            result["verification_result"]["status"],
            "contract_consistent",
        )
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(result["analysis_result"]["forecast"]), 3)

    def test_wrong_forecast_horizon_is_inconsistent(self) -> None:
        request = {
            "action": "forecast",
            "horizon": 3,
            "source_id": "saas_sqlite",
        }
        result = {
            "status": "success",
            "action": "forecast",
            "forecast": [
                {"period": "2026-10", "value": 100.0},
                {"period": "2026-11", "value": 100.0},
            ],
            "backtest": {
                "train_points": 21,
                "test_points": 3,
                "mape": 0.05,
            },
        }
        report = verify_turn(
            route="data_analysis",
            question="Forecast MRR for the next 3 months",
            answer="forecast",
            turn_status="success",
            analysis_requests=[request],
            analysis_results=[result],
        )

        self.assertEqual(report["status"], "inconsistent")
        checks = {check["id"]: check for check in report["checks"]}
        self.assertEqual(
            checks["analysis.0.forecast_horizon"]["status"],
            "fail",
        )

    def test_unreconciled_attribution_is_inconsistent(self) -> None:
        request = {
            "action": "attribution",
            "baseline_date": "2026-08-31",
            "current_date": "2026-09-30",
            "dimensions": ["plan"],
        }
        result = {
            "status": "success",
            "action": "attribution",
            "source": {
                "baseline_date": "2026-08-31",
                "current_date": "2026-09-30",
            },
            "reconciliation": {
                "valid": False,
                "errors_by_dimension": {"plan": 100.0},
            },
            "dimension_details": {"plan": {"elements": []}},
            "net_delta": -100.0,
        }
        report = verify_turn(
            route="data_analysis",
            question="Explain the MRR drop.",
            answer="MRR change attribution",
            turn_status="success",
            analysis_requests=[request],
            analysis_results=[result],
        )

        self.assertEqual(report["status"], "inconsistent")
        checks = {check["id"]: check for check in report["checks"]}
        self.assertEqual(
            checks["analysis.0.attribution_reconciliation"]["status"],
            "fail",
        )

    def test_partial_analysis_requires_review(self) -> None:
        class SelectiveTool:
            def invoke(self, request):
                if request["action"] == "attribution":
                    raise RuntimeError("attribution unavailable")
                return data_analysis_tool.invoke(request)

        result = build_agent_graph(analysis_tool=SelectiveTool()).invoke(
            {
                "question": (
                    "Forecast MRR for the next 3 months, detect APAC churn "
                    "anomalies, and explain the September MRR drop."
                )
            }
        )

        self.assertEqual(result["status"], "partial_success")
        self.assertEqual(
            result["verification_result"]["status"],
            "needs_review",
        )

    def test_unsupported_turn_is_not_applicable(self) -> None:
        result = build_agent_graph().invoke({"question": "  "})

        self.assertEqual(result["status"], "unsupported")
        self.assertEqual(
            result["verification_result"]["status"],
            "not_applicable",
        )

    def test_verification_trace_keeps_status_and_failed_checks(self) -> None:
        summary = summarize_event(
            {
                "type": "verification",
                "stage": "verify_result",
                "data": {
                    "status": "inconsistent",
                    "summary": "A critical result contract failed.",
                    "checks": [
                        {"id": "sql.execution", "status": "pass"},
                        {
                            "id": "sql.metric_formula",
                            "status": "fail",
                            "message": "MRR contract failed.",
                        },
                    ],
                    "evidence_refs": ["text2sql.sql"],
                    "limitations": [],
                },
            }
        )

        self.assertEqual(summary["verification_status"], "inconsistent")
        self.assertEqual(summary["check_count"], 2)
        self.assertEqual(
            summary["failed_checks"][0]["id"],
            "sql.metric_formula",
        )


if __name__ == "__main__":
    unittest.main()
