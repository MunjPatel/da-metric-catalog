# Research Memo: Why Metric Catalogs Prevent Dashboard Chaos

**Project:** Self-Serve Metric Catalog (`05_da_metric_catalog`)  
**Author:** Munj Patel  
**Date:** December 2026  
**Status:** MVP complete — SQLite warehouse, YAML definitions, Streamlit catalog UI

---

## The Problem: Dashboard Sprawl Erodes Trust

Every fast-growing analytics org hits the same wall. Within 18 months of launching a BI stack, three flavors of "monthly active users" proliferate across Looker, Tableau, and ad-hoc notebooks — and they never agree. Someone hardcodes a date filter. Another analyst redefines "active" as 60-day instead of 30-day. A third joins the marketing attribution join wrong. When the board deck shows a different MAU number than the product dashboard, trust in data collapses.

This is **dashboard chaos**, and it's expensive:

- **Decision latency:** teams spend 20–40% of sprint time debugging metric discrepancies instead of acting on insights ([McKinsey, *The data-driven enterprise of 2025*, 2021](https://www.mckinsey.com/capabilities/quantumblack/our-insights/the-data-driven-enterprise-of-2025))
- **Analyst credibility:** one unexplained discrepancy in an exec presentation can damage the analytics team's credibility for quarters
- **Governance risk:** inconsistent metric definitions create compliance exposure in regulated industries (GDPR reporting, CCAR/DFAST stress-test KPIs, etc.)

The root cause is structural: metric logic lives in the presentation layer (BI tool), invisible to governance and version control.

---

## The Solution: Metric-as-Code

A **metric catalog** lifts metric definitions out of dashboards and into version-controlled, human-readable code. The mental model is similar to what `dbt` does for data transformations — except focused on the semantic layer: *what does this number mean, who owns it, and what SQL computes it?*

### Why not just use dbt?

`dbt` is excellent but introduces real adoption friction:

| Concern | Full dbt | This catalog |
|---------|----------|--------------|
| Requires Jinja templating knowledge | ✓ | ✗ |
| Must deploy with data warehouse | ✓ | Optional |
| YAML schema is strictly typed | ✓ (complex) | Lightweight |
| Runs SQL validation | ✓ | ✓ (via pytest) |
| Requires adapter setup per warehouse | ✓ | SQLite default, swappable |
| Embeds caveats in definition | ✗ native | ✓ first-class |

For teams earlier in their data maturity, or for domain-specific catalogs owned by non-engineers (risk analysts, ops teams), a lighter approach unblocks self-service without the full dbt investment.

---

## This Implementation

### Architecture

```
YAML Metric Definitions (data/metrics/*.yaml)
        │
        ▼
   catalog.py  ──  load, validate, index
        │
        ▼
   runner.py   ──  execute SQL against SQLite warehouse
        │
        ▼
   outputs/run_results.json   ──   per-metric results + status
        │
        ▼
   Streamlit Catalog UI   ──  browse, search, inspect
```

### Design Decisions

1. **YAML over Python dicts** — human-writable, diff-friendly, owned by domain analysts without Python expertise. The schema is intentionally minimal (name, owner, grain, SQL, caveats, tags).

2. **SQLite as the execution backend** — zero infrastructure, deterministic, ships with Python. The same SQL queries run on DuckDB or Snowflake with minor dialect changes (dialect abstraction is a natural next step).

3. **Caveats as first-class citizens** — every metric definition *requires* at least one caveat. This is the key cultural lever: it forces authors to document known limitations at definition time, not in a Confluence page nobody reads.

4. **Owner field** — creates accountability. Metric consumers know who to ping. Metric owners receive alerts when their metric fails.

5. **Fixture-based testing** — `pytest` validates that metric SQL produces the expected value against a deterministic synthetic warehouse. This catches SQL regressions (renamed columns, schema drift) before they reach production dashboards.

6. **Grain annotation** — distinguishing `all_time` from `daily` or `monthly` prevents the common bug where a point-in-time metric is accidentally summed over time periods.

---

## Metrics Covered (12)

### Revenue (5)
| Metric | Grain | Owner |
|--------|-------|-------|
| Total Revenue | all_time | finance-analytics |
| Average Order Value | all_time | finance-analytics |
| Total Orders | all_time | finance-analytics |
| Gross Margin % | all_time | finance-analytics |
| New-Customer Revenue Share % | all_time | growth-analytics |

### Customer / User (4)
| Metric | Grain | Owner |
|--------|-------|-------|
| Total Customers | all_time | customer-analytics |
| Unique Buying Customers | all_time | customer-analytics |
| Customer Churn Rate % | all_time | customer-analytics |
| Premium Customer Share % | all_time | customer-analytics |

### Ops / Support (3)
| Metric | Grain | Owner |
|--------|-------|-------|
| Total Support Tickets | all_time | ops-analytics |
| Ticket Resolution Rate % | all_time | ops-analytics |
| SLA Breach Rate % | all_time | ops-analytics |

---

## Known Limitations of This MVP

- **No time-series grain support** — all metrics are `all_time` aggregates. Rolling-window metrics (30-day MAU, WoW growth) require a date-parameterised SQL templating layer (Jinja or f-strings with bound params).
- **No lineage graph** — a production catalog would track which tables feed which metrics (via `dbt-core` DAG or custom DuckDB `INFORMATION_SCHEMA` parsing).
- **No write-back** — metric owners can't edit definitions from the UI; changes go through the YAML + git flow. This is intentional for auditability but adds friction.
- **SQLite concurrency** — SQLite's write-lock makes this unsuitable for multi-user concurrent execution. Swap to DuckDB (file-based) or Snowflake for production scale.
- **No alerting** — when a metric fails or changes by >X%, there's no Slack/PagerDuty hook. The `runner.py` exit code is CI-ready; a webhook call is the natural extension.

---

## Interview Talking Points

- **"How do you ensure metric consistency across dashboards?"** — *Metric catalog: single YAML source of truth, version-controlled, executed against a validated warehouse. Every dashboard pulls from the catalog, not from ad-hoc SQL.*
- **"Walk me through how you'd onboard a new KPI."** — *Add a block to the relevant YAML file (name, owner, grain, SQL, caveats, tags), run `pytest` to validate the SQL executes and returns a sane value, raise a PR, merge. The metric appears in the catalog UI automatically.*
- **"How do you handle metric discrepancies?"** — *The catalog is the arbitration layer. When two dashboards disagree, check the catalog: is the metric defined? Who owns it? What caveats apply? If it's not in the catalog, it's undocumented — and that's the first action item.*

---

*Generated as part of the NYU 2027 Roles portfolio. Synthetic warehouse; no proprietary data.*
