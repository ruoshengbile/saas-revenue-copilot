from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "ui" / "app.py"


class UiAppSmokeTest(unittest.TestCase):
    def test_page_renders_when_api_is_offline(self) -> None:
        with patch.dict(
            os.environ,
            {"SAAS_API_URL": "http://127.0.0.1:9"},
            clear=False,
        ):
            app = AppTest.from_file(str(APP_PATH), default_timeout=20)
            app.run()

        self.assertEqual(len(app.exception), 0)
        self.assertIn("SaaS Revenue Copilot", app.title[0].value)
        self.assertTrue(app.warning)

    def test_script_finds_project_package_from_other_cwd(self) -> None:
        environment = dict(os.environ)
        environment.pop("PYTHONPATH", None)
        environment["SAAS_API_URL"] = "http://127.0.0.1:9"
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(APP_PATH)],
                cwd=directory,
                env=environment,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )

        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertNotIn("ModuleNotFoundError", combined)

    def test_completed_turn_renders_final_answer_immediately(self) -> None:
        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            def history(self, thread_id):
                return {"history": []}

            def stream_chat(self, question, thread_id, user_id):
                yield {
                    "type": "route",
                    "stage": "route_request",
                    "data": {"route": "text2sql"},
                }
                yield {
                    "type": "final",
                    "stage": "main_agent",
                    "data": {
                        "status": "success",
                        "route": "text2sql",
                        "answer": "mrr = 181335.0",
                    },
                }

        with patch("ui.api_client.SaasApiClient", FakeClient):
            app = AppTest.from_file(str(APP_PATH), default_timeout=20).run()
            app.chat_input[0].set_value(
                "What is the MRR as of 2026-09-30?"
            ).run()

        self.assertEqual(len(app.exception), 0)
        self.assertTrue(
            any("mrr = 181335.0" in element.value for element in app.markdown)
        )

    def test_repeated_analysis_charts_receive_unique_keys(self) -> None:
        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            def history(self, thread_id):
                return {"history": []}

            def stream_chat(self, question, thread_id, user_id):
                yield {
                    "type": "route",
                    "stage": "route_request",
                    "data": {"route": "data_analysis"},
                }
                yield {
                    "type": "analysis",
                    "stage": "data_analysis",
                    "data": {
                        "action": "forecast",
                        "method": "moving_average_6",
                        "forecast": [
                            {"period": "2026-10", "value": 213019.83},
                            {"period": "2026-11", "value": 213019.83},
                            {"period": "2026-12", "value": 213019.83},
                        ],
                    },
                }
                yield {
                    "type": "final",
                    "stage": "main_agent",
                    "turn_id": "same-analysis-shape",
                    "data": {
                        "status": "success",
                        "route": "data_analysis",
                        "answer": "Forecast complete.",
                    },
                }

        with patch("ui.api_client.SaasApiClient", FakeClient):
            app = AppTest.from_file(str(APP_PATH), default_timeout=20).run()
            app.chat_input[0].set_value(
                "Forecast MRR for the next 3 months."
            ).run()
            app.chat_input[0].set_value(
                "Forecast MRR for the next 3 months."
            ).run()

        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(app.get("plotly_chart")), 2)


if __name__ == "__main__":
    unittest.main()
