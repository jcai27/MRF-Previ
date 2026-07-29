"""Guardrailed fallback for questions the structured tools (filter_rates,
aggregate_rates) can't express. The model writes SQL directly; this module
is what keeps that safe to execute:

- opens a read-only SQLite connection (URI mode=ro)
- installs an authorizer that only permits SELECT/READ/FUNCTION actions --
  any INSERT/UPDATE/DELETE/DROP/ATTACH/PRAGMA/etc. is denied at the SQLite
  level, not just string-matched
- rejects multi-statement input (no stacking a second statement after `;`)
- aborts long-running queries via a progress handler (defense against a
  runaway join on generated SQL)
- caps rows actually returned, regardless of what the query itself asks for
"""
import sqlite3
import time

from app.db import DB_PATH

MAX_ROWS = 500
TIMEOUT_SECONDS = 5

SCHEMA_DESCRIPTION = """\
Table: rates
  id                  INTEGER  primary key
  source_file         TEXT     originating MRF filename
  plan_name           TEXT     e.g. 'Blue Essentials' (currently the only value)
  billing_code        TEXT     CPT code, one of: 99205, 99214, 99215, 90832, 90833, 90834, 90836, 90837, 90838
  billing_code_type    TEXT    e.g. 'CPT'
  code_description    TEXT     official description of the billing code
  negotiated_rate     REAL     the dollar amount, in USD
  negotiated_type     TEXT     e.g. 'negotiated'
  billing_class       TEXT     'professional' or 'institutional'
  service_code        TEXT     comma-separated place-of-service codes
  provider_group_ids  TEXT     comma-separated provider_reference ids for this contract
  npi_count           INTEGER  number of NPIs covered by the contract(s) behind this rate
  tins                TEXT     comma-separated tax IDs of the provider group(s)
  rate_tier           TEXT     heuristic label, one of: 'Tier 1 (highest - likely MD)',
                               'Tier 2 (likely NP)', 'Tier 3 (likely Therapist)',
                               'Not separately payable' -- a rank-based guess, not real
                               taxonomy data
"""


class SqlToolError(Exception):
    pass


def _authorizer(action, arg1, arg2, dbname, source):
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _reject_multiple_statements(sql: str) -> None:
    parts = [p.strip() for p in sql.split(";") if p.strip()]
    if len(parts) != 1:
        raise SqlToolError("Only a single SELECT statement is allowed.")


def run_sql_query(sql: str) -> dict:
    _reject_multiple_statements(sql)

    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        conn.set_authorizer(_authorizer)
        start = time.monotonic()
        conn.set_progress_handler(lambda: (time.monotonic() - start) > TIMEOUT_SECONDS, 1000)

        cursor = conn.execute(sql)
        columns = [d[0] for d in cursor.description] if cursor.description else []
        rows = cursor.fetchmany(MAX_ROWS)
        return {
            "columns": columns,
            "rows": [dict(zip(columns, row)) for row in rows],
            "total_returned": len(rows),
        }
    except sqlite3.Error as e:
        raise SqlToolError(str(e))
    finally:
        conn.close()
