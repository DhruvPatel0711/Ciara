import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import Dataset, LineageEvent, Transform, get_session
from ..engine.transforms import TransformError, apply, preview, replay

router = APIRouter(prefix="/api/datasets/{dataset_id}/transforms", tags=["transforms"])


class TransformRequest(BaseModel):
    operation: str
    args: dict
    overrides: list[str] = []


def dataset_or_404(db: Session, dataset_id: str) -> Dataset:
    ds = db.get(Dataset, dataset_id)
    if not ds:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Dataset not found"})
    if (ds.profile_json or {}).get("stage") in ("preview", "failed"):  # big file: full card still running or it failed
        raise HTTPException(409, {"code": "PROFILE_PENDING", "message": "The data card is still being built for this file. Try again when it is ready."})
    return ds


def applied(db: Session, dataset_id: str) -> list[Transform]:
    return list(db.scalars(select(Transform).where(Transform.dataset_id == dataset_id, Transform.status == "applied").order_by(Transform.seq)))


def fail(e: Exception) -> HTTPException:
    if isinstance(e, TransformError):
        return HTTPException(422, {"code": e.code, "message": e.message})
    return HTTPException(422, {"code": "INVALID_ARGUMENTS", "message": str(e)[:300]})


def summary(t: Transform) -> dict:
    p = t.preview_json
    return {"id": t.id, "seq": t.seq, "operation": t.operation, "args": t.args_json, "status": t.status,
            "overrides": t.overrides, "rows_in": p.get("rows_in"), "rows_out": p.get("rows_out"),
            "rows_changed": p.get("rows_changed"), "values_lost": p.get("values_lost"), "sql": t.sql,
            "content_hash": t.content_hash, "created_at": t.created_at}


@router.get("")
def list_transforms(dataset_id: str, db: Session = Depends(get_session)):
    dataset_or_404(db, dataset_id)
    rows = db.scalars(select(Transform).where(Transform.dataset_id == dataset_id).order_by(Transform.seq))
    return [summary(t) for t in rows]


@router.post("/preview")
def preview_transform(dataset_id: str, req: TransformRequest, db: Session = Depends(get_session)):
    ds = dataset_or_404(db, dataset_id)
    try:
        return preview(req.operation, req.args, ds.profile_json, settings.storage_dir / "derived")
    except (TransformError, ValueError) as e:
        raise fail(e)


@router.post("")
def apply_transform(dataset_id: str, req: TransformRequest, db: Session = Depends(get_session)):
    ds = dataset_or_404(db, dataset_id)
    chain = applied(db, dataset_id)
    seq = max((t.seq for t in db.scalars(select(Transform).where(Transform.dataset_id == dataset_id))), default=0) + 1
    out = settings.storage_dir / "snapshots" / dataset_id / f"{seq:04d}.parquet"
    try:
        res = apply(req.operation, req.args, ds.profile_json, settings.storage_dir / "derived", out, req.overrides, bool(chain))
    except (TransformError, ValueError) as e:
        raise fail(e)
    t = Transform(id=str(uuid.uuid4()), dataset_id=dataset_id, seq=seq, operation=req.operation,
                  args_json=res["preview"]["args"], sql=res["preview"]["sql"], input_uri=ds.profile_json["reader"]["read_path"],
                  output_uri=str(out), content_hash=res["content_hash"], preview_json=res["preview"], card_json=res["card"],
                  overrides=req.overrides)
    db.add(t)
    db.add(LineageEvent(kind="transform", tool=req.operation, output_hash=res["content_hash"], policy_outcome="approved_by_user"))
    ds.profile_json, ds.row_count = res["card"], res["card"]["row_count"]
    db.commit()
    return {"transform": summary(t), "profile": res["card"]}


@router.post("/undo")
def undo(dataset_id: str, db: Session = Depends(get_session)):
    """Marks the last applied step undone. Nothing is deleted: its snapshot and record stay for the audit trail."""
    ds = dataset_or_404(db, dataset_id)
    chain = applied(db, dataset_id)
    if not chain:
        raise HTTPException(409, {"code": "NOTHING_TO_UNDO", "message": "No cleaning steps to undo"})
    chain[-1].status = "undone"
    prev = chain[-2].card_json if len(chain) > 1 else ds.raw_profile_json
    ds.profile_json, ds.row_count = prev, prev["row_count"]
    db.add(LineageEvent(kind="transform_undo", tool=chain[-1].operation, output_hash=chain[-1].content_hash, policy_outcome="user"))
    db.commit()
    return {"undone": summary(chain[-1]), "profile": prev}


@router.post("/replay")
def replay_chain(dataset_id: str, db: Session = Depends(get_session)):
    """Re-runs every applied step from the raw upload and checks each output matches what was recorded."""
    ds = dataset_or_404(db, dataset_id)
    steps = [{"id": t.id, "operation": t.operation, "args": t.args_json, "overrides": t.overrides, "content_hash": t.content_hash}
             for t in applied(db, dataset_id)]
    with tempfile.TemporaryDirectory() as work:
        try:
            results = replay(ds.raw_profile_json, steps, settings.storage_dir / "derived", Path(work))
        except (TransformError, ValueError) as e:
            raise fail(e)
    return {"steps": results, "reproducible": all(r["ok"] for r in results)}
