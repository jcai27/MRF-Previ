"""Post-ingestion pass: rank distinct negotiated rates per (plan, code) into
tiers as a rough proxy for provider type (highest-paying third = likely MD,
middle = likely NP, lowest = likely therapist), per the heuristic in the
project brief. This does not use taxonomy data -- it's a relative ranking of
contracted rate levels.

Real MRF data has far more distinct rate levels per code than 2-3 "clean"
clusters (each provider group negotiates its own rate), so tiers are cut by
rank over distinct values (roughly equal-sized thirds) rather than by
absolute-value clustering. A $0 rate (bundled/capitated arrangements with no
separately payable fee) gets its own bucket instead of being treated as the
lowest real tier.
"""
import math

from app.db import get_conn

TIER_LABELS = ["Tier 1 (highest - likely MD)", "Tier 2 (likely NP)", "Tier 3 (likely Therapist)"]
ZERO_LABEL = "Not separately payable"


def cluster_rates(distinct_rates_desc):
    """Rank a descending list of distinct rates into thirds by count of
    distinct values, returning {rate: tier_label}."""
    nonzero = [r for r in distinct_rates_desc if r and r > 0]
    zero = [r for r in distinct_rates_desc if not r or r <= 0]

    mapping = {r: ZERO_LABEL for r in zero}
    n = len(nonzero)
    if n == 0:
        return mapping

    tier_size = math.ceil(n / len(TIER_LABELS))
    for i, rate in enumerate(nonzero):
        tier_idx = min(i // tier_size, len(TIER_LABELS) - 1)
        mapping[rate] = TIER_LABELS[tier_idx]
    return mapping


def apply_tiering():
    conn = get_conn()
    try:
        plans_codes = conn.execute(
            "SELECT DISTINCT plan_name, billing_code FROM rates"
        ).fetchall()

        updates = []
        for row in plans_codes:
            plan_name, billing_code = row["plan_name"], row["billing_code"]
            rates = [
                r["negotiated_rate"]
                for r in conn.execute(
                    "SELECT DISTINCT negotiated_rate FROM rates WHERE plan_name = ? AND billing_code = ? ORDER BY negotiated_rate DESC",
                    (plan_name, billing_code),
                )
            ]
            mapping = cluster_rates(rates)
            for rate, tier in mapping.items():
                updates.append((tier, plan_name, billing_code, rate))

        conn.executemany(
            "UPDATE rates SET rate_tier = ? WHERE plan_name = ? AND billing_code = ? AND negotiated_rate = ?",
            updates,
        )
        conn.commit()
        print(f"Tiering applied to {len(updates)} distinct (plan, code, rate) combinations")
    finally:
        conn.close()


if __name__ == "__main__":
    apply_tiering()
