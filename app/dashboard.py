"""
catalog_app.py
--------------
Streamlit catalog UI for the Self-Serve Metric Catalog.

Features
--------
  • Browse all metrics with live search + multi-filter (tag, owner, status)
  • KPI summary row: total / passed / failed counts
  • Metric cards: label, value badge, last-run timestamp, SQL preview, caveats
  • Detail drawer: full metric definition on click
  • Status bar chart: passed/failed distribution
  • Responsive dark theme matching shared.plot_theme

Run
---
  streamlit run app/catalog_app.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent.parent))   # projects/ root
sys.path.insert(0, str(ROOT / "src"))

from shared.plot_theme import COLORS, apply_plotly_theme  # noqa: E402
from catalog import load_metrics, all_tags, all_owners  # noqa: E402
from runner import load_results  # noqa: E402
from warehouse import build_warehouse, get_connection  # noqa: E402

RESULTS_PATH = ROOT / "outputs" / "run_results.json"
DB_PATH = ROOT / "data" / "cache" / "warehouse.db"

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Metric Catalog",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    f"""
    <style>
    .stApp {{ background-color: {COLORS['bg']}; color: {COLORS['text']}; }}
    h1,h2,h3,h4 {{ color: {COLORS['text']} !important; }}
    .metric-card {{
        background: {COLORS['panel']};
        border: 1px solid {COLORS['grid']};
        border-radius: 8px;
        padding: 16px;
        margin-bottom: 12px;
    }}
    .badge-pass  {{ background: {COLORS['good']};   color: #0f1419; border-radius:4px; padding:2px 8px; font-weight:700; }}
    .badge-fail  {{ background: {COLORS['danger']}; color: #0f1419; border-radius:4px; padding:2px 8px; font-weight:700; }}
    .badge-warn  {{ background: {COLORS['warn']};   color: #0f1419; border-radius:4px; padding:2px 8px; font-weight:700; }}
    .badge-na    {{ background: {COLORS['muted']};  color: #0f1419; border-radius:4px; padding:2px 8px; font-weight:700; }}
    .tag-pill {{
        background: {COLORS['grid']};
        color: {COLORS['accent']};
        border-radius: 12px;
        padding: 2px 10px;
        font-size: 0.75rem;
        margin-right: 4px;
        display: inline-block;
    }}
    </style>
    """,
    unsafe_allow_html=True,
)


# ── Data loading ──────────────────────────────────────────────────────────────

@st.cache_data(show_spinner=False)
def _load_all():
    metrics = load_metrics()
    if RESULTS_PATH.exists():
        results = load_results(RESULTS_PATH)
    else:
        # Run metrics on-the-fly if no prior run
        conn = get_connection(DB_PATH)
        from runner import run_all  # noqa: E402
        results = run_all(conn, metrics)
        conn.close()
    # Build lookup
    result_map = {r["name"]: r for r in results}
    # Merge results into metric defs
    merged = []
    for m in metrics:
        r = result_map.get(m["name"], {})
        merged.append({**m, "value": r.get("value"), "status": r.get("status", "never_run"),
                        "run_ts": r.get("run_ts", "—"), "error": r.get("error")})
    return merged


data = _load_all()

# ── Sidebar filters ───────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown(f"### 📊 Metric Catalog")
    st.caption("Self-serve metric docs powered by YAML + SQLite")
    st.divider()

    search = st.text_input("🔍 Search metrics", placeholder="revenue, churn …").lower()

    tag_options = ["(all)"] + all_tags(data)
    selected_tag = st.selectbox("Filter by tag", tag_options)

    owner_options = ["(all)"] + all_owners(data)
    selected_owner = st.selectbox("Filter by owner", owner_options)

    status_options = ["(all)", "passed", "failed", "fixture_mismatch", "never_run"]
    selected_status = st.selectbox("Filter by status", status_options)

    st.divider()
    st.caption(f"**Warehouse:** SQLite  |  `data/cache/warehouse.db`")
    if RESULTS_PATH.exists():
        mtime = RESULTS_PATH.stat().st_mtime
        import datetime
        ts = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
        st.caption(f"**Last run:** {ts}")

# ── Apply filters ─────────────────────────────────────────────────────────────
filtered = data
if search:
    filtered = [
        m for m in filtered
        if search in m["name"] or search in m["label"].lower()
        or search in m["description"].lower()
        or any(search in t for t in m.get("tags", []))
    ]
if selected_tag != "(all)":
    filtered = [m for m in filtered if selected_tag in m.get("tags", [])]
if selected_owner != "(all)":
    filtered = [m for m in filtered if m["owner"] == selected_owner]
if selected_status != "(all)":
    filtered = [m for m in filtered if m["status"] == selected_status]

# ── Header KPIs ───────────────────────────────────────────────────────────────
st.title("📊 Self-Serve Metric Catalog")
st.caption(
    "One place to find metric definitions, SQL, ownership, and known caveats — "
    "so every dashboard pulls from the same source of truth."
)

n_pass = sum(1 for m in data if m["status"] == "passed")
n_fail = sum(1 for m in data if m["status"] == "failed")
n_mismatch = sum(1 for m in data if m["status"] == "fixture_mismatch")

k1, k2, k3, k4 = st.columns(4)
k1.metric("Total Metrics", len(data))
k2.metric("✅ Passing", n_pass, delta=None)
k3.metric("❌ Failing", n_fail, delta=None)
k4.metric("⚠️ Mismatch", n_mismatch, delta=None)

# ── Status donut ──────────────────────────────────────────────────────────────
with st.expander("Run Status Distribution", expanded=False):
    status_counts = pd.Series(
        {"Passed": n_pass, "Failed": n_fail, "Mismatch": n_mismatch,
         "Never Run": sum(1 for m in data if m["status"] == "never_run")}
    )
    fig = go.Figure(go.Pie(
        labels=status_counts.index,
        values=status_counts.values,
        hole=0.5,
        marker_colors=[COLORS["good"], COLORS["danger"], COLORS["warn"], COLORS["muted"]],
        textinfo="label+percent",
    ))
    fig.update_layout(title="Metric Run Status", showlegend=True)
    apply_plotly_theme(fig)
    st.plotly_chart(fig, use_container_width=True)

st.divider()

# ── Metric cards ──────────────────────────────────────────────────────────────
st.subheader(f"Metrics ({len(filtered)} of {len(data)})")

if not filtered:
    st.info("No metrics match the current filters.")

for m in filtered:
    status = m.get("status", "never_run")
    value = m.get("value")
    unit = m.get("unit", "")

    # Badge HTML
    if status == "passed":
        badge = '<span class="badge-pass">PASS</span>'
    elif status == "failed":
        badge = '<span class="badge-fail">FAIL</span>'
    elif status == "fixture_mismatch":
        badge = '<span class="badge-warn">MISMATCH</span>'
    else:
        badge = '<span class="badge-na">NO RUN</span>'

    # Tag pills
    tag_html = " ".join(f'<span class="tag-pill">{t}</span>' for t in m.get("tags", []))

    # Format value
    if value is not None:
        if unit == "USD":
            val_display = f"${value:,.2f}"
        elif unit == "%":
            val_display = f"{value:.2f}%"
        elif unit == "count":
            val_display = f"{int(value):,}"
        else:
            val_display = f"{value:,.4g}"
    else:
        val_display = "—"

    # Metric card
    with st.container():
        col_main, col_val = st.columns([3, 1])
        with col_main:
            st.markdown(
                f"""
                <div class="metric-card">
                  <div style="display:flex;justify-content:space-between;align-items:center;">
                    <div>
                      <span style="font-size:1.1rem;font-weight:700;color:{COLORS['text']}">{m['label']}</span>
                      &nbsp;&nbsp;{badge}
                    </div>
                    <div style="font-size:1.5rem;font-weight:800;color:{COLORS['accent']}">
                      {val_display}
                    </div>
                  </div>
                  <div style="color:{COLORS['muted']};font-size:0.8rem;margin-top:4px;">
                    <b>name:</b> <code>{m['name']}</code> &nbsp;|&nbsp;
                    <b>owner:</b> {m['owner']} &nbsp;|&nbsp;
                    <b>grain:</b> {m['grain']} &nbsp;|&nbsp;
                    <b>last run:</b> {m['run_ts'][:19] if m['run_ts'] != '—' else '—'}
                  </div>
                  <div style="margin-top:8px;">{tag_html}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        # Detail expander
        with st.expander(f"📋 Details — {m['name']}", expanded=False):
            st.markdown(f"**Description:** {m['description'].strip()}")

            st.markdown("**SQL**")
            st.code(m["sql"].strip(), language="sql")

            if m.get("error"):
                st.error(f"**Last error:** {m['error']}")

            st.markdown("**Caveats**")
            for c in m.get("caveats", []):
                st.warning(f"⚠ {c}")

            meta_cols = st.columns(3)
            meta_cols[0].markdown(f"**Source file:** `{m.get('source_file', '—')}`")
            meta_cols[1].markdown(f"**Fixture key:** `{m.get('fixture_key', m['name'])}`")
            meta_cols[2].markdown(f"**Unit:** {unit or '—'}")

st.divider()
st.caption(
    "Built with SQLite · PyYAML · Streamlit · Plotly — "
    "run `python scripts/run_mvp.py` to refresh metric values."
)
