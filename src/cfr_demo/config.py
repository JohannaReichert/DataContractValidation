"""Shared paths and constants for the change-failure-rate demo pipeline."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"

# Two independent source systems, each exported as plain CSVs.
DEVOPS_SOURCE_DIR = RAW_DIR / "devops_export"       # mimics a GitHub/CI export
TICKETING_SOURCE_DIR = RAW_DIR / "ticketing_export"  # mimics a Jira/ServiceNow export

DB_PATH = DATA_DIR / "warehouse.db"

# CSV export of the gold tables, used only so datacontract-cli (which has no
# SQLite backend) can test the gold contract against real data.
GOLD_EXPORT_DIR = DATA_DIR / "gold_export"

# Deliberately broken sample data, for demonstrating what a contract
# violation looks like on the validation dashboard. Never fed into the
# real pipeline/warehouse.
DEMO_PROBLEMS_DIR = DATA_DIR / "demo_problems"
DEMO_PROBLEMS_BRONZE_DIR = DEMO_PROBLEMS_DIR / "bronze"
DEMO_PROBLEMS_GOLD_DIR = DEMO_PROBLEMS_DIR / "gold"

TEAMS = [
    "Payments",
    "Checkout",
    "Search",
    "Identity",
    "Platform",
    "Mobile",
]

RANDOM_SEED = 42
