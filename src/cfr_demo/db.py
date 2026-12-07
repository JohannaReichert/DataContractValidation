"""SQLite connection helper for the local bronze/silver/gold warehouse."""

from __future__ import annotations

import sqlite3

from cfr_demo.config import DATA_DIR, DB_PATH


def get_connection() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn
