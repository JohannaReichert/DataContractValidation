"""Streamlit dashboard: change failure rate by team and over time.

Reads only from the gold layer of the local SQLite warehouse
(``data/warehouse.db``) — run the pipeline first:

    uv run cfr-generate-data
    uv run cfr-run-pipeline

or simply:

    uv run python -m cfr_demo.pipeline --regenerate
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "warehouse.db"

# Fixed categorical colour per team (Okabe-Ito colourblind-safe palette),
# assigned in a stable order so a team's colour never changes when filters
# change which teams are visible.
TEAM_COLORS = {
    "Payments": "#D55E00",
    "Checkout": "#0072B2",
    "Search": "#009E73",
    "Identity": "#E69F00",
    "Platform": "#CC79A7",
    "Mobile": "#56B4E9",
}
FAILED_COLOR = "#D55E00"
OK_COLOR = "#8A8F98"


@st.cache_data
def load_gold_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    conn = sqlite3.connect(DB_PATH)
    try:
        monthly = pd.read_sql_query("SELECT * FROM gold_team_monthly_metrics", conn)
        releases = pd.read_sql_query("SELECT * FROM gold_release_outcomes", conn)
    finally:
        conn.close()
    return monthly, releases


st.set_page_config(page_title="Change Failure Rate", layout="wide")
st.title("Change Failure Rate")
st.caption(
    "A release counts as a change failure if it has at least one linked "
    "high/critical defect or incident ticket. Data is mocked, sourced from "
    "two mock systems (a DevOps export and a ticketing export) and rolled up "
    "through a bronze → silver → gold pipeline."
)

if not DB_PATH.exists():
    st.error(
        f"No warehouse found at `{DB_PATH}`. Run the pipeline first:\n\n"
        "```\nuv run python -m cfr_demo.pipeline --regenerate\n```"
    )
    st.stop()

monthly, releases = load_gold_tables()

all_teams = sorted(monthly["team"].unique())
selected_teams = st.multiselect("Teams", options=all_teams, default=all_teams)

filtered_monthly = monthly[monthly["team"].isin(selected_teams)].copy()
filtered_releases = releases[releases["team"].isin(selected_teams)].copy()

if filtered_monthly.empty:
    st.info("Select at least one team to see data.")
    st.stop()

# ---- KPI row -----------------------------------------------------------
total_deploys = int(filtered_monthly["total_deployments"].sum())
total_failed = int(filtered_monthly["failed_deployments"].sum())
overall_cfr = total_failed / total_deploys if total_deploys else 0.0

col1, col2, col3 = st.columns(3)
col1.metric("Deployments", f"{total_deploys:,}")
col2.metric("Failed deployments", f"{total_failed:,}")
col3.metric("Overall change failure rate", f"{overall_cfr:.1%}")

st.divider()

# ---- CFR over time, one line per team -----------------------------------
st.subheader("Change failure rate over time")

trend = filtered_monthly.sort_values("month")
fig_trend = go.Figure()
for team in selected_teams:
    team_df = trend[trend["team"] == team]
    fig_trend.add_trace(
        go.Scatter(
            x=team_df["month"],
            y=team_df["change_failure_rate"],
            mode="lines+markers",
            name=team,
            line=dict(color=TEAM_COLORS.get(team, "#8A8F98"), width=2),
            marker=dict(size=6),
            hovertemplate="%{x}<br>%{fullData.name}: %{y:.1%}<extra></extra>",
        )
    )
fig_trend.update_layout(
    yaxis=dict(title="Change failure rate", tickformat=".0%", rangemode="tozero"),
    xaxis=dict(title="Month"),
    hovermode="x unified",
    legend_title_text="Team",
    margin=dict(t=10, b=10, l=10, r=10),
)
st.plotly_chart(fig_trend, use_container_width=True)

# ---- Overall CFR by team ------------------------------------------------
st.subheader("Overall change failure rate by team")

by_team = (
    filtered_releases.groupby("team")
    .agg(total_deployments=("release_id", "count"), failed_deployments=("is_failed", "sum"))
    .reset_index()
)
by_team["change_failure_rate"] = by_team["failed_deployments"] / by_team["total_deployments"]
by_team = by_team.sort_values("change_failure_rate", ascending=False)

fig_bar = go.Figure(
    go.Bar(
        x=by_team["team"],
        y=by_team["change_failure_rate"],
        marker_color=[TEAM_COLORS.get(t, "#8A8F98") for t in by_team["team"]],
        text=by_team["change_failure_rate"].map(lambda v: f"{v:.1%}"),
        textposition="outside",
        hovertemplate="%{x}: %{y:.1%}<extra></extra>",
    )
)
fig_bar.update_layout(
    yaxis=dict(title="Change failure rate", tickformat=".0%", rangemode="tozero"),
    xaxis=dict(title="Team"),
    showlegend=False,
    margin=dict(t=10, b=10, l=10, r=10),
)
st.plotly_chart(fig_bar, use_container_width=True)

# ---- Supporting context: PR throughput & LOC churn ----------------------
with st.expander("Supporting context: PR throughput and code churn by team/month"):
    context_cols = ["team", "month", "pr_count", "loc_churn", "defect_count", "incident_count"]
    st.dataframe(
        filtered_monthly[context_cols].sort_values(["team", "month"]),
        use_container_width=True,
        hide_index=True,
    )

# ---- Release-level detail -----------------------------------------------
with st.expander("Release-level detail"):
    detail = filtered_releases.sort_values("release_date", ascending=False).copy()
    detail["outcome"] = detail["is_failed"].map({1: "failed", 0: "ok"})
    st.dataframe(
        detail[
            [
                "release_id",
                "team",
                "release_date",
                "release_type",
                "outcome",
                "linked_defect_count",
                "linked_incident_count",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )
