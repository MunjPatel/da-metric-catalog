"""
run_mvp.py
----------
Orchestrator for the Self-Serve Metric Catalog MVP.

Steps
-----
  1. Build deterministic SQLite warehouse (data/cache/warehouse.db)
  2. Load all YAML metric definitions (data/metrics/*.yaml)
  3. Execute every metric SQL against the warehouse
  4. Write outputs/run_results.json  — per-metric results
  5. Write data/fixtures/expected_results.json  — becomes ground-truth for tests
  6. Write outputs/meta.json  — summary stats
  7. Print a colour-coded ASCII summary table

Usage
-----
  python scripts/run_mvp.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent.parent))   # projects/ root (shared lives here)
sys.path.insert(0, str(ROOT / "src"))

from warehouse import build_warehouse, warehouse_stats  # noqa: E402
from catalog import load_metrics  # noqa: E402
from runner import run_all, results_summary, save_results, save_fixtures  # noqa: E402

DB_PATH = ROOT / "data" / "cache" / "warehouse.db"
FIXTURE_PATH = ROOT / "data" / "fixtures" / "expected_results.json"
RESULTS_PATH = ROOT / "outputs" / "run_results.json"
META_PATH = ROOT / "outputs" / "meta.json"

# ANSI colours
_GRN = "\033[92m"
_RED = "\033[91m"
_YLW = "\033[93m"
_RST = "\033[0m"


def _status_color(status: str) -> str:
    return {
        "passed": f"{_GRN}PASS{_RST}",
        "failed": f"{_RED}FAIL{_RST}",
        "fixture_mismatch": f"{_YLW}MISMATCH{_RST}",
    }.get(status, status)


def main() -> None:
    print("\n── Metric Catalog MVP ──────────────────────────────────────────")

    # 1. Build warehouse
    print("  [1/5] Building warehouse …", end=" ", flush=True)
    conn = build_warehouse(DB_PATH)
    stats = warehouse_stats(conn)
    print(f"done  ({stats})")

    # 2. Load metrics
    print("  [2/5] Loading metric definitions …", end=" ", flush=True)
    metrics = load_metrics()
    print(f"done  ({len(metrics)} metrics loaded)")

    # 3. Run metrics (no fixtures yet on first pass)
    print("  [3/5] Executing metrics …", end=" ", flush=True)
    results = run_all(conn, metrics, fixtures=None)
    conn.close()
    summary = results_summary(results)
    print(f"done  ({summary['passed']}/{summary['total']} passed)")

    # 4. Save outputs
    print("  [4/5] Saving outputs …", end=" ", flush=True)
    save_results(results, RESULTS_PATH)
    save_fixtures(results, FIXTURE_PATH)
    print("done")

    # 5. Write meta.json
    print("  [5/5] Writing meta.json …", end=" ", flush=True)
    meta = {
        "project": "Self-Serve Metric Catalog",
        "n_metrics": len(metrics),
        "n_tables": 3,
        "n_rows_total": sum(stats.values()),
        "warehouse_rows": stats,
        "last_run": datetime.now(tz=timezone.utc).isoformat(),
        "metrics_passed": summary["passed"],
        "metrics_failed": summary["failed"],
        "metrics_fixture_mismatch": summary["fixture_mismatch"],
        "pass_rate": summary["pass_rate"],
        "warehouse_engine": "SQLite",
        "fixture_path": str(FIXTURE_PATH),
        "note": (
            "dbt-ish self-serve metric catalog: YAML definitions → SQLite runner → "
            "Streamlit catalog UI. Prevents dashboard chaos by centralising metric SQL, "
            "caveats, and ownership in one place."
        ),
    }
    META_PATH.parent.mkdir(parents=True, exist_ok=True)
    META_PATH.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("done")

    # 6. Print table
    print()
    print(f"  {'Metric':<40} {'Value':>14}  {'Unit':<6}  Status")
    print("  " + "─" * 72)
    for r in results:
        val_str = f"{r['value']:,.2f}" if r["value"] is not None else "N/A"
        unit = r.get("unit", "")
        status_str = _status_color(r["status"])
        err = f"  ← {r['error']}" if r.get("error") else ""
        print(f"  {r['label']:<40} {val_str:>14}  {unit:<6}  {status_str}{err}")

    print()
    print(f"  TOTAL {summary['total']} metrics | "
          f"{summary['passed']} passed | "
          f"{summary['failed']} failed | "
          f"{summary['fixture_mismatch']} fixture_mismatch")
    print(f"\n  Outputs  → {RESULTS_PATH}")
    print(f"  Fixtures → {FIXTURE_PATH}")
    print(f"  Meta     → {META_PATH}")
    print("────────────────────────────────────────────────────────────────\n")

    if summary["failed"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
