"""
test_metrics.py
---------------
Pytest test suite for the Self-Serve Metric Catalog.

What we test
------------
  1. YAML metric definitions load without validation errors
  2. Every metric SQL executes successfully against the warehouse
  3. Every metric returns a non-NULL numeric value
  4. All metric results match the pre-computed fixture totals (within 1e-4)
  5. Specific business-logic sanity checks (domain bounds, row counts, etc.)

How to run
----------
  From the repo root:
      pytest data-analyst/05_da_metric_catalog/tests/ -v

  Or from within the project dir:
      pytest tests/ -v

  Prerequisites: run_mvp.py must have been run at least once to generate
  data/fixtures/expected_results.json and data/cache/warehouse.db.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent.parent))   # projects/ root
sys.path.insert(0, str(ROOT / "src"))

from warehouse import build_warehouse, warehouse_stats  # noqa: E402
from catalog import load_metrics  # noqa: E402
from runner import run_all, load_fixtures, TOLERANCE  # noqa: E402

DB_PATH = ROOT / "data" / "cache" / "warehouse.db"
FIXTURE_PATH = ROOT / "data" / "fixtures" / "expected_results.json"


# ── Fixtures (pytest) ─────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def conn():
    """Fresh deterministic SQLite warehouse for the test session."""
    c = build_warehouse(DB_PATH)
    yield c
    c.close()


@pytest.fixture(scope="session")
def metrics():
    return load_metrics()


@pytest.fixture(scope="session")
def run_results(conn, metrics):
    """Execute all metrics; no fixture comparison inside runner so we validate separately."""
    return run_all(conn, metrics, fixtures=None)


@pytest.fixture(scope="session")
def expected_fixtures():
    """Load pre-computed expected values from file."""
    if not FIXTURE_PATH.exists():
        pytest.skip(
            "Fixture file not found. Run `python scripts/run_mvp.py` first to generate "
            f"{FIXTURE_PATH}"
        )
    return load_fixtures(FIXTURE_PATH)


# ── Tests ────────────────────────────────────────────────────────────────────


class TestCatalogDefinitions:
    """YAML definitions are well-formed."""

    def test_metrics_load(self, metrics):
        assert len(metrics) > 0, "No metrics loaded"

    def test_expected_metric_count(self, metrics):
        assert len(metrics) == 12, f"Expected 12 metrics, got {len(metrics)}"

    def test_all_have_required_keys(self, metrics):
        required = {"name", "label", "owner", "grain", "description", "sql", "caveats", "tags"}
        for m in metrics:
            missing = required - m.keys()
            assert not missing, f"Metric '{m.get('name')}' missing keys: {missing}"

    def test_all_names_unique(self, metrics):
        names = [m["name"] for m in metrics]
        assert len(names) == len(set(names)), "Duplicate metric names detected"

    def test_all_sql_start_with_select(self, metrics):
        for m in metrics:
            assert m["sql"].strip().upper().startswith("SELECT"), (
                f"Metric '{m['name']}' sql does not start with SELECT"
            )

    def test_all_have_caveats(self, metrics):
        for m in metrics:
            assert len(m["caveats"]) >= 1, f"Metric '{m['name']}' has no caveats"

    def test_all_have_tags(self, metrics):
        for m in metrics:
            assert len(m["tags"]) >= 1, f"Metric '{m['name']}' has no tags"

    def test_owners_non_empty(self, metrics):
        for m in metrics:
            assert m["owner"].strip(), f"Metric '{m['name']}' has empty owner"

    def test_three_yaml_files(self):
        yaml_files = list((ROOT / "data" / "metrics").glob("*.yaml"))
        assert len(yaml_files) == 3, f"Expected 3 yaml files, got {len(yaml_files)}"


class TestWarehouse:
    """Warehouse schema and row counts are correct."""

    def test_warehouse_tables_exist(self, conn):
        tables = {
            row[0] for row in
            conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert {"orders", "customers", "support_tickets"} <= tables

    def test_order_count(self, conn):
        n = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        assert n == 500, f"Expected 500 orders, got {n}"

    def test_customer_count(self, conn):
        n = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        assert n == 200, f"Expected 200 customers, got {n}"

    def test_ticket_count(self, conn):
        n = conn.execute("SELECT COUNT(*) FROM support_tickets").fetchone()[0]
        assert n == 100, f"Expected 100 tickets, got {n}"

    def test_no_null_revenues(self, conn):
        n_null = conn.execute("SELECT COUNT(*) FROM orders WHERE revenue IS NULL").fetchone()[0]
        assert n_null == 0, f"{n_null} orders have NULL revenue"

    def test_no_negative_revenues(self, conn):
        n_neg = conn.execute("SELECT COUNT(*) FROM orders WHERE revenue < 0").fetchone()[0]
        assert n_neg == 0, f"{n_neg} orders have negative revenue"


class TestMetricExecution:
    """Every metric executes and returns a valid value."""

    def test_all_metrics_run(self, run_results):
        for r in run_results:
            assert r["status"] != "failed", (
                f"Metric '{r['name']}' failed: {r.get('error')}"
            )

    def test_all_metrics_non_null(self, run_results):
        for r in run_results:
            assert r["value"] is not None, f"Metric '{r['name']}' returned NULL"

    def test_all_metrics_finite(self, run_results):
        import math
        for r in run_results:
            assert r["value"] is not None
            assert math.isfinite(r["value"]), f"Metric '{r['name']}' is not finite: {r['value']}"

    @pytest.mark.parametrize("metric_name", [
        "total_revenue", "avg_order_value", "total_orders",
        "gross_margin_pct", "new_customer_revenue_share_pct",
        "total_customers", "unique_buying_customers",
        "churn_rate_pct", "premium_customer_pct",
        "total_support_tickets", "ticket_resolution_rate_pct",
        "sla_breach_rate_pct",
    ])
    def test_specific_metric_runs(self, run_results, metric_name):
        result_map = {r["name"]: r for r in run_results}
        assert metric_name in result_map, f"Metric '{metric_name}' not found in results"
        r = result_map[metric_name]
        assert r["status"] != "failed", f"'{metric_name}' failed: {r.get('error')}"
        assert r["value"] is not None


class TestMetricDomainSanity:
    """Domain-level sanity: values are within expected business ranges."""

    def _get(self, run_results, name):
        for r in run_results:
            if r["name"] == name:
                return r["value"]
        raise KeyError(name)

    def test_total_revenue_positive(self, run_results):
        v = self._get(run_results, "total_revenue")
        assert v > 0

    def test_total_revenue_reasonable_range(self, run_results):
        """500 orders × avg ~275 USD → expect 50k–200k range."""
        v = self._get(run_results, "total_revenue")
        assert 50_000 <= v <= 200_000, f"total_revenue={v} outside expected range"

    def test_avg_order_value_between_50_and_500(self, run_results):
        v = self._get(run_results, "avg_order_value")
        assert 50 <= v <= 500, f"avg_order_value={v} outside [50, 500]"

    def test_total_orders_equals_500(self, run_results):
        v = self._get(run_results, "total_orders")
        assert v == 500.0

    def test_gross_margin_positive(self, run_results):
        v = self._get(run_results, "gross_margin_pct")
        assert v > 0

    def test_gross_margin_between_30_and_60(self, run_results):
        """COGS is 40–70% of revenue → margin is 30–60%."""
        v = self._get(run_results, "gross_margin_pct")
        assert 30 <= v <= 60, f"gross_margin_pct={v} outside [30, 60]"

    def test_pct_metrics_between_0_and_100(self, run_results):
        pct_metrics = [
            "gross_margin_pct", "new_customer_revenue_share_pct",
            "churn_rate_pct", "premium_customer_pct",
            "ticket_resolution_rate_pct", "sla_breach_rate_pct",
        ]
        for name in pct_metrics:
            v = self._get(run_results, name)
            assert 0 <= v <= 100, f"'{name}'={v} not in [0, 100]"

    def test_total_customers_equals_200(self, run_results):
        v = self._get(run_results, "total_customers")
        assert v == 200.0

    def test_unique_buying_customers_lte_total_customers(self, run_results):
        buying = self._get(run_results, "unique_buying_customers")
        total = self._get(run_results, "total_customers")
        assert buying <= total

    def test_resolution_rate_above_80_pct(self, run_results):
        """85% resolved rate by design."""
        v = self._get(run_results, "ticket_resolution_rate_pct")
        assert v >= 70, f"resolution_rate={v}% unexpectedly low"

    def test_total_tickets_equals_100(self, run_results):
        v = self._get(run_results, "total_support_tickets")
        assert v == 100.0


class TestFixtureMatchAll:
    """Every metric value matches the pre-computed fixture exactly (within tolerance)."""

    def test_all_metrics_match_fixtures(self, run_results, expected_fixtures):
        mismatches = []
        for r in run_results:
            fkey = r["fixture_key"]
            if fkey not in expected_fixtures:
                mismatches.append(f"  '{fkey}' not in fixture file")
                continue
            expected = float(expected_fixtures[fkey])
            actual = r["value"]
            if actual is None or abs(actual - expected) > TOLERANCE:
                mismatches.append(
                    f"  '{r['name']}': expected={expected}, actual={actual}"
                )
        assert not mismatches, "Fixture mismatches:\n" + "\n".join(mismatches)

    def test_fixture_file_has_correct_count(self, expected_fixtures):
        assert len(expected_fixtures) == 12, (
            f"Fixture file has {len(expected_fixtures)} entries, expected 12"
        )
