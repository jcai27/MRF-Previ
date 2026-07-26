import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "rates.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS rates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file TEXT NOT NULL,
    plan_name TEXT NOT NULL,
    billing_code TEXT NOT NULL,
    billing_code_type TEXT,
    code_description TEXT,
    negotiated_rate REAL NOT NULL,
    negotiated_type TEXT,
    billing_class TEXT,
    service_code TEXT,
    provider_group_ids TEXT,
    npi_count INTEGER,
    tins TEXT,
    rate_tier TEXT
);
CREATE INDEX IF NOT EXISTS idx_rates_billing_code ON rates(billing_code);
CREATE INDEX IF NOT EXISTS idx_rates_plan_name ON rates(plan_name);
CREATE INDEX IF NOT EXISTS idx_rates_rate_tier ON rates(rate_tier);
"""


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()
