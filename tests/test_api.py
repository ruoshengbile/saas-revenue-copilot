from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from agent.fake_llm import FakeLLM
from agent.minimal_text2sql import build_graph as build_text2sql_graph
from api.app import create_app


def _lines(response) -> list[dict]:
    return [
        json.loads(line)
        for line in response.text.splitlines()
        if line.strip()
    ]


class ApiCheckpointTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.checkpoint_path = Path(self.directory.name) / "checkpoints.sqlite"
        self.sql_graph = build_text2sql_graph(
            planner=FakeLLM(),
            audit_path=False,
        )

    def tearDown(self) -> None:
        self.directory.cleanup()

    def _app(self):
        return create_app(
            checkpoint_path=self.checkpoint_path,
            text2sql_graph=self.sql_graph,
        )

    def test_health_and_stream_contract(self) -> None:
        with TestClient(self._app()) as client:
            health = client.get("/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json()["checkpointer"], "sqlite")

            response = client.post(
                "/chat/stream",
                json={
                    "question": "Forecast MRR for the next 3 months",
                    "thread_id": "api-thread",
                },
            )
            self.assertEqual(response.status_code, 200)
            request_id = response.headers["x-request-id"]
            self.assertEqual(
                response.headers["content-type"].split(";")[0],
                "application/x-ndjson",
            )
            payloads = _lines(response)
            self.assertEqual(
                [payload["type"] for payload in payloads],
                ["route", "step", "analysis", "verification", "final"],
            )
            self.assertTrue(
                all(payload["thread_id"] == "api-thread" for payload in payloads)
            )
            traces = client.get("/observability/traces/api-thread")
            self.assertEqual(traces.status_code, 200)
            self.assertEqual(traces.json()["count"], 1)
            self.assertEqual(
                traces.json()["traces"][0]["request_id"],
                request_id,
            )

    def test_root_explains_api_and_ui_ports(self) -> None:
        with TestClient(self._app()) as client:
            response = client.get("/")
            favicon = client.get("/favicon.ico")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["service"], "SaaS Revenue Copilot API")
        self.assertIn("8501", response.json()["ui"])
        self.assertEqual(favicon.status_code, 204)

    def test_data_source_inventory_endpoints(self) -> None:
        with TestClient(self._app()) as client:
            sources = client.get("/data-sources")
            sqlite_inventory = client.get(
                "/data-sources/saas_sqlite/inventory"
            )
            csv_inventory = client.get(
                "/data-sources/saas_csv_inventory/inventory"
            )

        self.assertEqual(sources.status_code, 200)
        self.assertEqual(
            {source["id"] for source in sources.json()["sources"]},
            {"saas_sqlite", "saas_csv_inventory"},
        )
        self.assertTrue(sqlite_inventory.json()["tables"])
        self.assertIn(
            "account_id",
            csv_inventory.json()["tables"][0]["columns"],
        )

    def test_same_thread_accumulates_history(self) -> None:
        with TestClient(self._app()) as client:
            first = client.post(
                "/chat/stream",
                json={
                    "question": "Forecast MRR for the next 3 months",
                    "thread_id": "resume-thread",
                },
            )
            self.assertEqual(first.status_code, 200)

            second = client.post(
                "/chat/stream",
                json={
                    "question": (
                        "Why did MRR drop between "
                        "2026-08-31 and 2026-09-30?"
                    ),
                    "thread_id": "resume-thread",
                },
            )
            self.assertEqual(second.status_code, 200)

            history = client.get("/threads/resume-thread/history")
            self.assertEqual(history.status_code, 200)
            payload = history.json()
            self.assertTrue(payload["exists"])
            self.assertEqual(len(payload["history"]), 2)
            self.assertEqual(payload["history"][0]["route"], "data_analysis")
            self.assertEqual(payload["history"][1]["status"], "success")
            self.assertIn("context", payload)
            self.assertFalse(payload["context"]["compacted"])

    def test_history_survives_app_recreation(self) -> None:
        with TestClient(self._app()) as client:
            response = client.post(
                "/chat/stream",
                json={
                    "question": "What is the MRR as of 2026-09-30?",
                    "thread_id": "persistent-thread",
                },
            )
            self.assertEqual(response.status_code, 200)

        with TestClient(self._app()) as client:
            history = client.get("/threads/persistent-thread/history")
            self.assertEqual(history.status_code, 200)
            payload = history.json()
            self.assertTrue(payload["exists"])
            self.assertEqual(len(payload["history"]), 1)
            self.assertEqual(payload["history"][0]["route"], "text2sql")

    def test_missing_thread_returns_empty_history(self) -> None:
        with TestClient(self._app()) as client:
            response = client.get("/threads/missing-thread/history")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["exists"])
        self.assertEqual(response.json()["history"], [])

    def test_invalid_thread_id_is_rejected(self) -> None:
        with TestClient(self._app()) as client:
            response = client.post(
                "/chat/stream",
                json={"question": "Forecast MRR", "thread_id": "../escape"},
            )

        self.assertEqual(response.status_code, 422)

    def test_generated_thread_id_is_returned(self) -> None:
        with TestClient(self._app()) as client:
            response = client.post(
                "/chat/stream",
                json={"question": "Forecast MRR for the next 3 months"},
            )
            generated_thread = response.headers["x-thread-id"]
            history = client.get(
                f"/threads/{generated_thread}/history"
            )

        self.assertTrue(generated_thread.startswith("thread-"))
        self.assertEqual(history.status_code, 200)
        self.assertTrue(history.json()["exists"])
        self.assertEqual(len(history.json()["history"]), 1)

    def test_memory_crud_and_user_isolation(self) -> None:
        with TestClient(self._app()) as client:
            created = client.post(
                "/users/user-a/memories",
                json={
                    "content": "Default to APAC.",
                    "category": "preference",
                },
            )
            self.assertEqual(created.status_code, 200)
            key = created.json()["memory"]["key"]

            user_a = client.get("/users/user-a/memories")
            user_b = client.get("/users/user-b/memories")
            deleted = client.delete(f"/users/user-a/memories/{key}")

        self.assertEqual(len(user_a.json()["memories"]), 1)
        self.assertEqual(user_b.json()["memories"], [])
        self.assertEqual(deleted.status_code, 200)


if __name__ == "__main__":
    unittest.main()
