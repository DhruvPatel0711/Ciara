import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import Dataset, get_session
from ..engine.ingest import store_upload
from ..engine.profile import profile_file

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


@router.post("")
async def upload(file: UploadFile, db: Session = Depends(get_session)):
    stored = await store_upload(file, settings.storage_dir / "raw", settings.max_upload_mb * 2**20)
    try:
        profile = profile_file(stored["path"], stored["kind"])
    except Exception as e:  # parser failure is reported, never hidden
        raise HTTPException(422, {"code": "PARSE_FAILED", "message": str(e)[:300]})
    ds = Dataset(
        id=str(uuid.uuid4()), sha256=stored["sha256"], filename=stored["filename"],
        source_type=stored["kind"], raw_uri=str(stored["path"]), row_count=profile["row_count"], profile_json=profile, raw_profile_json=profile,
    )
    db.add(ds)
    db.commit()
    return {"id": ds.id, "filename": ds.filename, "row_count": ds.row_count, "profile": profile}


@router.get("")
def list_datasets(db: Session = Depends(get_session)):
    rows = db.scalars(select(Dataset).order_by(Dataset.created_at.desc())).all()
    return [{"id": d.id, "filename": d.filename, "row_count": d.row_count, "created_at": d.created_at} for d in rows]


@router.get("/{dataset_id}/profile")
def get_profile(dataset_id: str, db: Session = Depends(get_session)):
    ds = db.get(Dataset, dataset_id)
    if not ds:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Dataset not found"})
    return ds.profile_json
