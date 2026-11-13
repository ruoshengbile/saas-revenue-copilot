#!/usr/bin/env python3
"""Prepare and record human review decisions for analysis evidence."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.analysis.anomaly import detect_churn_anomalies
from agent.analysis.attribution import attribute_mrr_change
from agent.analysis.forecast import forecast_series, load_mrr_history
from agent.review import HumanReviewLedger


DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "reviews"


def build_review_items() -> list[dict]:
    """Run deterministic analyses and prepare human-review items."""
    forecast = forecast_series(load_mrr_history(), horizon=3)
    anomaly = detect_churn_anomalies(
        detection_start="2025-10-01",
        detection_end="2026-09-30",
    )
    attribution = attribute_mrr_change()
    return [
        {
            "case_id": "analysis-forecast",
            "answer": forecast["forecast"],
            "evidence": forecast["backtest"],
            "source": {"metric": "mrr", "method": forecast["method"]},
        },
        {
            "case_id": "analysis-anomaly",
            "answer": anomaly["anomalies"],
            "evidence": anomaly["intervals"],
            "source": anomaly["metadata"],
        },
        {
            "case_id": "analysis-attribution",
            "answer": attribution["root_causes"],
            "evidence": attribution["reconciliation"],
            "source": attribution["source"],
        },
    ]


def main() -> int:
    """Prepare review items, record one decision, or print review status."""
    parser = argparse.ArgumentParser(description="Human review analysis outputs.")
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--case-id")
    parser.add_argument("--decision", choices=("approve", "reject"))
    parser.add_argument("--reviewer")
    parser.add_argument("--notes", default="")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    ledger = HumanReviewLedger(args.output_dir)

    if args.prepare:
        path = ledger.prepare(build_review_items())
        print(path)
        return 0
    if args.case_id and args.decision and args.reviewer:
        record = ledger.submit(
            case_id=args.case_id,
            reviewer=args.reviewer,
            decision=args.decision,
            notes=args.notes,
        )
        print(json.dumps(record, ensure_ascii=False))
        return 0
    print(json.dumps(ledger.summary(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
