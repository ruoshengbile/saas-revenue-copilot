from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import yaml

from agent.fake_llm import FakeLLM
from agent.minimal_text2sql import GOLD_QUESTIONS, build_graph
from evals.run_evaluation import compare_baseline, evaluate_gold


class GoldEvaluationTest(unittest.TestCase):
    def test_fixture_evaluation_writes_ledger_and_summary(self) -> None:
        questions = yaml.safe_load(
            GOLD_QUESTIONS.read_text(encoding="utf-8")
        )["questions"][:3]
        planner = FakeLLM()
        graph = build_graph(planner=planner, audit_path=False)

        with tempfile.TemporaryDirectory() as directory:
            report = evaluate_gold(
                graph,
                questions,
                mode="fixture",
                output_dir=Path(directory),
                planner=planner,
            )
            ledgers = list(Path(directory).glob("cases-*.jsonl"))
            summaries = list(Path(directory).glob("summary-*.json"))

            self.assertEqual(report["overall"]["semantic_passed"], 3)
            self.assertEqual(report["overall"]["semantic_result_match"], 1.0)
            self.assertEqual(len(ledgers), 1)
            self.assertEqual(len(summaries), 1)
            records = [
                json.loads(line)
                for line in ledgers[0].read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            self.assertEqual(len(records), 3)
            self.assertIn("failure_category", records[0])
            self.assertFalse(report["overall"]["usage_observed"])

    def test_baseline_regression_detection(self) -> None:
        report = {
            "overall": {
                "execution_accuracy": 0.9,
                "semantic_result_match": 0.8,
            }
        }
        baseline = {
            "overall": {
                "execution_accuracy": 1.0,
                "semantic_result_match": 0.8,
            }
        }
        comparison = compare_baseline(report, baseline)

        self.assertFalse(comparison["passed"])
        self.assertEqual(comparison["regressions"], ["execution_accuracy"])


if __name__ == "__main__":
    unittest.main()
