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


if __name__ == "__main__":
    unittest.main()
