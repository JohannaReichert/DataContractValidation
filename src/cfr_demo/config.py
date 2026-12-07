"""Shared paths and constants for the change-failure-rate demo pipeline."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"

# Two independent source systems, each exported as plain CSVs.
DEVOPS_SOURCE_DIR = RAW_DIR / "devops_export"       # mimics a GitHub/CI export
TICKETING_SOURCE_DIR = RAW_DIR / "ticketing_export"  # mimics a Jira/ServiceNow export

DB_PATH = DATA_DIR / "warehouse.db"

TEAMS = [
    "Payments",
    "Checkout",
    "Search",
    "Identity",
    "Platform",
    "Mobile",
]

RANDOM_SEED = 42
