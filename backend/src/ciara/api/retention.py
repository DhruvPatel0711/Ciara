"""Data retention: remove run folders and derived files older than N days. Raw uploads, snapshots and every derived file
a dataset or transform still reads are never touched. Audit tables (lineage, consent) are kept."""

import json
import shutil
import time
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import AnalysisRun, Artifact, Claim, Dataset, RunEvent, Transform, get_session

router = APIRouter(tags=["retention"])


class RetentionRequest(BaseModel):
    days: int = Field(30, ge=1, le=3650)


def size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size


def candidates(db: Session, days: int) -> tuple[list[Path], list[Path]]:
    cutoff = time.time() - days * 86400
    runs_dir, derived_dir = settings.storage_dir / "runs", settings.storage_dir / "derived"
    runs = [p for p in runs_dir.iterdir() if p.is_dir() and p.stat().st_mtime < cutoff] if runs_dir.is_dir() else []
    # A derived file named in any dataset or transform (card read_path, union raw_uri, step output) is live data, not cache.
    used = json.dumps([list(r) for r in db.execute(select(Dataset.raw_uri, Dataset.profile_json, Dataset.raw_profile_json))], default=str) + \
        json.dumps([list(r) for r in db.execute(select(Transform.input_uri, Transform.output_uri, Transform.card_json))], default=str)
    derived = [p for p in derived_dir.iterdir() if p.is_file() and p.stat().st_mtime < cutoff and p.name not in used] if derived_dir.is_dir() else []
    return runs, derived


def summary(runs: list[Path], derived: list[Path]) -> dict:
    return {"runs": len(runs), "derived_files": len(derived), "bytes": sum(size(p) for p in runs + derived)}


@router.get("/api/retention")
def preview(days: int = 30, db: Session = Depends(get_session)):
    return {"days": days, **summary(*candidates(db, RetentionRequest(days=days).days))}


@router.post("/api/retention")
def remove(req: RetentionRequest, db: Session = Depends(get_session)):
    runs, derived = candidates(db, req.days)
    out = {"days": req.days, **summary(runs, derived)}
    ids = [p.name for p in runs]
    for model in (Artifact, Claim, RunEvent):
        db.execute(delete(model).where(model.run_id.in_(ids)))
    db.execute(delete(AnalysisRun).where(AnalysisRun.id.in_(ids)))
    db.commit()
    for p in runs:
        shutil.rmtree(p, ignore_errors=True)
    for p in derived:
        p.unlink(missing_ok=True)
    return out
