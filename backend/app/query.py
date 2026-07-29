import math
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

GROUP_BY_FIELDS = {"billing_code", "plan_name", "rate_tier", "billing_class"}
METRICS = {"avg", "median", "min", "max", "count", "p25", "p75", "spread", "percentile_rank"}


def _build_where(
    billing_codes: Optional[list[str]],
    plan_name: Optional[str],
    rate_tier: Optional[str],
    min_rate: Optional[float],
    max_rate: Optional[float],
) -> tuple[list[str], list]:
    where: list[str] = []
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

    return where, params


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
    where, params = _build_where(billing_codes, plan_name, rate_tier, min_rate, max_rate)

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


def _percentile(sorted_vals: list[float], pct: float) -> float:
    k = (len(sorted_vals) - 1) * pct
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return sorted_vals[int(k)]
    return sorted_vals[lo] * (hi - k) + sorted_vals[hi] * (k - lo)


def _compute_metric(sorted_vals: list[float], metric: str, value: Optional[float] = None) -> Optional[float]:
    if not sorted_vals:
        return None
    if metric == "count":
        return len(sorted_vals)
    if metric == "min":
        return sorted_vals[0]
    if metric == "max":
        return sorted_vals[-1]
    if metric == "avg":
        return sum(sorted_vals) / len(sorted_vals)
    if metric in ("median", "p25", "p75"):
        pct = {"median": 0.5, "p25": 0.25, "p75": 0.75}[metric]
        return _percentile(sorted_vals, pct)
    if metric == "spread":
        # (P75 - P25) as a % of P25 -- the metric the business's "market spread"
        # claims (e.g. "60% spread between 25th/75th percentile rates") are made of.
        p25 = _percentile(sorted_vals, 0.25)
        p75 = _percentile(sorted_vals, 0.75)
        if not p25:
            return None
        return (p75 - p25) / p25 * 100
    if metric == "percentile_rank":
        # % of contracts paying at or below `value` -- "where does $120 rank?"
        if value is None:
            return None
        below = sum(1 for v in sorted_vals if v <= value)
        return below / len(sorted_vals) * 100
    return None


def aggregate_rates(
    billing_codes: Optional[list[str]] = None,
    plan_name: Optional[str] = None,
    rate_tier: Optional[str] = None,
    min_rate: Optional[float] = None,
    max_rate: Optional[float] = None,
    metric: str = "avg",
    group_by: Optional[str] = None,
    value: Optional[float] = None,
) -> dict:
    metric = metric if metric in METRICS else "avg"
    base_where, base_params = _build_where(billing_codes, plan_name, rate_tier, min_rate, max_rate)

    conn = get_conn()
    try:
        results = []
        if group_by in GROUP_BY_FIELDS:
            where_clause = f"WHERE {' AND '.join(base_where)}" if base_where else ""
            group_values = [
                r[0] for r in conn.execute(
                    f"SELECT DISTINCT {group_by} FROM rates {where_clause} ORDER BY {group_by}",
                    base_params,
                )
            ]
            for gv in group_values:
                where2 = base_where + [f"{group_by} = ?"]
                params2 = [*base_params, gv]
                vals = sorted(
                    r[0] for r in conn.execute(
                        f"SELECT negotiated_rate FROM rates WHERE {' AND '.join(where2)}", params2
                    )
                )
                results.append({"group": gv, "value": _compute_metric(vals, metric, value), "count": len(vals)})
        else:
            where_clause = f"WHERE {' AND '.join(base_where)}" if base_where else ""
            vals = sorted(
                r[0] for r in conn.execute(f"SELECT negotiated_rate FROM rates {where_clause}", base_params)
            )
            results.append({"group": None, "value": _compute_metric(vals, metric, value), "count": len(vals)})

        supporting_rows = []
        if group_by not in GROUP_BY_FIELDS and metric in ("min", "max") and results[0]["value"] is not None:
            where3 = base_where + ["negotiated_rate = ?"]
            params3 = [*base_params, results[0]["value"]]
            supporting_rows = [
                dict(r) for r in conn.execute(
                    f"""
                    SELECT id, source_file, plan_name, billing_code, billing_code_type,
                           code_description, negotiated_rate, negotiated_type, billing_class,
                           service_code, provider_group_ids, npi_count, tins, rate_tier
                    FROM rates WHERE {' AND '.join(where3)} LIMIT 5
                    """,
                    params3,
                )
            ]
    finally:
        conn.close()

    return {"metric": metric, "group_by": group_by, "results": results, "supporting_rows": supporting_rows}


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
