"""Silver layer: clean, typed, conformed tables built from bronze.

This is where the two source systems get normalized onto shared
conventions (team names, ISO dates, real numeric/boolean types) and where
basic data-quality rules are enforced: required keys must be present,
duplicates on the natural key are dropped, and empty-string placeholders
from bronze become proper NULLs.
"""

from __future__ import annotations

import pandas as pd

from cfr_demo.db import get_connection


def _empty_to_null(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    for col in columns:
        df[col] = df[col].replace("", pd.NA)
    return df


def _read_bronze(conn, table_name: str) -> pd.DataFrame:
    return pd.read_sql_query(f"SELECT * FROM {table_name}", conn)


def build_silver_releases(conn) -> pd.DataFrame:
    df = _read_bronze(conn, "bronze_releases")
    df = df.dropna(subset=["release_id", "team"])
    df = df.drop_duplicates(subset=["release_id"])

    df["team"] = df["team"].str.strip()
    df["release_date"] = pd.to_datetime(df["release_date"]).dt.strftime("%Y-%m-%d")
    df["version"] = df["version"].str.strip()
    df["release_type"] = df["release_type"].str.strip().str.lower()
    df["environment"] = df["environment"].str.strip().str.lower()

    out = df[["release_id", "team", "release_date", "version", "release_type", "environment"]]
    out.to_sql("silver_releases", conn, if_exists="replace", index=False)
    return out


def build_silver_pull_requests(conn) -> pd.DataFrame:
    df = _read_bronze(conn, "bronze_pull_requests")
    df = df.dropna(subset=["pr_id", "team"])
    df = df.drop_duplicates(subset=["pr_id"])
    df = _empty_to_null(df, ["merged_at"])

    df["team"] = df["team"].str.strip()
    df["author"] = df["author"].str.strip()
    df["opened_at"] = pd.to_datetime(df["opened_at"]).dt.strftime("%Y-%m-%d")
    df["merged_at"] = pd.to_datetime(df["merged_at"], errors="coerce").dt.strftime("%Y-%m-%d")
    df["is_merged"] = df["is_merged"].str.lower().isin(["true", "1"])
    df["lines_added"] = pd.to_numeric(df["lines_added"], errors="coerce").fillna(0).astype(int)
    df["lines_deleted"] = pd.to_numeric(df["lines_deleted"], errors="coerce").fillna(0).astype(int)
    df["files_changed"] = pd.to_numeric(df["files_changed"], errors="coerce").fillna(0).astype(int)

    out = df[
        [
            "pr_id",
            "team",
            "author",
            "opened_at",
            "merged_at",
            "is_merged",
            "lines_added",
            "lines_deleted",
            "files_changed",
        ]
    ]
    out.to_sql("silver_pull_requests", conn, if_exists="replace", index=False)
    return out


VALID_TICKET_TYPES = {"defect", "incident", "task", "story"}
VALID_SEVERITIES = {"low", "medium", "high", "critical"}


def build_silver_tickets(conn) -> pd.DataFrame:
    df = _read_bronze(conn, "bronze_tickets")
    df = df.dropna(subset=["ticket_id", "team"])
    df = df.drop_duplicates(subset=["ticket_id"])
    df = _empty_to_null(df, ["resolved_at", "related_release_id"])

    df["team"] = df["team"].str.strip()
    df["ticket_type"] = df["ticket_type"].str.strip().str.lower()
    df["severity"] = df["severity"].str.strip().str.lower()
    df["created_at"] = pd.to_datetime(df["created_at"]).dt.strftime("%Y-%m-%d")
    df["resolved_at"] = pd.to_datetime(df["resolved_at"], errors="coerce").dt.strftime("%Y-%m-%d")

    # Drop rows with out-of-domain categorical values rather than silently
    # mis-reporting them downstream.
    df = df[df["ticket_type"].isin(VALID_TICKET_TYPES) & df["severity"].isin(VALID_SEVERITIES)]

    out = df[
        [
            "ticket_id",
            "team",
            "ticket_type",
            "severity",
            "created_at",
            "resolved_at",
            "related_release_id",
        ]
    ]
    out.to_sql("silver_tickets", conn, if_exists="replace", index=False)
    return out


def run() -> None:
    conn = get_connection()
    try:
        releases = build_silver_releases(conn)
        prs = build_silver_pull_requests(conn)
        tickets = build_silver_tickets(conn)
        conn.commit()
        print(f"silver: {len(releases):>5} rows -> silver_releases")
        print(f"silver: {len(prs):>5} rows -> silver_pull_requests")
        print(f"silver: {len(tickets):>5} rows -> silver_tickets")
    finally:
        conn.close()


if __name__ == "__main__":
    run()
