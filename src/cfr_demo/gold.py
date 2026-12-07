"""Gold layer: business-level metrics, built from silver.

Encodes the one piece of business logic the whole demo exists to show:

    A release is a "change failure" if it has at least one linked
    defect/incident ticket with severity high or critical.

    change_failure_rate = failed_deployments / total_deployments

``gold_release_outcomes`` is the release-grained fact table (one row per
release, with its failure flag). ``gold_team_monthly_metrics`` rolls that up
to team x month and adds PR throughput / lines-of-code churn and overall
defect volume for context alongside the CFR.
"""

from __future__ import annotations

import pandas as pd

from cfr_demo.config import GOLD_EXPORT_DIR
from cfr_demo.contracts import native_engine
from cfr_demo.db import get_connection

FAILURE_TICKET_TYPES = {"defect", "incident"}
FAILURE_SEVERITIES = {"high", "critical"}


def build_gold_release_outcomes(conn) -> pd.DataFrame:
    releases = pd.read_sql_query("SELECT * FROM silver_releases", conn)
    tickets = pd.read_sql_query(
        "SELECT * FROM silver_tickets WHERE related_release_id IS NOT NULL", conn
    )

    is_failure_grade = tickets["ticket_type"].isin(FAILURE_TICKET_TYPES) & tickets[
        "severity"
    ].isin(FAILURE_SEVERITIES)
    failure_counts = (
        tickets[is_failure_grade].groupby("related_release_id").size().rename("failure_ticket_count")
    )
    defect_counts = (
        tickets[tickets["ticket_type"] == "defect"]
        .groupby("related_release_id")
        .size()
        .rename("linked_defect_count")
    )
    incident_counts = (
        tickets[tickets["ticket_type"] == "incident"]
        .groupby("related_release_id")
        .size()
        .rename("linked_incident_count")
    )

    out = releases.merge(failure_counts, how="left", left_on="release_id", right_index=True)
    out = out.merge(defect_counts, how="left", left_on="release_id", right_index=True)
    out = out.merge(incident_counts, how="left", left_on="release_id", right_index=True)

    for col in ("failure_ticket_count", "linked_defect_count", "linked_incident_count"):
        out[col] = out[col].fillna(0).astype(int)

    out["is_failed"] = (out["failure_ticket_count"] > 0).astype(int)
    out["month"] = out["release_date"].str[:7]

    out = out[
        [
            "release_id",
            "team",
            "release_date",
            "month",
            "release_type",
            "is_failed",
            "linked_defect_count",
            "linked_incident_count",
        ]
    ]
    out.to_sql("gold_release_outcomes", conn, if_exists="replace", index=False)
    return out


def build_gold_team_monthly_metrics(conn, release_outcomes: pd.DataFrame) -> pd.DataFrame:
    deploys = (
        release_outcomes.groupby(["team", "month"])
        .agg(total_deployments=("release_id", "count"), failed_deployments=("is_failed", "sum"))
        .reset_index()
    )
    deploys["change_failure_rate"] = deploys["failed_deployments"] / deploys["total_deployments"]

    prs = pd.read_sql_query("SELECT * FROM silver_pull_requests", conn)
    prs["month"] = prs["opened_at"].str[:7]
    pr_metrics = (
        prs.groupby(["team", "month"])
        .agg(
            pr_count=("pr_id", "count"),
            lines_added=("lines_added", "sum"),
            lines_deleted=("lines_deleted", "sum"),
        )
        .reset_index()
    )
    pr_metrics["loc_churn"] = pr_metrics["lines_added"] + pr_metrics["lines_deleted"]

    tickets = pd.read_sql_query("SELECT * FROM silver_tickets", conn)
    tickets["month"] = tickets["created_at"].str[:7]
    defect_metrics = (
        tickets[tickets["ticket_type"] == "defect"]
        .groupby(["team", "month"])
        .size()
        .rename("defect_count")
        .reset_index()
    )
    incident_metrics = (
        tickets[tickets["ticket_type"] == "incident"]
        .groupby(["team", "month"])
        .size()
        .rename("incident_count")
        .reset_index()
    )

    out = deploys.merge(pr_metrics, on=["team", "month"], how="outer")
    out = out.merge(defect_metrics, on=["team", "month"], how="outer")
    out = out.merge(incident_metrics, on=["team", "month"], how="outer")

    count_cols = [
        "total_deployments",
        "failed_deployments",
        "pr_count",
        "lines_added",
        "lines_deleted",
        "loc_churn",
        "defect_count",
        "incident_count",
    ]
    for col in count_cols:
        out[col] = out[col].fillna(0).astype(int)

    out = out.sort_values(["team", "month"]).reset_index(drop=True)
    out.to_sql("gold_team_monthly_metrics", conn, if_exists="replace", index=False)
    return out


def export_gold_to_csv(conn) -> None:
    """Write the gold tables out as CSVs.

    Only needed so datacontract-cli (which has no SQLite backend) has
    something to run `datacontract test` against; the warehouse itself
    stays the source of truth.
    """
    GOLD_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    for table in ("gold_release_outcomes", "gold_team_monthly_metrics"):
        df = pd.read_sql_query(f"SELECT * FROM {table}", conn)
        df.to_csv(GOLD_EXPORT_DIR / f"{table}.csv", index=False)


def run() -> None:
    conn = get_connection()
    try:
        release_outcomes = build_gold_release_outcomes(conn)
        monthly = build_gold_team_monthly_metrics(conn, release_outcomes)
        conn.commit()
        print(f"gold: {len(release_outcomes):>5} rows -> gold_release_outcomes")
        print(f"gold: {len(monthly):>5} rows -> gold_team_monthly_metrics")

        violations = native_engine.validate_gold(conn)
        native_engine.report(violations)
    finally:
        conn.close()


if __name__ == "__main__":
    run()
