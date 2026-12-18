"""Watched file or folder (plan D3): a dataset follows a local file, or a folder where new exports land.

One background thread checks every watch each `watch_interval_s` while the app runs, and stops with the app. A file is
read only after its size and mtime stay the same across two checks (a half-copied export is never ingested). Then it
goes through the D2 flow unchanged: immutable raw copy, cleaning replay, pause checks, tile refresh. Nothing goes to the
network. One thread, one dataset at a time: the work stays inside the existing DuckDB and upload budgets."""

import tempfile
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import Dataset, SessionLocal, Watch, get_session, now
from ..engine import dbsource
from ..engine.ingest import ALLOWED, store_local
from .newdata import commit_new_data, err, refresh_in_background
from .transforms import dataset_or_404

router = APIRouter(prefix="/api/datasets/{dataset_id}/watch", tags=["watch"])

WATCHABLE = {e for e, k in ALLOWED.items() if k != "xlsx"}  # D2 takes no workbooks
MISSING = "The watched file is missing; waiting for it to come back."
LOCK = threading.Lock()  # the loop and "Check now" never poll at the same time


class WatchRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    mode: str = Field(pattern=r"^(replace|append)$")


def view(w: Watch | None) -> dict | None:
    if w is None:
        return None
    return {"path": w.path, "kind": w.kind, "mode": w.mode, "status": w.status, "message": w.message, "interval_s": settings.watch_interval_s,
            "checked_at": w.checked_at and w.checked_at.isoformat(), "changed_at": w.changed_at and w.changed_at.isoformat()}


def files(w: Watch) -> list[Path]:
    p = Path(w.path)
    if w.kind == "file":
        return [p] if p.is_file() else []
    return sorted((f for f in p.iterdir() if f.is_file() and f.suffix.lower() in WATCHABLE), key=lambda f: f.stat().st_mtime_ns)


def signatures(w: Watch) -> dict[str, list[int]]:
    return {f.name: [st.st_size, st.st_mtime_ns] for f in files(w) for st in [f.stat()]}


def target(path: str) -> tuple[Path, str]:
    """Trust boundary: the browser sends any path. It must exist, be a data file or a folder, and lie outside storage."""
    p = Path(path.strip().strip('"'))
    if not p.is_absolute():
        raise err(422, "WATCH_PATH_INVALID", "Give the full path, for example D:\\exports\\sales or D:\\exports\\sales.csv.")
    try:
        p = p.resolve(strict=True)
    except OSError:
        raise err(404, "WATCH_PATH_NOT_FOUND", "No file or folder at that path.")
    if p.is_relative_to(settings.storage_dir.resolve()):
        raise err(422, "WATCH_PATH_INVALID", "That path is inside Ciara's own storage.")
    if p.is_dir():
        return p, "folder"
    if p.is_file() and p.suffix.lower() in WATCHABLE:
        return p, "file"
    raise err(422, "WATCH_PATH_INVALID", f"Watch a folder, or a file of type {', '.join(sorted(WATCHABLE))}.")


@router.get("")
def get_watch(dataset_id: str, db: Session = Depends(get_session)):
    dataset_or_404(db, dataset_id)
    return view(db.get(Watch, dataset_id))


@router.put("")
def set_watch(dataset_id: str, req: WatchRequest, db: Session = Depends(get_session)):
    """Start (or change) the watch. Files already there count as seen: only changes from now on are taken."""
    ds = dataset_or_404(db, dataset_id)
    if "workbook" in (ds.raw_profile_json or {}):
        raise err(422, "NEW_DATA_UNSUPPORTED", "New data for Excel workbooks is not supported yet.")
    path, kind = target(req.path)
    w = db.get(Watch, dataset_id) or Watch(dataset_id=dataset_id)
    w.path, w.kind, w.mode, w.status, w.message = str(path), kind, req.mode, "watching", None
    w.state_json = {"seen": signatures(w), "pending": {}}
    db.add(w)
    db.commit()
    return view(w)


@router.delete("")
def stop_watch(dataset_id: str, db: Session = Depends(get_session)):
    w = db.get(Watch, dataset_id)
    if w:
        db.delete(w)
        db.commit()
    return {"stopped": bool(w)}


@router.post("/check")
def check_now(dataset_id: str, db: Session = Depends(get_session)):
    with LOCK:
        w = db.get(Watch, dataset_id)  # read after the wait: the background poll may have just saved a newer state
        if w is None:
            raise err(404, "NOT_FOUND", "This dataset has no watch.")
        poll_watch(db, w)
    return view(w)


def poll_watch(db: Session, w: Watch) -> None:
    """One check of one watch. Each settled, changed file goes through the D2 flow in mtime order."""
    ds = db.get(Dataset, w.dataset_id)
    if ds is None:  # the dataset was removed
        db.delete(w)
        db.commit()
        return
    if w.kind == "postgres":
        return poll_database(db, ds, w)
    seen, pending = dict(w.state_json.get("seen", {})), dict(w.state_json.get("pending", {}))
    try:
        sigs = signatures(w)
    except OSError as e:
        sigs, w.status, w.message = {}, "error", f"Cannot read {w.path}: {e.__class__.__name__}"
    if w.kind == "file" and not sigs and w.status != "error":
        w.status, w.message = "error", MISSING
    elif sigs and w.message == MISSING:  # it came back
        w.status, w.message = "watching", None
    for name, sig in sigs.items():
        if seen.get(name) == sig:
            continue
        if pending.get(name) != sig:  # new or still being written: take it next check if it holds still
            pending[name] = sig
            continue
        pending.pop(name)
        try:
            take(db, ds, w, Path(w.path) if w.kind == "file" else Path(w.path) / name)
        except OSError:  # Windows still holds the file open: try again next check
            pending[name] = sig
            continue
        seen[name] = sig
    w.state_json = {"seen": seen, "pending": pending}
    w.checked_at = now()
    db.commit()


def poll_database(db: Session, ds: Dataset, w: Watch) -> None:
    """D4: snapshot the table; only a pull whose rows differ from the last one goes through the D2 flow."""
    source, table = w.path.split(":", 1)
    with tempfile.TemporaryDirectory() as work:
        try:
            snap = dbsource.snapshot(source, table, Path(work))
        except dbsource.SourceError as e:
            w.status, w.message = "error", e.message
        else:
            if snap["sha256"] != w.state_json.get("sha256"):
                take(db, ds, w, snap["path"])
                w.state_json = {"sha256": snap["sha256"]}
            elif w.status == "error" and w.state_json.get("sha256"):  # reachable again, same rows
                w.status, w.message = "unchanged", None
    w.checked_at = now()
    db.commit()


def take(db: Session, ds: Dataset, w: Watch, f: Path) -> None:
    try:
        stored = store_local(f, settings.storage_dir / "raw", settings.max_upload_mb * 2**20)
        out = commit_new_data(db, ds, stored["path"], stored["kind"], w.mode, "watched_" + w.mode)
    except HTTPException as e:
        db.rollback()
        d = e.detail if isinstance(e.detail, dict) else {"code": "ERROR", "message": str(e.detail)}
        w.status, w.message = ("unchanged", f"{f.name} is the same as the current data.") if d["code"] == "NO_NEW_DATA" else ("error", f"{f.name}: {d['message']}")
        return
    w.changed_at = now()
    w.status = "paused" if out["pauses"] else "updated"
    w.message = f"{f.name}: {out['mode']}, {out['rows']['after']:,} rows now." + (" Dashboard waits for you: " + out["pauses"][0]["message"] if out["pauses"] else "")
    db.commit()
    if out["refresh_run_id"]:
        refresh_in_background(ds.id, out["refresh_run_id"])


def poll_all() -> None:
    with LOCK, SessionLocal() as db:
        for w in list(db.scalars(select(Watch))):
            try:
                poll_watch(db, w)
            except Exception as e:  # one broken watch must not stop the others
                db.rollback()
                print(f"[ciara] watch {w.dataset_id}: {e.__class__.__name__}: {str(e)[:200]}")


def start() -> tuple[threading.Event, threading.Thread]:
    """Start the watcher thread. Set the event to stop it; a check in progress finishes first."""
    stop = threading.Event()

    def loop():
        while not stop.wait(settings.watch_interval_s):
            try:
                poll_all()
            except Exception as e:  # e.g. the metadata DB is down: keep the thread, try next time
                print(f"[ciara] watcher: {e.__class__.__name__}: {str(e)[:200]}")

    t = threading.Thread(target=loop, name="ciara-watch", daemon=True)
    t.start()
    return stop, t
