"""
warehouse.py
------------
Builds a deterministic synthetic SQLite warehouse used as the metric execution backend.
Seed=42 everywhere — same data on every run.

Tables
------
  orders          : transactional revenue table (500 rows)
  customers       : customer dimension with segment / churn (200 rows)
  support_tickets : ops table for SLA / resolution metrics (100 rows)
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

RNG = np.random.default_rng(42)
N_CUSTOMERS = 200
N_ORDERS = 500
N_TICKETS = 100

SEGMENTS = ["standard", "premium", "enterprise"]
SEG_PROBS = [0.60, 0.30, 0.10]
CHANNELS = ["organic", "paid_search", "email", "referral"]


def _build_customers() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    customer_ids = [f"C{i:04d}" for i in range(1, N_CUSTOMERS + 1)]
    segments = rng.choice(SEGMENTS, size=N_CUSTOMERS, p=SEG_PROBS)
    churned = rng.random(N_CUSTOMERS) < 0.15  # ~15 % churn rate
    acq_cost = rng.uniform(50, 500, N_CUSTOMERS).round(2)
    days_ago = rng.integers(30, 730, N_CUSTOMERS)
    base_date = pd.Timestamp("2026-12-05")
    acquired_dates = [(base_date - pd.Timedelta(days=int(d))).date().isoformat() for d in days_ago]
    return pd.DataFrame(
        {
            "customer_id": customer_ids,
            "segment": segments,
            "acquired_date": acquired_dates,
            "acquisition_cost": acq_cost,
            "churned": churned.astype(int),
        }
    )


def _build_orders(customers: pd.DataFrame) -> pd.DataFrame:
    rng = np.random.default_rng(1337)
    order_ids = [f"O{i:05d}" for i in range(1, N_ORDERS + 1)]
    customer_ids = rng.choice(customers["customer_id"].values, size=N_ORDERS)
    revenue = rng.uniform(50, 500, N_ORDERS).round(2)
    cogs_pct = rng.uniform(0.40, 0.70, N_ORDERS)
    cogs = (revenue * cogs_pct).round(2)
    is_new = (rng.random(N_ORDERS) < 0.30).astype(int)
    channels = rng.choice(CHANNELS, size=N_ORDERS)
    base_date = pd.Timestamp("2026-12-05")
    days_ago = rng.integers(0, 365, N_ORDERS)
    order_dates = [(base_date - pd.Timedelta(days=int(d))).date().isoformat() for d in days_ago]
    return pd.DataFrame(
        {
            "order_id": order_ids,
            "customer_id": customer_ids,
            "order_date": order_dates,
            "revenue": revenue,
            "cogs": cogs,
            "is_new_customer": is_new,
            "channel": channels,
        }
    )


def _build_support_tickets(customers: pd.DataFrame) -> pd.DataFrame:
    rng = np.random.default_rng(2024)
    ticket_ids = [f"T{i:04d}" for i in range(1, N_TICKETS + 1)]
    customer_ids = rng.choice(customers["customer_id"].values, size=N_TICKETS)
    sla_hours = rng.choice([24, 48, 72], size=N_TICKETS)
    resolved = (rng.random(N_TICKETS) < 0.85).astype(int)
    resolved_hours = rng.uniform(1, 120, N_TICKETS).round(1)
    # Unresolved tickets have NULL resolved_hours in SQLite (use NaN → None)
    resolved_hours_clean = [
        float(h) if resolved[i] else None
        for i, h in enumerate(resolved_hours)
    ]
    base_date = pd.Timestamp("2026-12-05")
    days_ago = rng.integers(0, 180, N_TICKETS)
    created_dates = [(base_date - pd.Timedelta(days=int(d))).date().isoformat() for d in days_ago]
    return pd.DataFrame(
        {
            "ticket_id": ticket_ids,
            "customer_id": customer_ids,
            "created_date": created_dates,
            "sla_hours": sla_hours,
            "resolved": resolved,
            "resolved_hours": resolved_hours_clean,
        }
    )


def build_warehouse(db_path: Path) -> sqlite3.Connection:
    """Create (or recreate) the warehouse DB and return an open connection."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(str(db_path))
    customers = _build_customers()
    orders = _build_orders(customers)
    tickets = _build_support_tickets(customers)

    customers.to_sql("customers", conn, index=False, if_exists="replace")
    orders.to_sql("orders", conn, index=False, if_exists="replace")
    tickets.to_sql("support_tickets", conn, index=False, if_exists="replace")
    conn.commit()
    return conn


def get_connection(db_path: Path) -> sqlite3.Connection:
    """Return a connection; build warehouse if DB doesn't exist."""
    if not db_path.exists():
        return build_warehouse(db_path)
    return sqlite3.connect(str(db_path))


def warehouse_stats(conn: sqlite3.Connection) -> dict:
    """Return basic stats about the warehouse."""
    stats = {}
    for table in ("customers", "orders", "support_tickets"):
        stats[f"n_{table}"] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    return stats
