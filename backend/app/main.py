from typing import Optional

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.db import init_db
from app.query import query_rates, distinct_values
from app.nl_query import answer_question

app = FastAPI(title="Previ-MRF Rate Explorer")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    init_db()


@app.get("/api/rates")
def get_rates(
    billing_code: Optional[str] = None,
    plan_name: Optional[str] = None,
    rate_tier: Optional[str] = None,
    min_rate: Optional[float] = None,
    max_rate: Optional[float] = None,
    sort: str = "negotiated_rate",
    sort_dir: str = "desc",
    limit: int = 200,
    offset: int = 0,
):
    billing_codes = [c.strip() for c in billing_code.split(",")] if billing_code else None
    return query_rates(
        billing_codes=billing_codes,
        plan_name=plan_name,
        rate_tier=rate_tier,
        min_rate=min_rate,
        max_rate=max_rate,
        sort=sort,
        sort_dir=sort_dir,
        limit=limit,
        offset=offset,
    )


@app.get("/api/meta")
def get_meta():
    return distinct_values()


class QueryRequest(BaseModel):
    question: str


@app.post("/api/query")
def post_query(req: QueryRequest):
    try:
        return answer_question(req.question)
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))
