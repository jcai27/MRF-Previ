import json
import os

from openai import OpenAI

from app.query import query_rates, ALLOWED_TIERS

MODEL = "gpt-4o"

FILTER_TOOL = {
    "type": "function",
    "function": {
        "name": "filter_rates",
        "description": (
            "Filter the negotiated-rate dataset. Only set fields you can "
            "confidently infer from the user's question; omit anything unclear."
        ),
        "parameters": {
            "type": "object",
            "properties": {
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

SYSTEM_PROMPT = (
    "You answer questions about a healthcare rate dataset (negotiated rates for a "
    "handful of behavioral-health CPT codes) by calling the filter_rates function "
    "with the structured filters implied by the question. Only set fields you can "
    "confidently infer. Always call the function."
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
        tools=[FILTER_TOOL],
        tool_choice={"type": "function", "function": {"name": "filter_rates"}},
    )

    message = resp.choices[0].message
    tool_calls = message.tool_calls or []
    if not tool_calls:
        return {"filters_used": {}, "summary": "Could not derive filters from the question.", "total": 0, "rows": []}

    filters = json.loads(tool_calls[0].function.arguments)
    result = query_rates(
        billing_codes=filters.get("billing_codes"),
        plan_name=filters.get("plan_name"),
        rate_tier=filters.get("rate_tier"),
        min_rate=filters.get("min_rate"),
        max_rate=filters.get("max_rate"),
        sort=filters.get("sort", "negotiated_rate"),
        sort_dir=filters.get("sort_dir", "desc"),
        limit=filters.get("limit", 200),
    )

    summary = _describe_filters(filters, result["total"])
    return {"filters_used": filters, "summary": summary, **result}
