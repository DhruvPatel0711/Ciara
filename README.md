# Ciara

Local-first data analysis and reporting agent: upload a CSV/XLSX, get a profiled data card,
ask questions, and get validated statistics, charts and evidence-linked reports.

**Stack:** React + Vite (TS) · FastAPI · LangGraph · DuckDB + Pandas · SciPy + Statsmodels ·
Plotly (+ kaleido) · PostgreSQL · ReportLab + openpyxl · Groq / Gemini / Ollama.

## Setup

1. Create `.env` in the repo root (never commit it):
   ```
   LLM_PROVIDER=groq            # groq | gemini | ollama
   GROQ_API_KEY=...
   GOOGLE_API_KEY=...
   DATABASE_URL=postgresql+psycopg://postgres:<password>@localhost:5432/ciara
   ```
2. Create the database: `createdb -U postgres ciara`
3. Backend: `cd backend && uv sync && uv run ciara` → http://127.0.0.1:8010 (API docs at `/api/docs`)
4. Frontend: `cd frontend && npm install && npm run dev` → http://127.0.0.1:5180

## Tests

- Backend: `cd backend && uv run pytest`
- Frontend: `cd frontend && npm test`

## Layout

```
backend/src/ciara/
  main.py          FastAPI app, /api/health, localhost-only runner
  config.py        settings from .env
  db.py            SQLAlchemy models (datasets, runs, artifacts, claims, metric contracts, lineage…)
  api/datasets.py  upload → immutable raw store → DuckDB profile
  engine/          ingest (upload validation) and profile
  llm/router.py    per-task model choice (cloud vs local)
  tools/schemas.py tool catalogue + strict Pydantic argument contracts
  agent/graph.py   LangGraph skeleton: plan → execute → validate → render
frontend/src/      three-pane workspace, data card table, Plotly chart
```
