"""Bronze layer: land raw CSVs from each source system as-is.

No cleaning, no type coercion beyond what pandas infers, no deduplication.
Every row keeps the original columns plus lightweight ingestion metadata so
later layers (and humans) can always trace a row back to its source file and
load time. Tables are fully replaced on each run, which keeps this idempotent
for a demo pipeline.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from cfr_demo.config import DEVOPS_SOURCE_DIR, TICKETING_SOURCE_DIR
from cfr_demo.contracts import native_engine
from cfr_demo.db import get_connection

# (bronze table name, source csv path)
BRONZE_SOURCES = [
    ("bronze_pull_requests", DEVOPS_SOURCE_DIR / "pull_requests.csv"),
    ("bronze_releases", DEVOPS_SOURCE_DIR / "releases.csv"),
    ("bronze_tickets", TICKETING_SOURCE_DIR / "tickets.csv"),
]


def _load_csv_as_bronze(table_name: str, csv_path: Path, conn) -> int:
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    df["_source_file"] = csv_path.name
    df["_ingested_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    df.to_sql(table_name, conn, if_exists="replace", index=False)
    return len(df)


def run() -> None:
    conn = get_connection()
    try:
        for table_name, csv_path in BRONZE_SOURCES:
            n = _load_csv_as_bronze(table_name, csv_path, conn)
            print(f"bronze: loaded {n:>5} raw rows from {csv_path.name:<20} -> {table_name}")
        conn.commit()

        violations = native_engine.validate_bronze(conn)
        native_engine.report(violations)
    finally:
        conn.close()


if __name__ == "__main__":
    run()
