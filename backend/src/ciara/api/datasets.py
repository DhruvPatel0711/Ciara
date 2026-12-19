import uuid
from collections import Counter
from datetime import date
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import Dataset, SessionLocal, get_session
from ..engine.ingest import ALLOWED, safe_display_name, store_upload
from ..engine.profile import preview_file, preview_head, profile_file
from ..engine.understand import offered
from .runs import emit

router = APIRouter(prefix="/api/datasets", tags=["datasets"])

PREVIEW_MB = 100  # CSVs above this get a head-only preview at once and the full card in the background
SLOW_MB = 5  # workbooks and JSON above this too: they parse far slower per MB than CSV (W0: 44 MB xlsx = 293 s)
FULL_CARD_TIMEOUT_S = 300  # Scale budget: cancel the background profile at 5 min


def finish_profile(dataset_id: str, path: Path, kind: str, run_id: str | None = None) -> None:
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
async def upload(file: UploadFile, background: BackgroundTasks, check: bool = False, db: Session = Depends(get_session)):
    """With check=true a file you already have comes back as a question, {"twin": ...}, instead of a second copy."""
    stored = await store_upload(file, settings.storage_dir / "raw", settings.max_upload_mb * 2**20)
    if check and (twin := twin_of(db, stored)):
        return {"twin": twin}
    return add_dataset(stored, background, db)


def twin_of(db: Session, stored: dict) -> dict | None:
    """A file with the same contents, or else one with the same name, and what the user may do about it."""
    newest = select(Dataset).order_by(Dataset.created_at.desc())
    same = db.scalars(newest.where(Dataset.sha256 == stored["sha256"])).first()
    old = same or db.scalars(newest.where(Dataset.filename == stored["filename"])).first()
    if not old:
        return None
    plain = stored["kind"] != "xlsx" and "zip_members" not in stored and "workbook" not in (old.raw_profile_json or {}) and "stage" not in (old.profile_json or {})
    return {"code": "SAME_FILE" if same else "SAME_NAME", "message": "You already have this file." if same else f"You already have a file called {old.filename}, with other contents.",
            "existing": {"id": old.id, "filename": old.filename, "row_count": old.row_count}, "upload_sha256": stored["sha256"], "filename": stored["filename"],
            "can_update": not same and plain}  # new data for workbooks and zips is not supported


class KeepRequest(BaseModel):
    upload_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")  # from the question; also blocks path tricks
    filename: str = Field(min_length=1, max_length=255)


@router.post("/keep")
def keep_both(req: KeepRequest, background: BackgroundTasks, db: Session = Depends(get_session)):
    """Add a file that was just uploaded as its own file, without sending it again."""
    hits = [p for p in (settings.storage_dir / "raw").glob(f"{req.upload_sha256}.*") if p.suffix.lower() in ALLOWED]
    if not hits:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Upload this file again."})
    return add_dataset({"sha256": req.upload_sha256, "path": hits[0], "kind": ALLOWED[hits[0].suffix.lower()], "filename": safe_display_name(req.filename)}, background, db)


def add_dataset(stored: dict, background: BackgroundTasks, db: Session) -> dict:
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
    copies = Counter(d.sha256 for d in rows)
    return [{"id": d.id, "filename": d.filename, "row_count": d.row_count, "created_at": d.created_at, "duplicate": copies[d.sha256] > 1} for d in rows]


@router.get("/{dataset_id}/profile")
def get_profile(dataset_id: str, db: Session = Depends(get_session)):
    ds = db.get(Dataset, dataset_id)
    if not ds:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Dataset not found"})
    card = ds.profile_json
    return {**card, "ready_questions": offered(card, date.today())} if card and card.get("ready_questions") else card
