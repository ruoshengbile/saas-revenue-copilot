#!/usr/bin/env python3
"""Generate deterministic synthetic SaaS subscription data.

The generator intentionally uses only the Python standard library so the
dataset can be reproduced without installing third-party packages.

Outputs:
  data/raw/*.csv
  data/saas.db
  data/summary.json
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sqlite3
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "saas.db"
DEFAULT_SUMMARY_PATH = PROJECT_ROOT / "data" / "summary.json"

WINDOW_START = date(2024, 10, 1)
WINDOW_END = date(2026, 9, 30)

REGIONS = ["North America", "Europe", "APAC", "LATAM"]
REGION_WEIGHTS = [0.40, 0.30, 0.20, 0.10]

INDUSTRIES = [
    "Technology",
    "Financial Services",
    "Healthcare",
    "Retail",
    "Manufacturing",
    "Education",
    "Media",
]

PLANS = [
    {
        "plan_id": "plan_starter",
        "plan_name": "Starter",
        "monthly_price": 99.0,
        "billing_cycle": "monthly",
        "is_active": 1,
    },
    {
        "plan_id": "plan_growth",
        "plan_name": "Growth",
        "monthly_price": 299.0,
        "billing_cycle": "monthly",
        "is_active": 1,
    },
    {
        "plan_id": "plan_pro",
        "plan_name": "Pro",
        "monthly_price": 799.0,
        "billing_cycle": "monthly",
        "is_active": 1,
    },
    {
        "plan_id": "plan_business",
        "plan_name": "Business",
        "monthly_price": 1_999.0,
        "billing_cycle": "monthly",
        "is_active": 1,
    },
    {
        "plan_id": "plan_enterprise",
        "plan_name": "Enterprise",
        "monthly_price": 4_999.0,
        "billing_cycle": "monthly",
        "is_active": 1,
    },
]

PLAN_ORDER = [plan["plan_id"] for plan in PLANS]
PLAN_BY_ID = {plan["plan_id"]: plan for plan in PLANS}
PLAN_WEIGHTS = [0.32, 0.28, 0.22, 0.12, 0.06]

PLAN_SEAT_RANGES = {
    "plan_starter": (2, 10),
    "plan_growth": (5, 20),
    "plan_pro": (10, 35),
    "plan_business": (20, 60),
    "plan_enterprise": (35, 120),
}

INCLUDED_SEATS = 10
EXTRA_SEAT_PRICE = 25.0

CHURN_REASONS = [
    "budget_cut",
    "missing_feature",
    "poor_onboarding",
    "competitor",
    "low_usage",
    "company_closed",
]
CHURN_REASON_WEIGHTS = [0.24, 0.20, 0.16, 0.18, 0.17, 0.05]

PRODUCT_EVENTS = [
    "login",
    "view_dashboard",
    "create_report",
    "export_csv",
    "invite_user",
    "create_alert",
]
PRODUCT_EVENT_WEIGHTS = [0.35, 0.25, 0.15, 0.10, 0.08, 0.07]

PAYMENT_METHODS = ["credit_card", "bank_transfer", "wire"]
PAYMENT_METHOD_WEIGHTS = [0.75, 0.18, 0.07]


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE sales_reps (
    rep_id TEXT PRIMARY KEY,
    rep_name TEXT NOT NULL,
    region TEXT NOT NULL,
    team TEXT NOT NULL
);

CREATE TABLE accounts (
    account_id TEXT PRIMARY KEY,
    account_name TEXT NOT NULL,
    industry TEXT NOT NULL,
    region TEXT NOT NULL,
    created_at TEXT NOT NULL,
    owner_rep_id TEXT NOT NULL,
    FOREIGN KEY (owner_rep_id) REFERENCES sales_reps(rep_id)
);

CREATE TABLE plans (
    plan_id TEXT PRIMARY KEY,
    plan_name TEXT NOT NULL,
    monthly_price REAL NOT NULL,
    billing_cycle TEXT NOT NULL,
    is_active INTEGER NOT NULL
);

CREATE TABLE subscriptions (
    subscription_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT,
    status TEXT NOT NULL,
    seats INTEGER NOT NULL,
    mrr_amount REAL NOT NULL,
    FOREIGN KEY (account_id) REFERENCES accounts(account_id),
    FOREIGN KEY (plan_id) REFERENCES plans(plan_id)
);

CREATE TABLE invoices (
    invoice_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    subscription_id TEXT NOT NULL,
    invoice_date TEXT NOT NULL,
    amount REAL NOT NULL,
    status TEXT NOT NULL,
    FOREIGN KEY (account_id) REFERENCES accounts(account_id),
    FOREIGN KEY (subscription_id) REFERENCES subscriptions(subscription_id)
);

CREATE TABLE payments (
    payment_id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL,
    paid_at TEXT NOT NULL,
    amount REAL NOT NULL,
    payment_method TEXT NOT NULL,
    FOREIGN KEY (invoice_id) REFERENCES invoices(invoice_id)
);

CREATE TABLE product_events (
    event_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    FOREIGN KEY (account_id) REFERENCES accounts(account_id)
);

CREATE TABLE churn_events (
    churn_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    churned_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    mrr_lost REAL NOT NULL,
    FOREIGN KEY (account_id) REFERENCES accounts(account_id)
);

CREATE INDEX idx_subscriptions_account ON subscriptions(account_id);
CREATE INDEX idx_subscriptions_dates ON subscriptions(start_date, end_date);
CREATE INDEX idx_invoices_account_date ON invoices(account_id, invoice_date);
CREATE INDEX idx_payments_invoice ON payments(invoice_id);
CREATE INDEX idx_events_account_time ON product_events(account_id, occurred_at);
CREATE INDEX idx_churn_account_time ON churn_events(account_id, churned_at);
"""


def add_months(value: date, months: int) -> date:
    month_index = value.year * 12 + (value.month - 1) + months
    year, month = divmod(month_index, 12)
    return date(year, month + 1, 1)


def month_starts(start: date, end: date) -> list[date]:
    values = []
    current = date(start.year, start.month, 1)
    while current <= end:
        values.append(current)
        current = add_months(current, 1)
    return values


def month_end(value: date) -> date:
    return add_months(value, 1) - timedelta(days=1)


def iso(value: date | datetime) -> str:
    if isinstance(value, datetime):
        return value.replace(microsecond=0).isoformat(sep=" ")
    return value.isoformat()


def random_date_between(rng: random.Random, start: date, end: date) -> date:
    if end < start:
        return start
    return start + timedelta(days=rng.randint(0, (end - start).days))


def random_datetime_in_month(rng: random.Random, month: date) -> datetime:
    last_day = month_end(month)
    day = random_date_between(rng, month, last_day)
    return datetime.combine(day, time(rng.randint(7, 22), rng.randint(0, 59)))


def weighted_choice(rng: random.Random, values: list[Any], weights: list[float]) -> Any:
    return rng.choices(values, weights=weights, k=1)[0]


def plan_seats(rng: random.Random, plan_id: str) -> int:
    low, high = PLAN_SEAT_RANGES[plan_id]
    return rng.randint(low, high)


def mrr_for(plan_id: str, seats: int) -> float:
    base = float(PLAN_BY_ID[plan_id]["monthly_price"])
    extra_seats = max(0, seats - INCLUDED_SEATS)
    return round(base + extra_seats * EXTRA_SEAT_PRICE, 2)


def next_plan(plan_id: str, direction: int) -> str:
    index = PLAN_ORDER.index(plan_id)
    return PLAN_ORDER[max(0, min(len(PLAN_ORDER) - 1, index + direction))]


def build_reps(rng: random.Random, count: int) -> list[dict[str, Any]]:
    reps = []
    for index in range(1, count + 1):
        reps.append(
            {
                "rep_id": f"REP-{index:03d}",
                "rep_name": f"Sales Rep {index:02d}",
                "region": REGIONS[(index - 1) % len(REGIONS)],
                "team": "Enterprise" if index % 4 == 0 else "Commercial",
            }
        )
    rng.shuffle(reps)
    return reps


def build_accounts(
    rng: random.Random,
    count: int,
    reps: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    reps_by_region: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rep in reps:
        reps_by_region[rep["region"]].append(rep)

    accounts = []
    pre_window_count = int(count * 0.4)

    for index in range(1, count + 1):
        if index <= pre_window_count:
            created_at = random_date_between(
                rng,
                date(2023, 10, 1),
                WINDOW_START - timedelta(days=1),
            )
        else:
            created_at = random_date_between(
                rng,
                WINDOW_START,
                date(2026, 6, 30),
            )

        region = weighted_choice(rng, REGIONS, REGION_WEIGHTS)
        rep = rng.choice(reps_by_region[region])
        industry = rng.choice(INDUSTRIES)

        accounts.append(
            {
                "account_id": f"ACC-{index:04d}",
                "account_name": f"{industry} {region} Account {index:03d}",
                "industry": industry,
                "region": region,
                "created_at": created_at.isoformat(),
                "owner_rep_id": rep["rep_id"],
            }
        )

    return accounts


def make_subscription(
    subscription_id: str,
    account_id: str,
    plan_id: str,
    start_date: date,
    seats: int,
    status: str = "active",
) -> dict[str, Any]:
    return {
        "subscription_id": subscription_id,
        "account_id": account_id,
        "plan_id": plan_id,
        "start_date": start_date.isoformat(),
        "end_date": None,
        "status": status,
        "seats": seats,
        "mrr_amount": mrr_for(plan_id, seats),
    }


def build_initial_subscriptions(
    rng: random.Random,
    accounts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    subscriptions = []
    for index, account in enumerate(accounts, start=1):
        created_at = date.fromisoformat(account["created_at"])
        plan_id = weighted_choice(rng, PLAN_ORDER, PLAN_WEIGHTS)

        if created_at < WINDOW_START:
            earliest_start = max(created_at, WINDOW_START - timedelta(days=180))
            start_date = random_date_between(rng, earliest_start, WINDOW_START)
        else:
            start_date = created_at + timedelta(days=rng.randint(0, 14))

        subscriptions.append(
            make_subscription(
                subscription_id=f"SUB-{index:05d}",
                account_id=account["account_id"],
                plan_id=plan_id,
                start_date=start_date,
                seats=plan_seats(rng, plan_id),
            )
        )

    return subscriptions


def churn_probability(
    *,
    month: date,
    account: dict[str, Any],
    subscription: dict[str, Any],
) -> float:
    plan_id = subscription["plan_id"]
    region = account["region"]
    start_date = date.fromisoformat(subscription["start_date"])
    age_days = (month_end(month) - start_date).days

    base = 0.006
    if plan_id == "plan_starter":
        base = 0.010
    elif plan_id == "plan_growth":
        base = 0.008
    elif plan_id == "plan_pro":
        base = 0.006
    elif plan_id == "plan_business":
        base = 0.004
    elif plan_id == "plan_enterprise":
        base = 0.003

    if age_days < 60:
        base *= 0.3
    elif age_days < 120:
        base *= 0.6

    # Inject a regional churn spike for the anomaly-detection demo.
    if month == date(2026, 7, 1) and region == "APAC":
        base *= 5.0

    # Inject a late-window revenue drop for attribution analysis.
    if month == date(2026, 9, 1) and plan_id in {"plan_business", "plan_enterprise"}:
        base *= 4.0

    return min(base, 0.35)


def build_dataset(
    *,
    seed: int,
    account_count: int,
    rep_count: int,
) -> dict[str, list[dict[str, Any]]]:
    rng = random.Random(seed)
    reps = build_reps(rng, rep_count)
    accounts = build_accounts(rng, account_count, reps)
    subscriptions = build_initial_subscriptions(rng, accounts)
    account_by_id = {account["account_id"]: account for account in accounts}

    active = {subscription["account_id"]: subscription for subscription in subscriptions}
    invoices: list[dict[str, Any]] = []
    payments: list[dict[str, Any]] = []
    product_events: list[dict[str, Any]] = []
    churn_events: list[dict[str, Any]] = []

    invoice_counter = 0
    payment_counter = 0
    event_counter = 0
    churn_counter = 0
    subscription_counter = len(subscriptions)
    monthly_mrr: list[dict[str, Any]] = []

    for month in month_starts(WINDOW_START, WINDOW_END):
        last_day = month_end(month)
        month_key = month.strftime("%Y-%m")

        active_at_start = {
            account_id: subscription
            for account_id, subscription in active.items()
            if date.fromisoformat(subscription["start_date"]) <= month
        }

        # Invoices and product events are generated from the active base at
        # month start. This keeps the event stream simple and reproducible.
        for account_id, subscription in list(active_at_start.items()):
            invoice_counter += 1
            invoice_id = f"INV-{month_key.replace('-', '')}-{invoice_counter:05d}"
            is_paid = rng.random() < 0.92
            invoice_status = "paid" if is_paid else "open"
            amount = float(subscription["mrr_amount"])

            invoices.append(
                {
                    "invoice_id": invoice_id,
                    "account_id": account_id,
                    "subscription_id": subscription["subscription_id"],
                    "invoice_date": month.isoformat(),
                    "amount": amount,
                    "status": invoice_status,
                }
            )

            if is_paid:
                payment_counter += 1
                payments.append(
                    {
                        "payment_id": f"PAY-{payment_counter:06d}",
                        "invoice_id": invoice_id,
                        "paid_at": (month + timedelta(days=rng.randint(0, 12))).isoformat(),
                        "amount": amount,
                        "payment_method": weighted_choice(
                            rng, PAYMENT_METHODS, PAYMENT_METHOD_WEIGHTS
                        ),
                    }
                )

            event_count = rng.randint(4, 14)
            for _ in range(event_count):
                event_counter += 1
                product_events.append(
                    {
                        "event_id": f"EVT-{event_counter:07d}",
                        "account_id": account_id,
                        "event_type": weighted_choice(
                            rng, PRODUCT_EVENTS, PRODUCT_EVENT_WEIGHTS
                        ),
                        "occurred_at": iso(random_datetime_in_month(rng, month)),
                    }
                )

        forced_churn_accounts: set[str] = set()

        # Force a visible APAC churn spike for the anomaly-detection demo.
        if month == date(2026, 7, 1):
            apac_candidates = sorted(
                (
                    (account_id, subscription)
                    for account_id, subscription in active.items()
                    if account_by_id[account_id]["region"] == "APAC"
                    and date.fromisoformat(subscription["start_date"]) <= month
                ),
                key=lambda item: item[1]["mrr_amount"],
                reverse=True,
            )
            forced_churn_accounts = {
                account_id for account_id, _ in apac_candidates[:6]
            }

        if month == date(2026, 9, 1):
            enterprise_candidates = sorted(
                (
                    (account_id, subscription)
                    for account_id, subscription in active.items()
                    if subscription["plan_id"] == "plan_enterprise"
                    and date.fromisoformat(subscription["start_date"]) <= month
                ),
                key=lambda item: item[1]["mrr_amount"],
                reverse=True,
            )
            forced_churn_accounts.update(
                account_id for account_id, _ in enterprise_candidates[:5]
            )

        for account_id, subscription in list(active.items()):
            start_date = date.fromisoformat(subscription["start_date"])
            if start_date > last_day:
                continue

            account = account_by_id[account_id]
            probability = churn_probability(
                month=month,
                account=account,
                subscription=subscription,
            )
            if account_id in forced_churn_accounts:
                probability = 1.0

            if rng.random() < probability:
                churn_day = random_date_between(
                    rng,
                    max(month, start_date + timedelta(days=1)),
                    last_day,
                )
                subscription["end_date"] = churn_day.isoformat()
                subscription["status"] = "cancelled"
                churn_counter += 1
                churn_events.append(
                    {
                        "churn_id": f"CHR-{churn_counter:05d}",
                        "account_id": account_id,
                        "churned_at": churn_day.isoformat(),
                        "reason": weighted_choice(
                            rng, CHURN_REASONS, CHURN_REASON_WEIGHTS
                        ),
                        "mrr_lost": float(subscription["mrr_amount"]),
                    }
                )
                del active[account_id]
                continue

            age_days = (last_day - start_date).days
            if age_days < 90:
                continue

            change_roll = rng.random()
            if change_roll >= 0.03:
                continue

            direction = 1 if change_roll < 0.02 else -1
            new_plan_id = next_plan(subscription["plan_id"], direction)
            old_seats = int(subscription["seats"])
            if new_plan_id == subscription["plan_id"]:
                new_seats = max(2, old_seats + (rng.randint(5, 15) if direction > 0 else -rng.randint(2, 5)))
            else:
                new_seats = plan_seats(rng, new_plan_id)

            change_day = random_date_between(
                rng,
                max(month, start_date + timedelta(days=1)),
                last_day,
            )
            if change_day <= start_date:
                continue

            subscription["end_date"] = (change_day - timedelta(days=1)).isoformat()
            subscription["status"] = "upgraded" if direction > 0 else "downgraded"

            subscription_counter += 1
            replacement = make_subscription(
                subscription_id=f"SUB-{subscription_counter:05d}",
                account_id=account_id,
                plan_id=new_plan_id,
                start_date=change_day,
                seats=new_seats,
            )
            subscriptions.append(replacement)
            active[account_id] = replacement

        mrr_total = sum(
            float(subscription["mrr_amount"])
            for subscription in active.values()
            if date.fromisoformat(subscription["start_date"]) <= last_day
        )
        monthly_mrr.append(
            {
                "month": month_key,
                "active_accounts": sum(
                    1
                    for subscription in active.values()
                    if date.fromisoformat(subscription["start_date"]) <= last_day
                ),
                "mrr": round(mrr_total, 2),
                "arr": round(mrr_total * 12, 2),
            }
        )

    return {
        "sales_reps": reps,
        "accounts": accounts,
        "plans": PLANS,
        "subscriptions": subscriptions,
        "invoices": invoices,
        "payments": payments,
        "product_events": product_events,
        "churn_events": churn_events,
        "monthly_mrr": monthly_mrr,
    }


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_sqlite(
    db_path: Path,
    tables: dict[str, list[dict[str, Any]]],
) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    connection = sqlite3.connect(db_path)
    try:
        connection.executescript(SCHEMA_SQL)
        for table_name, rows in tables.items():
            if table_name == "monthly_mrr" or not rows:
                continue
            columns = list(rows[0].keys())
            placeholders = ", ".join("?" for _ in columns)
            column_sql = ", ".join(columns)
            connection.executemany(
                f"INSERT INTO {table_name} ({column_sql}) VALUES ({placeholders})",
                [[row[column] for column in columns] for row in rows],
            )
        connection.commit()
    finally:
        connection.close()


def build_summary(
    tables: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    row_counts = {
        table_name: len(rows)
        for table_name, rows in tables.items()
        if table_name != "monthly_mrr"
    }
    monthly_mrr = tables["monthly_mrr"]
    latest = monthly_mrr[-1]
    previous = monthly_mrr[-2] if len(monthly_mrr) > 1 else latest
    churn_by_reason = Counter(
        row["reason"] for row in tables["churn_events"]
    )
    return {
        "row_counts": row_counts,
        "latest_month": latest,
        "previous_month": previous,
        "latest_mrr_change": round(latest["mrr"] - previous["mrr"], 2),
        "churn_events_by_reason": dict(sorted(churn_by_reason.items())),
        "monthly_mrr": monthly_mrr,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate a deterministic synthetic SaaS revenue dataset."
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--accounts", type=int, default=200)
    parser.add_argument("--reps", type=int, default=20)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--summary-path", type=Path, default=DEFAULT_SUMMARY_PATH)
    args = parser.parse_args()

    tables = build_dataset(
        seed=args.seed,
        account_count=args.accounts,
        rep_count=args.reps,
    )

    csv_fields = {
        "sales_reps": ["rep_id", "rep_name", "region", "team"],
        "accounts": [
            "account_id",
            "account_name",
            "industry",
            "region",
            "created_at",
            "owner_rep_id",
        ],
        "plans": ["plan_id", "plan_name", "monthly_price", "billing_cycle", "is_active"],
        "subscriptions": [
            "subscription_id",
            "account_id",
            "plan_id",
            "start_date",
            "end_date",
            "status",
            "seats",
            "mrr_amount",
        ],
        "invoices": [
            "invoice_id",
            "account_id",
            "subscription_id",
            "invoice_date",
            "amount",
            "status",
        ],
        "payments": ["payment_id", "invoice_id", "paid_at", "amount", "payment_method"],
        "product_events": ["event_id", "account_id", "event_type", "occurred_at"],
        "churn_events": ["churn_id", "account_id", "churned_at", "reason", "mrr_lost"],
    }

    for table_name, fieldnames in csv_fields.items():
        write_csv(
            args.raw_dir / f"{table_name}.csv",
            tables[table_name],
            fieldnames,
        )

    write_sqlite(args.db_path, tables)
    summary = build_summary(tables)
    args.summary_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print("Generated SaaS dataset")
    print(f"  seed: {args.seed}")
    print(f"  accounts: {args.accounts}")
    print(f"  raw_dir: {args.raw_dir}")
    print(f"  db_path: {args.db_path}")
    print(f"  summary_path: {args.summary_path}")
    print("Row counts:")
    for table_name, count in summary["row_counts"].items():
        print(f"  {table_name}: {count}")
    print(
        "Latest MRR: "
        f"{summary['latest_month']['mrr']:.2f} "
        f"({summary['latest_month']['month']}), "
        f"change vs previous: {summary['latest_mrr_change']:.2f}"
    )


if __name__ == "__main__":
    main()
