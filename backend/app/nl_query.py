import json
import os

from openai import OpenAI

from app.query import query_rates, aggregate_rates, ALLOWED_TIERS, GROUP_BY_FIELDS, METRICS
from app.sql_tool import run_sql_query, SqlToolError, SCHEMA_DESCRIPTION

MODEL = "gpt-5"

_FILTER_PROPS = {
    "billing_codes": {
        "type": "array",
        "items": {"type": "string"},
        "description": "CPT/HCPCS billing codes to filter to, e.g. ['90837'].",
    },
    "plan_name": {
        "type": "string",
        "description": "Substring match on plan/network name, e.g. 'Blue Essentials'.",
    },
    "rate_tier": {
        "type": "string",
        "enum": sorted(ALLOWED_TIERS),
        "description": "Provider-tier heuristic bucket to filter to.",
    },
    "min_rate": {"type": "number"},
    "max_rate": {"type": "number"},
}

FILTER_TOOL = {
    "type": "function",
    "function": {
        "name": "filter_rates",
        "description": (
            "List individual negotiated-rate rows (with provider/contract detail) matching "
            "filters. Use this when the user wants to see or browse actual rows/contracts, "
            "not a single computed statistic."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                **_FILTER_PROPS,
                "sort": {
                    "type": "string",
                    "enum": ["negotiated_rate", "billing_code", "plan_name", "rate_tier"],
                },
                "sort_dir": {"type": "string", "enum": ["asc", "desc"]},
                "limit": {"type": "integer"},
            },
        },
    },
}

AGGREGATE_TOOL = {
    "type": "function",
    "function": {
        "name": "aggregate_rates",
        "description": (
            "Compute a single statistic over the negotiated-rate dataset, optionally broken "
            "down per code/plan/tier/billing-class. Metrics: avg/median/min/max/count/p25/p75 "
            "are standard. 'spread' returns the gap between the 75th and 25th percentile rate "
            "as a % of the 25th percentile -- use for questions like 'what's the rate spread "
            "for X' or 'how much variation is there in pay'. 'percentile_rank' takes a dollar "
            "'value' and returns what % of contracts pay at or below it -- use for questions "
            "like 'where does $120 rank for 90837' or 'is $150 a good rate for X'. Use this "
            "tool for anything asking for a computed number rather than a list of rows; use "
            "filter_rates when the user wants to see or browse actual contract rows."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                **_FILTER_PROPS,
                "metric": {
                    "type": "string",
                    "enum": sorted(METRICS),
                    "description": "Statistic to compute.",
                },
                "group_by": {
                    "type": "string",
                    "enum": sorted(GROUP_BY_FIELDS),
                    "description": "Optional: break the statistic out per group instead of one overall number.",
                },
                "value": {
                    "type": "number",
                    "description": "Required only when metric is 'percentile_rank' -- the dollar rate to rank.",
                },
            },
            "required": ["metric"],
        },
    },
}

SQL_TOOL = {
    "type": "function",
    "function": {
        "name": "run_sql_query",
        "description": (
            "Fallback for questions filter_rates and aggregate_rates genuinely cannot express "
            "-- e.g. multi-condition comparisons, custom groupings, correlated subqueries, or "
            "anything that needs SQL features neither of those tools exposes. Writes and runs "
            "a single read-only SQL SELECT statement directly against the `rates` table. Only "
            "use this when the other two tools don't fit; they're faster and safer for anything "
            "they can express."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "sql": {
                    "type": "string",
                    "description": f"A single SELECT statement against the `rates` table.\n\n{SCHEMA_DESCRIPTION}",
                },
            },
            "required": ["sql"],
        },
    },
}

SYSTEM_PROMPT = (
    "You answer questions about a healthcare negotiated-rate dataset (a handful of "
    "behavioral-health CPT codes) by calling exactly one tool. Use aggregate_rates for "
    "questions asking for a single computed number or a one-dimensional breakdown (average, "
    "median, min, max, count, percentile, spread/variation, where a specific dollar amount "
    "ranks) grouped by at most one field. Use filter_rates when the user wants to see or browse "
    "actual contract rows. Use run_sql_query whenever the question needs something those two "
    "genuinely cannot express in one call -- comparing or computing a difference/ratio BETWEEN "
    "two specific groups (e.g. 'the gap between tier 1 and tier 3'), ranking codes/plans by such "
    "a computed value, multi-level grouping, or any other multi-step logic. Do not force a "
    "question like that into aggregate_rates and return a partial answer -- if aggregate_rates' "
    "single metric + single group_by can't fully answer it, use run_sql_query instead. Only set "
    "fields you can confidently infer from the question."
)


def _describe_filters(filters: dict, total: int) -> str:
    parts = []
    if filters.get("billing_codes"):
        parts.append(f"codes {', '.join(filters['billing_codes'])}")
    if filters.get("plan_name"):
        parts.append(f"plan matching '{filters['plan_name']}'")
    if filters.get("rate_tier"):
        parts.append(f"tier '{filters['rate_tier']}'")
    if filters.get("min_rate") is not None:
        parts.append(f"rate >= {filters['min_rate']}")
    if filters.get("max_rate") is not None:
        parts.append(f"rate <= {filters['max_rate']}")
    where = " and ".join(parts) if parts else "no specific filters"
    return f"Found {total} rate row(s) matching {where}."


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _fmt(metric: str, value):
    if value is None:
        return "n/a"
    if metric == "count":
        return str(int(value))
    if metric == "spread":
        return f"{value:.1f}%"
    if metric == "percentile_rank":
        return f"{_ordinal(round(value))} percentile"
    return f"${value:,.2f}"


def _cap_first(s: str) -> str:
    return s[0].upper() + s[1:] if s else s


def _scope_str(args: dict) -> str:
    parts = []
    if args.get("billing_codes"):
        parts.append(f"codes {', '.join(args['billing_codes'])}")
    if args.get("plan_name"):
        parts.append(f"plan '{args['plan_name']}'")
    if args.get("rate_tier"):
        parts.append(f"tier '{args['rate_tier']}'")
    return " for " + " and ".join(parts) if parts else ""


def _describe_aggregate(args: dict, result: dict) -> str:
    metric = result["metric"]
    metric_label = {
        "avg": "average", "median": "median", "min": "minimum", "max": "maximum",
        "count": "count", "p25": "25th percentile", "p75": "75th percentile",
        "spread": "rate spread (P75 vs P25, as % of P25)", "percentile_rank": "percentile rank",
    }[metric]
    scope = _scope_str(args)

    if metric == "count":
        noun = "contract count"
    elif metric == "percentile_rank":
        val = args.get("value")
        noun = f"percentile rank of ${val:,.2f}" if val is not None else "percentile rank"
    else:
        noun = f"{metric_label} rate" if metric != "spread" else metric_label

    if result["group_by"]:
        pieces = [
            f"{r['group']}: {_fmt(metric, r['value'])} (n={r['count']})"
            for r in result["results"]
        ]
        return f"{_cap_first(noun)}{scope}, by {result['group_by']}: " + "; ".join(pieces)

    r = result["results"][0]
    if metric == "count":
        return f"There are {_fmt(metric, r['value'])} contract(s){scope}."
    if metric == "percentile_rank":
        if args.get("value") is None or r["value"] is None:
            return "Provide a dollar amount to rank it against the market (e.g. 'where does $120 rank for 90837')."
        return (
            f"A rate of ${args['value']:,.2f}{scope} is at the {_fmt(metric, r['value'])} "
            f"({round(r['value'])}% of {r['count']} contracts pay that amount or less)."
        )
    if metric == "spread":
        return f"The rate spread{scope} is {_fmt(metric, r['value'])} (75th percentile vs 25th percentile), across {r['count']} contract(s)."
    return f"The {noun}{scope} is {_fmt(metric, r['value'])}, across {r['count']} contract(s)."


def answer_question(question: str) -> dict:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set")

    client = OpenAI(api_key=api_key)
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ],
        tools=[FILTER_TOOL, AGGREGATE_TOOL, SQL_TOOL],
        tool_choice="required",
    )

    message = resp.choices[0].message
    tool_calls = message.tool_calls or []
    if not tool_calls:
        return {"type": "rows", "filters_used": {}, "summary": "Could not derive filters from the question.", "total": 0, "rows": []}

    call = tool_calls[0]
    args = json.loads(call.function.arguments)

    if call.function.name == "run_sql_query":
        sql = args.get("sql", "")
        try:
            result = run_sql_query(sql)
            summary = f"Ran a custom SQL query and found {result['total_returned']} row(s)."
            return {"type": "sql", "sql": sql, "filters_used": {}, "summary": summary, **result}
        except SqlToolError as e:
            return {
                "type": "sql", "sql": sql, "filters_used": {},
                "summary": f"That query couldn't be run: {e}",
                "columns": [], "rows": [], "total_returned": 0,
            }

    if call.function.name == "aggregate_rates":
        result = aggregate_rates(
            billing_codes=args.get("billing_codes"),
            plan_name=args.get("plan_name"),
            rate_tier=args.get("rate_tier"),
            min_rate=args.get("min_rate"),
            max_rate=args.get("max_rate"),
            metric=args.get("metric", "avg"),
            group_by=args.get("group_by"),
            value=args.get("value"),
        )
        summary = _describe_aggregate(args, result)
        return {"type": "aggregate", "filters_used": args, "summary": summary, **result}

    result = query_rates(
        billing_codes=args.get("billing_codes"),
        plan_name=args.get("plan_name"),
        rate_tier=args.get("rate_tier"),
        min_rate=args.get("min_rate"),
        max_rate=args.get("max_rate"),
        sort=args.get("sort", "negotiated_rate"),
        sort_dir=args.get("sort_dir", "desc"),
        limit=args.get("limit", 200),
    )
    summary = _describe_filters(args, result["total"])
    return {"type": "rows", "filters_used": args, "summary": summary, **result}
