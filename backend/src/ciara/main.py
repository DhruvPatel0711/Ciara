import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .api import analyses, datasets, extra, relationships, runs, transforms
from .config import settings
from .db import engine, init_db
from .engine.export import stop_kaleido


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        init_db()
    except Exception as e:  # app still starts so /api/health can report the DB problem
        print(f"[ciara] database unavailable: {e.__class__.__name__}: {str(e)[:200]}")
    yield
    stop_kaleido()


app = FastAPI(title="Ciara", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
app.include_router(datasets.router)
app.include_router(analyses.router)
app.include_router(transforms.router)
app.include_router(relationships.router)
app.include_router(extra.router)
app.include_router(runs.router)


@app.get("/api/health")
def health():
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        db = "ok"
    except Exception as e:
        db = f"error: {e.__class__.__name__}"
    return {"status": "ok", "db": db, "llm_provider": settings.llm_provider}


def run() -> None:
    # Bound to localhost only: this is a single-user local app.
    uvicorn.run("ciara.main:app", host="127.0.0.1", port=int(os.environ.get("PORT", 8010)), reload=True)
