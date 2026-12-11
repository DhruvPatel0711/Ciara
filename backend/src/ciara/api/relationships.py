import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import Dataset, LineageEvent, Relationship, get_session
from ..engine.relationships import infer, join_preview

router = APIRouter(prefix="/api/relationships", tags=["relationships"])


class ApproveRequest(BaseModel):
    overrides: list[str] = []


def view(r: Relationship) -> dict:
    s = r.stats_json
    return {"id": r.id, "left_dataset_id": r.left_table_id, "right_dataset_id": r.right_table_id,
            "left_filename": s["left_filename"], "right_filename": s["right_filename"],
            "left_column": r.keys[0]["left"], "right_column": r.keys[0]["right"], "cardinality": r.cardinality,
            "join_type": r.join_type, "confidence": r.confidence, "evidence": s["evidence"], "approved": r.approved,
            "preview": s.get("preview")}


def as_rule(c: dict) -> tuple:
    return (c["left_dataset_id"], c["left_column"], c["right_dataset_id"], c["right_column"])


@router.get("")
def list_relationships(db: Session = Depends(get_session)):
    return [view(r) for r in db.scalars(select(Relationship).order_by(Relationship.confidence.desc()))]


@router.post("/infer")
def infer_relationships(db: Session = Depends(get_session)):
    """Recompute candidates over every dataset's current snapshot. Approved relationships are kept as they are."""
    datasets = [{"id": d.id, "filename": d.filename, "card": d.profile_json} for d in db.scalars(select(Dataset)) if "stage" not in (d.profile_json or {})]  # skip big files still profiling
    found = infer(datasets, settings.storage_dir / "derived")
    existing = list(db.scalars(select(Relationship)))
    approved = {(r.left_table_id, r.keys[0]["left"], r.right_table_id, r.keys[0]["right"]) for r in existing if r.approved}
    for r in existing:
        if not r.approved:
            db.delete(r)
    for c in found:
        if as_rule(c) in approved:
            continue
        db.add(Relationship(
            id=str(uuid.uuid4()), left_table_id=c["left_dataset_id"], right_table_id=c["right_dataset_id"],
            keys=[{"left": c["left_column"], "right": c["right_column"], "normalization": c["normalization"]}],
            cardinality=c["cardinality"], join_type="left", confidence=c["confidence"],
            stats_json={"left_filename": c["left_filename"], "right_filename": c["right_filename"], "evidence": c["evidence"]},
        ))
    db.commit()
    return list_relationships(db)


def load(db: Session, rel_id: str) -> tuple[Relationship, Dataset, Dataset]:
    r = db.get(Relationship, rel_id)
    if not r:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Relationship not found"})
    return r, db.get(Dataset, r.left_table_id), db.get(Dataset, r.right_table_id)


@router.post("/{rel_id}/preview")
def preview_join(rel_id: str, db: Session = Depends(get_session)):
    r, left, right = load(db, rel_id)
    return join_preview(view(r), left.profile_json, right.profile_json, settings.storage_dir / "derived")


@router.post("/{rel_id}/approve")
def approve(rel_id: str, req: ApproveRequest, db: Session = Depends(get_session)):
    """Approval records the relationship only; it does not join anything. Guards must be overridden explicitly."""
    r, left, right = load(db, rel_id)
    pv = join_preview(view(r), left.profile_json, right.profile_json, settings.storage_dir / "derived")
    blocking = [g for g in pv["guards"] if g["code"] not in req.overrides]
    if blocking:
        raise HTTPException(422, {"code": blocking[0]["code"], "message": blocking[0]["message"]})
    r.approved = True
    r.stats_json = {**r.stats_json, "preview": pv, "overrides": req.overrides}
    db.add(LineageEvent(kind="relationship_approved", tool="join_preview", policy_outcome="approved_by_user"))
    db.commit()
    return view(r)


@router.post("/{rel_id}/unapprove")
def unapprove(rel_id: str, db: Session = Depends(get_session)):
    r, _, _ = load(db, rel_id)
    r.approved = False
    db.commit()
    return view(r)
