"""
runner.py
---------
Executes each metric's SQL against the SQLite warehouse, records results,
and optionally validates against fixture expected values.

Result schema (per metric)
--------------------------
{
    "name":        str,
    "label":       str,
    "value":       float | None,
    "status":      "passed" | "failed" | "fixture_mismatch",
    "error":       str | None,
    "fixture_key": str,
    "run_ts":      str (ISO-8601),
}
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TOLERANCE = 1e-4  # absolute tolerance for float fixture comparison


def _run_one(
    conn: sqlite3.Connection,
    metric: dict[str, Any],
    fixtures: dict[str, float] | None,
) -> dict[str, Any]:
    name = metric["name"]
    sql = metric["sql"].strip()
    run_ts = datetime.now(tz=timezone.utc).isoformat()
    try:
        row = conn.execute(sql).fetchone()
        if row is None or row[0] is None:
            return {
                "name": name,
                "label": metric["label"],
                "value": None,
                "status": "failed",
                "error": "Query returned no rows / NULL value",
                "fixture_key": metric["fixture_key"],
                "run_ts": run_ts,
                "unit": metric.get("unit", ""),
            }
        value = float(row[0])
        status = "passed"
        error = None

        if fixtures is not None:
            fkey = metric["fixture_key"]
            if fkey in fixtures:
                expected = float(fixtures[fkey])
                if abs(value - expected) > TOLERANCE:
                    status = "fixture_mismatch"
                    error = f"Expected {expected}, got {value} (Δ={value - expected:.6g})"

        return {
            "name": name,
            "label": metric["label"],
            "value": value,
            "status": status,
            "error": error,
            "fixture_key": metric["fixture_key"],
            "run_ts": run_ts,
            "unit": metric.get("unit", ""),
        }
    except Exception as exc:
        return {
            "name": name,
            "label": metric["label"],
            "value": None,
            "status": "failed",
            "error": str(exc),
            "fixture_key": metric["fixture_key"],
            "run_ts": run_ts,
            "unit": metric.get("unit", ""),
        }


def run_all(
    conn: sqlite3.Connection,
    metrics: list[dict[str, Any]],
    fixtures: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Execute all metrics and return result list."""
    return [_run_one(conn, m, fixtures) for m in metrics]


def results_summary(results: list[dict]) -> dict:
    total = len(results)
    passed = sum(1 for r in results if r["status"] == "passed")
    failed = sum(1 for r in results if r["status"] == "failed")
    mismatch = sum(1 for r in results if r["status"] == "fixture_mismatch")
    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "fixture_mismatch": mismatch,
        "pass_rate": round(passed / total, 4) if total else 0.0,
    }


def save_results(results: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=2), encoding="utf-8")


def load_results(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_fixtures(results: list[dict], path: Path) -> None:
    """Write a fixture file keyed by fixture_key → value."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fixtures = {
        r["fixture_key"]: r["value"]
        for r in results
        if r["value"] is not None
    }
    path.write_text(json.dumps(fixtures, indent=2), encoding="utf-8")


def load_fixtures(path: Path) -> dict[str, float]:
    return json.loads(path.read_text(encoding="utf-8"))
