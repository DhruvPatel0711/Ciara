# Ciara

Local-first data analysis and reporting agent: upload a CSV/XLSX, get a profiled data card,
ask questions, and get validated statistics, charts and evidence-linked reports.

**Stack:** React + Vite (TS) · FastAPI · LangGraph · DuckDB + Pandas · SciPy + Statsmodels ·
Plotly (+ kaleido) · Postgres metadata · ReportLab + openpyxl + python-docx · Groq / Ollama.

## Quick start (Windows, PowerShell)

Needs [uv](https://docs.astral.sh/uv/), Node 24 and PostgreSQL (an empty database, e.g. `createdb -U postgres ciara`).

```powershell
git clone <repo> ciara; cd ciara
.\start.ps1
```

Open http://127.0.0.1:8010. The script builds the UI once (`-Rebuild` after pulling UI changes), syncs the
backend and starts it on localhost only. Try it with `data/sample/india_sales.csv` (synthetic).

`.env` in the repo root (never commit it). `DATABASE_URL` is required (metadata; tests and the gold pack make and drop
their own `ciara_*` databases on the same server). `GROQ_API_KEY` is optional; without it, questions use the built-in rules:
```
DATABASE_URL=postgresql://postgres:<password>@localhost:5432/ciara
GROQ_API_KEY=...
```
Local fallback planner: Ollama with `llama3.2` (`ollama pull llama3.2`). Data stays in `backend/storage/`; old runs and cache files
can be removed from **Storage clean-up** in the UI (raw uploads are never removed).

## Develop

- Backend: `cd backend && uv sync && uv run ciara` → http://127.0.0.1:8010 (API docs at `/api/docs`)
- Frontend with hot reload: `cd frontend && npm install && npm run dev` → http://127.0.0.1:5180

## Tests

- Backend: `cd backend && uv run pytest`
- Frontend: `cd frontend && npm test`; end-to-end + accessibility: `npm run e2e`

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
