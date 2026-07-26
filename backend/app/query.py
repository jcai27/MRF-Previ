from typing import Optional

from app.db import get_conn

SORTABLE_COLUMNS = {
    "billing_code", "plan_name", "negotiated_rate", "rate_tier",
    "billing_class", "npi_count", "code_description",
}

ALLOWED_TIERS = {
    "Tier 1 (highest - likely MD)",
    "Tier 2 (likely NP)",
    "Tier 3 (likely Therapist)",
    "Not separately payable",
}


def query_rates(
    billing_codes: Optional[list[str]] = None,
    plan_name: Optional[str] = None,
    rate_tier: Optional[str] = None,
    min_rate: Optional[float] = None,
    max_rate: Optional[float] = None,
    sort: str = "negotiated_rate",
    sort_dir: str = "desc",
    limit: int = 200,
    offset: int = 0,
) -> dict:
    where = []
    params: list = []

    if billing_codes:
        placeholders = ",".join("?" for _ in billing_codes)
        where.append(f"billing_code IN ({placeholders})")
        params.extend(billing_codes)
    if plan_name:
        where.append("plan_name LIKE ?")
        params.append(f"%{plan_name}%")
    if rate_tier:
        where.append("rate_tier LIKE ?")
        params.append(f"%{rate_tier}%")
    if min_rate is not None:
        where.append("negotiated_rate >= ?")
        params.append(min_rate)
    if max_rate is not None:
        where.append("negotiated_rate <= ?")
        params.append(max_rate)

    sort_col = sort if sort in SORTABLE_COLUMNS else "negotiated_rate"
    sort_dir = "ASC" if str(sort_dir).lower() == "asc" else "DESC"

    where_clause = f"WHERE {' AND '.join(where)}" if where else ""
    limit = max(1, min(int(limit), 1000))
    offset = max(0, int(offset))

    conn = get_conn()
    try:
        count_row = conn.execute(
            f"SELECT COUNT(*) as c FROM rates {where_clause}", params
        ).fetchone()
        total = count_row["c"]

        rows = conn.execute(
            f"""
            SELECT id, source_file, plan_name, billing_code, billing_code_type,
                   code_description, negotiated_rate, negotiated_type, billing_class,
                   service_code, provider_group_ids, npi_count, tins, rate_tier
            FROM rates
            {where_clause}
            ORDER BY {sort_col} {sort_dir}
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()
    finally:
        conn.close()

    return {"total": total, "rows": [dict(r) for r in rows]}


def distinct_values() -> dict:
    conn = get_conn()
    try:
        codes = [r["billing_code"] for r in conn.execute(
            "SELECT DISTINCT billing_code FROM rates ORDER BY billing_code"
        )]
        plans = [r["plan_name"] for r in conn.execute(
            "SELECT DISTINCT plan_name FROM rates ORDER BY plan_name"
        )]
        tiers = [r["rate_tier"] for r in conn.execute(
            "SELECT DISTINCT rate_tier FROM rates WHERE rate_tier IS NOT NULL ORDER BY rate_tier"
        )]
    finally:
        conn.close()
    return {"billing_codes": codes, "plan_names": plans, "rate_tiers": tiers}
