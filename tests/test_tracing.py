from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent.tracing import TraceContext, TraceLogger


class TraceLoggerTest(unittest.TestCase):
    def test_trace_round_trip_and_payload_reduction(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "traces.jsonl"
            logger = TraceLogger(path)
            context = TraceContext.create("request-1", "thread-1", "user-1")
            logger.write(
                context,
                events=[
                    {
                        "type": "rows",
                        "stage": "text2sql",
                        "sequence": 0,
                        "timestamp": "now",
                        "data": {
                            "columns": ["mrr"],
                            "rows": [[181335]],
                            "row_count": 1,
                        },
                    }
                ],
                status="success",
            )
            traces = logger.for_thread("thread-1")

        self.assertEqual(len(traces), 1)
        self.assertEqual(traces[0]["request_id"], "request-1")
        self.assertEqual(traces[0]["events"][0]["row_count"], 1)
        self.assertNotIn("rows", traces[0]["events"][0])
