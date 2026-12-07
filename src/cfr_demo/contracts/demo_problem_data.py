"""Generate deliberately broken sample data for the validation dashboard.

Writes small CSVs under data/demo_problems/{bronze,gold}/ - a sample of
real rows plus a handful of appended rows that each violate exactly one
rule, covering every rule type either validation engine knows how to
check: required, unique, enum, logicalTypeOptions (minimum/maximum/
pattern), the invalidValues warning rule, and both type:custom rules.

Never touches the real pipeline/warehouse - this is additive sample data
used only to demonstrate what a contract violation looks like.
"""

from __future__ import annotations

import pandas as pd

from cfr_demo.config import (
    DEMO_PROBLEMS_BRONZE_DIR,
    DEMO_PROBLEMS_GOLD_DIR,
    DEVOPS_SOURCE_DIR,
    TICKETING_SOURCE_DIR,
)
from cfr_demo.db import get_connection

SAMPLE_SIZE = 20


def _read_sample_csv(path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    return df.head(SAMPLE_SIZE)


def generate_bronze_problem_data() -> None:
    DEMO_PROBLEMS_BRONZE_DIR.mkdir(parents=True, exist_ok=True)

    pull_requests = _read_sample_csv(DEVOPS_SOURCE_DIR / "pull_requests.csv")
    duplicate_pr = pull_requests.iloc[[0]].copy()  # same pr_id as an existing row -> unique violation
    missing_team_pr = pd.DataFrame(
        [
            {
                "pr_id": "DEMO-PR-9001",
                "team": "",  # required violation
                "author": "Demo Author",
                "opened_at": "2026-06-01",
                "merged_at": "2026-06-02",
                "is_merged": "True",
                "lines_added": "10",
                "lines_deleted": "2",
                "files_changed": "1",
            }
        ]
    )
    pd.concat([pull_requests, duplicate_pr, missing_team_pr], ignore_index=True).to_csv(
        DEMO_PROBLEMS_BRONZE_DIR / "pull_requests.csv", index=False
    )

    releases = _read_sample_csv(DEVOPS_SOURCE_DIR / "releases.csv")
    duplicate_release = releases.iloc[[0]].copy()  # same release_id -> unique violation
    missing_date_release = pd.DataFrame(
        [
            {
                "release_id": "DEMO-REL-9001",
                "team": "Payments",
                "release_date": "",  # required violation
                "version": "9.9.9",
                "release_type": "patch",
                "environment": "production",
            }
        ]
    )
    staging_release = pd.DataFrame(
        [
            {
                "release_id": "DEMO-REL-9002",
                "team": "Payments",
                "release_date": "2026-06-01",
                "version": "9.9.10",
                "release_type": "patch",
                "environment": "staging",  # invalidValues *warning* rule
            }
        ]
    )
    pd.concat(
        [releases, duplicate_release, missing_date_release, staging_release], ignore_index=True
    ).to_csv(DEMO_PROBLEMS_BRONZE_DIR / "releases.csv", index=False)

    tickets = _read_sample_csv(TICKETING_SOURCE_DIR / "tickets.csv")
    duplicate_ticket = tickets.iloc[[0]].copy()  # same ticket_id -> unique violation
    missing_type_ticket = pd.DataFrame(
        [
            {
                "ticket_id": "DEMO-TCK-9001",
                "team": "Payments",
                "ticket_type": "",  # required violation
                "severity": "high",
                "created_at": "2026-06-01",
                "resolved_at": "",
                "related_release_id": "",
            }
        ]
    )
    pd.concat([tickets, duplicate_ticket, missing_type_ticket], ignore_index=True).to_csv(
        DEMO_PROBLEMS_BRONZE_DIR / "tickets.csv", index=False
    )


def generate_gold_problem_data() -> None:
    DEMO_PROBLEMS_GOLD_DIR.mkdir(parents=True, exist_ok=True)
    conn = get_connection()
    try:
        release_outcomes = pd.read_sql_query("SELECT * FROM gold_release_outcomes", conn).head(SAMPLE_SIZE)
        monthly = pd.read_sql_query("SELECT * FROM gold_team_monthly_metrics", conn).head(SAMPLE_SIZE)
    finally:
        conn.close()

    broken_outcomes = pd.DataFrame(
        [
            {  # enum violation on team
                "release_id": "DEMO-REL-9101",
                "team": "Frontend",
                "release_date": "2026-06-01",
                "month": "2026-06",
                "release_type": "patch",
                "is_failed": 0,
                "linked_defect_count": 0,
                "linked_incident_count": 0,
            },
            {  # enum violation on is_failed
                "release_id": "DEMO-REL-9102",
                "team": "Payments",
                "release_date": "2026-06-02",
                "month": "2026-06",
                "release_type": "patch",
                "is_failed": 2,
                "linked_defect_count": 0,
                "linked_incident_count": 0,
            },
            {  # logicalTypeOptions.minimum violation
                "release_id": "DEMO-REL-9103",
                "team": "Payments",
                "release_date": "2026-06-03",
                "month": "2026-06",
                "release_type": "patch",
                "is_failed": 0,
                "linked_defect_count": -1,
                "linked_incident_count": 0,
            },
        ]
    )
    pd.concat([release_outcomes, broken_outcomes], ignore_index=True).to_csv(
        DEMO_PROBLEMS_GOLD_DIR / "gold_release_outcomes.csv", index=False
    )

    broken_monthly = pd.DataFrame(
        [
            {  # logicalTypeOptions.maximum violation on change_failure_rate
                "team": "Payments",
                "month": "2026-06",
                "total_deployments": 5,
                "failed_deployments": 3,
                "change_failure_rate": 1.4,
                "pr_count": 10,
                "lines_added": 100,
                "lines_deleted": 50,
                "loc_churn": 150,
                "defect_count": 1,
                "incident_count": 0,
            },
            {  # custom rule failed_le_total violation
                "team": "Checkout",
                "month": "2026-06",
                "total_deployments": 5,
                "failed_deployments": 8,
                "change_failure_rate": 0.6,
                "pr_count": 10,
                "lines_added": 100,
                "lines_deleted": 50,
                "loc_churn": 150,
                "defect_count": 1,
                "incident_count": 0,
            },
            {  # custom rule loc_churn_consistency violation (warning)
                "team": "Search",
                "month": "2026-06",
                "total_deployments": 5,
                "failed_deployments": 1,
                "change_failure_rate": 0.2,
                "pr_count": 10,
                "lines_added": 100,
                "lines_deleted": 50,
                "loc_churn": 999,
                "defect_count": 1,
                "incident_count": 0,
            },
            {  # logicalTypeOptions.pattern violation on month
                "team": "Identity",
                "month": "2026/13",
                "total_deployments": 5,
                "failed_deployments": 0,
                "change_failure_rate": 0.0,
                "pr_count": 10,
                "lines_added": 100,
                "lines_deleted": 50,
                "loc_churn": 150,
                "defect_count": 0,
                "incident_count": 0,
            },
        ]
    )
    pd.concat([monthly, broken_monthly], ignore_index=True).to_csv(
        DEMO_PROBLEMS_GOLD_DIR / "gold_team_monthly_metrics.csv", index=False
    )


def main() -> None:
    generate_bronze_problem_data()
    generate_gold_problem_data()
    print(f"demo problems: wrote broken bronze CSVs -> {DEMO_PROBLEMS_BRONZE_DIR}")
    print(f"demo problems: wrote broken gold CSVs -> {DEMO_PROBLEMS_GOLD_DIR}")


if __name__ == "__main__":
    main()
