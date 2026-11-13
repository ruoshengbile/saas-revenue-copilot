from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from agent.auth import AccessPolicy, AuthError, AuthManager
from agent.fake_llm import FakeLLM
from agent.main_agent import build_agent_graph
from agent.minimal_text2sql import build_graph
from agent.sql_access import validate_sql_access
from api.app import create_app


REGION_POLICY = {
    "allowed_sources": ["saas_sqlite"],
    "allowed_tables": [
        "accounts",
        "plans",
        "subscriptions",
        "churn_events",
        "sales_reps",
    ],
    "denied_columns": {"accounts": ["account_name"]},
    "allowed_regions": ["APAC"],
}


class AuthAndSQLAccessTest(unittest.TestCase):
    def test_auth_manager_resolves_and_rejects_tokens(self) -> None:
        manager = AuthManager(
            enabled=True,
            tokens={"secret": "analyst"},
            policies={
                "analyst": AccessPolicy.from_dict(REGION_POLICY),
            },
        )

        user = manager.authenticate("Bearer secret")
        self.assertEqual(user.user_id, "analyst")
        with self.assertRaises(AuthError):
            manager.authenticate(None)
        with self.assertRaises(AuthError):
            manager.authenticate("Bearer wrong")
        with self.assertRaises(AuthError) as error:
            manager.require_user(user, "other")
        self.assertEqual(error.exception.status_code, 403)

    def test_sql_access_enforces_tables_columns_and_regions(self) -> None:
        allowed = validate_sql_access(
            """
            SELECT a.industry, SUM(s.mrr_amount) AS mrr
            FROM accounts AS a
            JOIN subscriptions AS s ON s.account_id = a.account_id
            WHERE a.region = 'APAC'
              AND s.start_date <= '2026-09-30'
              AND (s.end_date IS NULL OR s.end_date > '2026-09-30')
            GROUP BY a.industry
            """,
            REGION_POLICY,
        )
        denied_region = validate_sql_access(
            "SELECT COUNT(*) FROM subscriptions s JOIN accounts a "
            "ON a.account_id = s.account_id WHERE a.region = 'Europe'",
            REGION_POLICY,
        )
        denied_column = validate_sql_access(
            "SELECT a.account_name FROM accounts a WHERE a.region = 'APAC'",
            REGION_POLICY,
        )
        denied_or = validate_sql_access(
            "SELECT COUNT(*) FROM accounts a "
            "WHERE a.region = 'APAC' OR 1 = 1",
            REGION_POLICY,
        )
        wrong_region_source = validate_sql_access(
            "SELECT COUNT(*) FROM accounts a "
            "JOIN sales_reps r ON r.region = a.region "
            "WHERE r.region = 'APAC'",
            REGION_POLICY,
        )
        denied_table = validate_sql_access(
            "SELECT COUNT(*) FROM invoices",
            REGION_POLICY,
        )

        self.assertTrue(allowed.allowed, allowed.reason)
        self.assertFalse(denied_region.allowed)
        self.assertFalse(denied_column.allowed)
        self.assertFalse(denied_or.allowed)
        self.assertFalse(wrong_region_source.allowed)
        self.assertFalse(denied_table.allowed)

    def test_text2sql_blocks_forbidden_column_before_execution(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            audit_path = Path(directory) / "audit.jsonl"
            graph = build_graph(planner=FakeLLM(), audit_path=audit_path)
            result = graph.invoke(
                {
                    "question": "Which 10 accounts have the highest MRR as of 2026-09-30?",
                    "access_policy": REGION_POLICY,
                }
            )

            self.assertEqual(result["execution_status"], "error")
            self.assertEqual(result["sql_error_type"], "access_control")
            self.assertFalse(audit_path.exists())

    def test_analysis_respects_table_and_region_policy(self) -> None:
        graph = build_agent_graph()
        allowed_anomaly = graph.invoke(
            {
                "question": (
                    "Detect APAC churn anomalies between "
                    "2025-10-01 and 2026-09-30"
                ),
                "access_policy": REGION_POLICY,
            }
        )
        denied_anomaly = graph.invoke(
            {
                "question": (
                    "Detect Europe churn anomalies between "
                    "2025-10-01 and 2026-09-30"
                ),
                "access_policy": REGION_POLICY,
            }
        )
        denied_global_forecast = graph.invoke(
            {
                "question": "Forecast MRR for the next 3 months",
                "access_policy": REGION_POLICY,
            }
        )

        self.assertEqual(allowed_anomaly["status"], "success")
        self.assertEqual(denied_anomaly["status"], "error")
        self.assertIn("region is not permitted", denied_anomaly["error"])
        self.assertEqual(denied_global_forecast["status"], "error")

    def test_api_enforces_identity_and_thread_ownership(self) -> None:
        manager = AuthManager(
            enabled=True,
            tokens={"secret-a": "user-a", "secret-b": "user-b"},
            policies={
                "user-a": AccessPolicy.from_dict(REGION_POLICY),
                "user-b": AccessPolicy.from_dict(REGION_POLICY),
            },
        )
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(
                checkpoint_path=Path(directory) / "checkpoints.sqlite",
                auth_manager=manager,
            )
            with TestClient(app) as client:
                unauthorized = client.get("/users/user-a/memories")
                response = client.post(
                    "/chat/stream",
                    headers={"Authorization": "Bearer secret-a"},
                    json={
                        "question": (
                            "Detect APAC churn anomalies between "
                            "2025-10-01 and 2026-09-30"
                        ),
                        "user_id": "user-a",
                        "thread_id": "private-thread",
                    },
                )
                mismatch = client.post(
                    "/chat/stream",
                    headers={"Authorization": "Bearer secret-b"},
                    json={
                        "question": "Forecast MRR",
                        "user_id": "user-a",
                        "thread_id": "private-thread",
                    },
                )
                history = client.get(
                    "/threads/private-thread/history",
                    headers={"Authorization": "Bearer secret-b"},
                )
                sources = client.get(
                    "/data-sources",
                    headers={"Authorization": "Bearer secret-a"},
                )

        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mismatch.status_code, 403)
        self.assertEqual(history.status_code, 403)
        self.assertEqual(
            [source["id"] for source in sources.json()["sources"]],
            ["saas_sqlite"],
        )


if __name__ == "__main__":
    unittest.main()
