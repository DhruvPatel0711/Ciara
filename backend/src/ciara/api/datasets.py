import uuid
from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import Dataset, SessionLocal, get_session
from ..engine.ingest import store_upload
from ..engine.profile import preview_file, preview_head, profile_file
from ..engine.understand import offered
from .runs import emit

router = APIRouter(prefix="/api/datasets", tags=["datasets"])

PREVIEW_MB = 100  # CSVs above this get a head-only preview at once and the full card in the background
SLOW_MB = 5  # workbooks and JSON above this too: they parse far slower per MB than CSV (W0: 44 MB xlsx = 293 s)
FULL_CARD_TIMEOUT_S = 300  # Scale budget: cancel the background profile at 5 min


def finish_profile(dataset_id: str, path, kind: str, run_id: str | None = None) -> None:
    """Background stage 2: replace the preview card with the full one, or record why it failed."""
    try:
        card = profile_file(path, kind, timeout_s=FULL_CARD_TIMEOUT_S, progress=lambda pct: emit(run_id, "profiling", "Building the full data card", pct))
    except Exception as e:  # stored on the dataset, so the UI can show it
        card = None
        err = {"code": "PROFILE_TIMEOUT" if "INTERRUPT" in type(e).__name__.upper() else "PARSE_FAILED", "message": str(e)[:300]}
    with SessionLocal() as db:
        ds = db.get(Dataset, dataset_id)
        if card is None:
            ds.profile_json = {**ds.profile_json, "stage": "failed", "error": err}
        else:
            ds.profile_json = ds.raw_profile_json = card
            ds.row_count = card["row_count"]
        db.commit()
    emit(run_id, "failed" if card is None else "complete", err["message"] if card is None else "Data card ready")


@router.post("")
async def upload(file: UploadFile, background: BackgroundTasks, db: Session = Depends(get_session)):
    stored = await store_upload(file, settings.storage_dir / "raw", settings.max_upload_mb * 2**20)
    size = stored["path"].stat().st_size
    big = size > PREVIEW_MB * 2**20 if stored["kind"] == "csv" else stored["kind"] in ("xlsx", "json") and size > SLOW_MB * 2**20
    run_id = str(uuid.uuid4())
    emit(run_id, "queued", stored["filename"])
    emit(run_id, "profiling", "Reading the start of the file" if big else "Building the data card", 0)
    try:
        if not big:
            profile = profile_file(stored["path"], stored["kind"])
        elif stored["kind"] == "csv":
            profile = preview_file(stored["path"], stored["path"].parent.parent / "derived")
        else:
            profile = preview_head(stored["path"], stored["kind"])
    except Exception as e:  # parser failure is reported, never hidden
        emit(run_id, "failed", str(e)[:300])
        raise HTTPException(422, {"code": "PARSE_FAILED", "message": str(e)[:300]})
    if big:
        profile["run_id"] = run_id  # a reopened file still profiling can follow the same event stream
    ds = Dataset(
        id=str(uuid.uuid4()), sha256=stored["sha256"], filename=stored["filename"],
        source_type=stored["kind"], raw_uri=str(stored["path"]), row_count=profile["row_count"], profile_json=profile, raw_profile_json=profile,
    )
    db.add(ds)
    db.commit()
    if big:
        background.add_task(finish_profile, ds.id, stored["path"], stored["kind"], run_id)
    else:
        emit(run_id, "complete", "Data card ready")
    return {"id": ds.id, "run_id": run_id, "filename": ds.filename, "row_count": ds.row_count, "profile": profile}


@router.get("")
def list_datasets(db: Session = Depends(get_session)):
    rows = db.scalars(select(Dataset).order_by(Dataset.created_at.desc())).all()
    return [{"id": d.id, "filename": d.filename, "row_count": d.row_count, "created_at": d.created_at} for d in rows]


@router.get("/{dataset_id}/profile")
def get_profile(dataset_id: str, db: Session = Depends(get_session)):
    ds = db.get(Dataset, dataset_id)
    if not ds:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Dataset not found"})
    card = ds.profile_json
    return {**card, "ready_questions": offered(card, date.today())} if card and card.get("ready_questions") else card
