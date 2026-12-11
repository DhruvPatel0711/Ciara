# Ciara

Local-first data analysis and reporting agent: upload a CSV/XLSX, get a profiled data card,
ask questions, and get validated statistics, charts and evidence-linked reports.

**Stack:** React + Vite (TS) · FastAPI · LangGraph · DuckDB + Pandas · SciPy + Statsmodels ·
Plotly (+ kaleido) · SQLite metadata (Postgres later) · ReportLab + openpyxl · Groq / Ollama.

## Quick start (Windows, PowerShell)

Needs [uv](https://docs.astral.sh/uv/) and Node 24.

```powershell
git clone <repo> ciara; cd ciara
.\start.ps1
```

Open http://127.0.0.1:8010. The script builds the UI once (`-Rebuild` after pulling UI changes), syncs the
backend and starts it on localhost only. Try it with `data/sample/india_sales.csv` (synthetic).

Optional `.env` in the repo root (never commit it), for the AI planner; without it, questions use the built-in rules:
```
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
