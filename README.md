# Previ-MRF: Behavioral Health Rate Explorer (MVP)

Extracts negotiated rates for a handful of behavioral-health CPT codes from a
CMS Transparency-in-Coverage MRF file (BCBS-TX "Blue Essentials" network),
estimates a rough MD/NP/Therapist pay tier per code, and serves it through a
web app with a full sortable/filterable table and a natural-language search
box.

See `.claude/plans/replicated-dancing-pinwheel.md` (or ask for a recap) for
the full design rationale.

## Setup

### Backend

```bash
cd backend
python3 -m venv ../.venv && source ../.venv/bin/activate
pip install -r requirements.txt
```

Add your OpenAI key to `backend/.env`:

```
OPENAI_API_KEY=sk-...
```

Ingest the flagship MRF file (one-time; downloads ~2.2GB, takes a while):

```bash
python -m ingest.ingest "https://app0004702110a5prdnc685.blob.core.windows.net/output/2026-06-14_Blue-Cross-and-Blue-Shield-of-Texas_Blue-Essentials_in-network-rates.json.gz"
python -m ingest.tiering
```

Run the API:

```bash
uvicorn app.main:app --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

## What's implemented

- `backend/ingest/ingest.py` — single-pass streaming gzip/JSON parser
  (`ijson`) that extracts rows only for the target billing codes, without
  buffering the multi-GB file or its huge `provider_references` section in
  memory.
- `backend/ingest/tiering.py` — ranks distinct negotiated rates per
  (plan, code) into thirds (highest = likely MD, middle = likely NP, lowest =
  likely Therapist), since real MRF data has hundreds of distinct contracted
  rates per code rather than 2-3 clean levels.
- `backend/app/` — FastAPI serving `/api/rates` (filter/sort/paginate) and
  `/api/query` (natural-language question → OpenAI function-calling →
  structured filter → same query path).
- `frontend/` — React + Vite + TypeScript: an NL search box and a full
  sortable/filterable data table.

## Known limitations (MVP scope)

- Only the one "Blue Essentials" file is ingested (of 518 unique files in
  the index) — see the plan doc for why.
- Tiering is a rate-ranking heuristic, not derived from actual NPI taxonomy
  codes.
- No auth, no deployment config — local dev only.
