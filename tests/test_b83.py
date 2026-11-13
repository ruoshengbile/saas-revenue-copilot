from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from agent.production_config import validate_production_environment
from agent.rate_limit import UserRateLimiter
from api.app import create_app


class B83HardeningTest(unittest.TestCase):
    def test_token_bucket_refills_after_cooldown(self) -> None:
        now = {"value": 0.0}
        limiter = UserRateLimiter(
            capacity=1,
            refill_per_second=1,
            clock=lambda: now["value"],
        )

        self.assertTrue(limiter.allow("user"))
        self.assertFalse(limiter.allow("user"))
        now["value"] = 1.0
        self.assertTrue(limiter.allow("user"))

    def test_api_rate_limit_and_runtime_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(
                checkpoint_path=Path(directory) / "checkpoints.sqlite",
                rate_limiter=UserRateLimiter(
                    capacity=1,
                    refill_per_second=0.001,
                ),
            )
            with TestClient(app) as client:
                first = client.post(
                    "/chat/stream",
                    json={
                        "question": "Forecast MRR for the next 3 months",
                        "user_id": "limited-user",
                        "thread_id": "limited-thread",
                    },
                )
                second = client.post(
                    "/chat/stream",
                    json={
                        "question": "Forecast MRR for the next 3 months",
                        "user_id": "limited-user",
                        "thread_id": "limited-thread-2",
                    },
                )
                metrics = client.get("/metrics/runtime")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        self.assertEqual(metrics.status_code, 200)
        self.assertIn("analysis_cache", metrics.json())
        self.assertFalse(metrics.json()["pgvector"]["configured"])

    def test_production_config_validation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            valid = {
                "SAAS_ENV": "production",
                "SAAS_AUTH_ENABLED": "true",
                "SAAS_AUTH_TOKENS": '{"1234567890abcdef":"admin"}',
                "SAAS_POLICY_FILE": str(
                    Path(__file__).resolve().parents[1]
                    / "catalog"
                    / "access_policy.yaml"
                ),
                "SAAS_CHECKPOINT_DB": str(
                    Path(directory) / "checkpoints.sqlite"
                ),
                "DEEPSEEK_API_KEY": "configured",
            }
            invalid = {**valid, "SAAS_AUTH_ENABLED": "false"}

            self.assertEqual(validate_production_environment(valid), [])
            self.assertTrue(validate_production_environment(invalid))


if __name__ == "__main__":
    unittest.main()
