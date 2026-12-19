import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .api import advanced, analyses, chats, dashboards, datasets, extra, newdata, relationships, remove, retention, runs, sources, transforms, watch, work
from .config import ROOT, settings
from .db import engine, init_db
from .engine.export import stop_kaleido


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        init_db()
    except Exception as e:  # app still starts so /api/health can report the DB problem
        print(f"[ciara] database unavailable: {e.__class__.__name__}: {str(e)[:200]}")
    stop, watcher = watch.start()
    yield
    stop.set()
    watcher.join(timeout=10)
    stop_kaleido()


app = FastAPI(title="Ciara", lifespan=lifespan, docs_url=None, openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
app.include_router(datasets.router)
app.include_router(remove.router)
app.include_router(analyses.router)
app.include_router(transforms.router)
app.include_router(relationships.router)
app.include_router(extra.router)
app.include_router(advanced.router)
app.include_router(runs.router)
app.include_router(retention.router)
app.include_router(dashboards.router)
app.include_router(newdata.router)
app.include_router(watch.router)
app.include_router(sources.router)
app.include_router(work.router)
app.include_router(chats.router)


@app.get("/api/docs", include_in_schema=False)
def docs():
    return get_swagger_ui_html(openapi_url="/api/openapi.json", title="Ciara API", swagger_favicon_url="/favicon.svg?v=2")


@app.get("/api/health")
def health():
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        db = "ok"
    except Exception as e:
        db = f"error: {e.__class__.__name__}"
    return {"status": "ok", "db": db, "llm_provider": settings.llm_provider}


# One-command start: after `npm run build` the backend serves the UI too. Mounted last so /api routes win.
DIST = ROOT / "frontend" / "dist"
if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="ui")


def run() -> None:
    # Bound to localhost only: this is a single-user local app.
    uvicorn.run("ciara.main:app", host="127.0.0.1", port=int(os.environ.get("PORT", 8010)), reload=True)
