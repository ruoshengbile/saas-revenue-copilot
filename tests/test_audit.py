from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent.audit import AuditLogger, mask_sql, redact_text
from agent.fake_llm import FakeLLM
from agent.minimal_text2sql import build_graph


class AuditTest(unittest.TestCase):
    def test_masks_sql_literals_and_pii(self) -> None:
        masked = mask_sql(
            "SELECT * FROM accounts WHERE account_name = 'Alice' AND id = 42"
        )
        redacted = redact_text(
            "contact alice@example.com Bearer secret-token api_key=topsecret"
        )

        self.assertNotIn("Alice", masked)
        self.assertNotIn("42", masked)
        self.assertNotIn("alice@example.com", redacted)
        self.assertNotIn("secret-token", redacted)
        self.assertNotIn("topsecret", redacted)

    def test_rotates_audit_file_at_size_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.jsonl"
            logger = AuditLogger(path, max_bytes=1)
            logger.log_execution(
                question="first",
                sql="SELECT 1",
                status="success",
                row_count=1,
                duration_ms=1,
                retry_count=0,
            )
            logger.log_execution(
                question="second",
                sql="SELECT 2",
                status="success",
                row_count=1,
                duration_ms=1,
                retry_count=0,
            )

            self.assertTrue(path.exists())
            self.assertTrue(Path(str(path) + ".1").exists())

    def test_writes_jsonl_record(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.jsonl"
            logger = AuditLogger(path)
            logger.log_execution(
                question="test question",
                sql="SELECT 1",
                status="success",
                row_count=1,
                duration_ms=1.25,
                retry_count=0,
                request_id="request-1",
                user_id="user-1",
                thread_id="thread-1",
            )

            record = json.loads(path.read_text(encoding="utf-8").strip())
            self.assertEqual(record["question"], "test question")
            self.assertEqual(record["sql"], "SELECT ?")
            self.assertEqual(record["status"], "success")
            self.assertEqual(record["row_count"], 1)
            self.assertEqual(record["request_id"], "request-1")
            self.assertEqual(record["user_id"], "user-1")
            self.assertEqual(record["thread_id"], "thread-1")

    def test_text2sql_graph_correlates_audit_with_request(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.jsonl"
            graph = build_graph(
                planner=FakeLLM(),
                audit_path=path,
            )
            result = graph.invoke(
                {
                    "question": "What is the MRR as of 2026-09-30?",
                    "request_id": "request-graph",
                    "user_id": "user-graph",
                    "thread_id": "thread-graph",
                }
            )
            record = json.loads(path.read_text(encoding="utf-8").strip())

        self.assertEqual(result["execution_status"], "success")
        self.assertEqual(record["request_id"], "request-graph")
        self.assertEqual(record["user_id"], "user-graph")
        self.assertEqual(record["thread_id"], "thread-graph")


if __name__ == "__main__":
    unittest.main()
