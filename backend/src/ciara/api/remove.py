"""X6d: delete a file for good. Ciara's copies of it, its cleaning steps, chat, tiles, links and watch go. The user's own original is
somewhere else and is never touched. A stored copy that another file still reads stays. The audit tables stay too."""

import json
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import ConversationState, DashboardTile, Dataset, LineageEvent, Relationship, Transform, Watch, get_session
from .watch import LOCK

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


def versions(db: Session, sha: str) -> set[str]:
    """The file's contents now and every earlier version of it (new data makes a new one, and the uploads it was made from)."""
    came_from: dict[str, set[str]] = {}
    for e in db.scalars(select(LineageEvent).where(LineageEvent.kind == "new_data")):
        came_from.setdefault(e.output_hash, set()).update(e.input_hashes or [])
    seen, todo = set(), [sha]
    while todo:
        if (s := todo.pop()) not in seen:
            seen.add(s)
            todo += came_from.get(s, ())
    return seen


def text_of(db: Session, ds: Dataset) -> str:
    """Every place this file names a stored path."""
    steps = db.scalars(select(Transform).where(Transform.dataset_id == ds.id))
    return json.dumps([ds.raw_uri, ds.profile_json, ds.raw_profile_json, *([t.input_uri, t.output_uri, t.card_json] for t in steps)], default=str)


def unlink(p: Path) -> None:
    try:
        p.chmod(0o666)  # raw files are stored read-only
        p.unlink()
    except OSError:
        pass  # still open in Windows; nothing points at it any more, so nothing reads it again


@router.delete("/{dataset_id}")
def delete_dataset(dataset_id: str, db: Session = Depends(get_session)):
    with LOCK:  # the watcher must not bring the file back while it goes
        ds = db.get(Dataset, dataset_id)
        if not ds:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "This file is already gone."})
        if (ds.profile_json or {}).get("stage") == "preview":
            raise HTTPException(409, {"code": "PROFILE_PENDING", "message": f"{ds.filename} is still being read. Delete it when that is done."})
        others = [d for d in db.scalars(select(Dataset)) if d.id != ds.id]
        mine, used = text_of(db, ds), "".join(text_of(db, d) for d in others)
        shas = versions(db, ds.sha256) - {s for d in others for s in versions(db, d.sha256)}
        raw, derived = settings.storage_dir / "raw", settings.storage_dir / "derived"
        stored = [p for folder in (raw, derived) if folder.is_dir() for p in folder.iterdir() if p.is_file()]
        files = [p for p in stored if p.name not in used and (p.name in mine or p.name.split(".")[0] in shas)]
        db.execute(delete(Relationship).where(or_(Relationship.left_table_id == ds.id, Relationship.right_table_id == ds.id)))
        db.execute(delete(DashboardTile).where(DashboardTile.dataset_id == ds.id))
        db.execute(delete(Transform).where(Transform.dataset_id == ds.id))
        for row in (db.get(Watch, ds.id), db.get(ConversationState, ds.id), ds):
            if row:
                db.delete(row)
        db.commit()
    for p in files:
        unlink(p)
    shutil.rmtree(settings.storage_dir / "snapshots" / dataset_id, ignore_errors=True)
    return {"deleted": dataset_id}
