#!/usr/bin/env python3
"""Human-review ledger for analysis outputs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class HumanReviewLedger:
    def __init__(self, output_dir: Path) -> None:
        """Initialize the instance with its required dependencies."""
        self.output_dir = output_dir
        self.pending_path = output_dir / "pending_reviews.json"
        self.reviews_path = output_dir / "reviews.jsonl"

    def prepare(self, items: list[dict[str, Any]]) -> Path:
        """Write a pending human-review packet."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "rubric": [
                "result is supported by traceable evidence",
                "metric and time window are explicit",
                "failure and uncertainty are not hidden",
                "business explanation matches the structured result",
            ],
            "items": items,
        }
        self.pending_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return self.pending_path

    def submit(
        self,
        *,
        case_id: str,
        reviewer: str,
        decision: str,
        notes: str,
    ) -> dict[str, Any]:
        """Append one human review decision."""
        if not reviewer.strip():
            raise ValueError("reviewer must not be empty")
        if decision not in {"approve", "reject"}:
            raise ValueError("decision must be approve or reject")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "case_id": case_id,
            "reviewer": reviewer.strip(),
            "decision": decision,
            "notes": notes.strip(),
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
        }
        with self.reviews_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def summary(self) -> dict[str, Any]:
        """Summarize recorded review decisions."""
        reviews = []
        if self.reviews_path.exists():
            for line in self.reviews_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    reviews.append(json.loads(line))
        approved = sum(item["decision"] == "approve" for item in reviews)
        return {
            "reviewed": len(reviews),
            "approved": approved,
            "rejected": len(reviews) - approved,
            "reviews": reviews,
        }
