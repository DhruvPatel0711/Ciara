"""One local dashboard of pinned analyses. A tile stores the approved replay spec of a finished run; refresh re-runs it
through the same engine path (never the planner again) and stores old, new and delta per tracked value."""

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import AnalysisRun, Dashboard, DashboardTile, Dataset, get_session, now
from ..engine.analysis import AnalysisError
from ..engine.dashboard import changes, tile_period, tile_values
from ..engine.stats import StatsError
from . import advanced, extra
from .analyses import compare_core, data_end, dataset_or_404, execute
from .runs import current_run, emit

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

HISTORY_KEEP = 100  # shortcut: older tile runs are dropped from history; move to a tile_runs table if a timeline view needs them


class PinRequest(BaseModel):
    run_id: str
    title: str | None = Field(None, max_length=200)


def default_dashboard(db: Session) -> Dashboard:
    d = db.scalars(select(Dashboard).order_by(Dashboard.created_at)).first()
    if not d:
        d = Dashboard(id=str(uuid.uuid4()), name="My dashboard")
        db.add(d)
        db.commit()
    return d


def rerun(db: Session, spec: dict) -> dict:
    """Re-run a tile. "Last month" / "last quarter" count from the day after the data's latest date (user decision
    2026-12-11): the same data always gives the same period, and the period moves only when newer rows arrive."""
    ds = dataset_or_404(db, spec["dataset_id"])
    kind = spec["kind"]
    ends = data_end(ds.profile_json)
    if kind == "action":
        as_of = ends + timedelta(days=1) if ends else date.today()
        out = execute(db, ds, spec["action"], as_of, spec.get("planner"))
    elif kind == "compare":
        out = compare_core(db, ds, planner=spec.get("planner"), **spec["args"])
    elif kind == "cohort_retention":
        out = extra.cohort(extra.CohortRequest(**spec["args"]), db)
    elif kind == "price_volume":
        out = extra.decompose(extra.DecomposeRequest(**spec["args"]), db)
    elif kind == "bayes_ab":
        out = advanced.bayes(advanced.BayesRequest(**spec["args"]), db)
    elif kind == "did":
        out = advanced.diff_in_diff(advanced.DidRequest(**spec["args"]), db)
    elif kind == "codebook":  # the approved themes, counted again; no model drafts anything here
        out = advanced.apply_codebook(advanced.ApplyRequest(**spec["args"]), db)
    else:
        raise ValueError(f"unknown tile kind {kind}")
    run = db.get(AnalysisRun, out["run_id"])
    run.plan_json = {**run.plan_json, "tile": True}  # a re-run by the Board, not a question someone asked
    db.commit()
    return {**out, "data_ends": ends.isoformat() if ends else None}


def entry_of(out: dict) -> dict:
    errors = out.get("errors") or []
    meta = out["result"].get("metadata") or {}
    return {"run_id": out["run_id"], "status": "failed" if errors else "complete", "values": tile_values(out),
            "error": errors[0] if errors else None, "period": tile_period(out), "data_ends": out["data_ends"],
            "at": now().isoformat(), "changes": None, "chart": out.get("chart"),
            "shares": meta.get("shares"), "aside": [x for x in ((meta.get("other") or {}).get("label"), meta.get("empty")) if x]}  # never the lead


def error_of(e: Exception) -> dict:
    if isinstance(e, (AnalysisError, StatsError)):
        return {"code": e.code, "message": e.message}
    if isinstance(e, HTTPException) and isinstance(e.detail, dict):
        return e.detail
    return {"code": "INTERNAL_ERROR", "message": str(e)[:300]}


def run_tile(db: Session, tile: DashboardTile) -> dict:
    """Re-run one tile and append the entry to its history. A failure is recorded, never raised."""
    try:
        entry = entry_of(rerun(db, tile.spec_json))
    except Exception as e:  # one broken tile must not stop the others
        db.rollback()  # shared session: drop the failed run's pending rows
        entry = {"run_id": None, "status": "failed", "values": {}, "error": error_of(e), "at": now().isoformat(), "changes": None}
    prev = next((h for h in reversed(tile.history) if h["status"] == "complete"), None)
    if prev and entry["status"] == "complete":
        entry["changes"] = changes(prev["values"], entry["values"])
        if prev.get("period") != entry["period"]:  # the calendar moved on: before and now cover different periods
            entry["period_moved"] = {"from": prev.get("period"), "to": entry["period"]}
    # only the newest entry keeps its chart and shares, so a long history stays small; reassign: JSON columns miss in-place edits
    tile.history = [*({k: v for k, v in h.items() if k not in ("chart", "shares", "aside")} for h in tile.history), entry][-HISTORY_KEEP:]
    db.commit()
    return entry


def refresh_tiles(db: Session, d: Dashboard, tiles: list[DashboardTile], run_id: str | None = None) -> str:
    """Re-run tiles one by one under one run id; an open dashboard follows its events. A given run_id was already queued."""
    if not run_id:
        run_id = str(uuid.uuid4())
        d.last_refresh_run_id = run_id
        db.commit()
        emit(run_id, "queued", f"Refreshing {len(tiles)} tile(s)")
    token = current_run.set(run_id)
    failed = 0
    try:
        for i, t in enumerate(tiles):
            emit(run_id, "running", f"Re-running {t.title}", round(100 * i / max(len(tiles), 1)))
            failed += run_tile(db, t)["status"] == "failed"
    except Exception:  # the stream must still end, or an open dashboard waits until the stream limit
        emit(run_id, "failed", "Refresh stopped: internal error")
        raise
    finally:
        current_run.reset(token)
    emit(run_id, "complete", f"{len(tiles) - failed} of {len(tiles)} tile(s) refreshed" + (f"; {failed} failed" if failed else ""), 100)
    return run_id


def view(t: DashboardTile, ds: Dataset | None) -> dict:
    last = t.history[-1] if t.history else None
    return {"id": t.id, "title": t.title, "kind": t.kind, "dataset_id": t.dataset_id, "filename": ds.filename if ds else None,
            "ask": words_to_ask(t.spec_json), "created_at": t.created_at,
            "runs": len(t.history), "last": last}


def words_to_ask(spec: dict) -> str | None:
    """The tile as a question for Chat. A tool's tile has settings instead of words."""
    action = spec.get("action") or {}
    return action.get("question") or action.get("purpose")


def dashboard_view(db: Session, d: Dashboard) -> dict:
    tiles = db.scalars(select(DashboardTile).where(DashboardTile.dashboard_id == d.id).order_by(DashboardTile.created_at))
    return {"id": d.id, "name": d.name, "last_refresh_run_id": d.last_refresh_run_id, "tiles": [view(t, db.get(Dataset, t.dataset_id)) for t in tiles]}


@router.get("")
def get_dashboard(db: Session = Depends(get_session)):
    return dashboard_view(db, default_dashboard(db))


@router.post("/tiles")
def pin(req: PinRequest, db: Session = Depends(get_session)):
    """Pin a finished run. It is re-run once at once, so a tile that cannot replay is refused instead of saved."""
    run = db.get(AnalysisRun, req.run_id)
    if not run or run.status != "complete":
        raise HTTPException(409, {"code": "RUN_NOT_PINNABLE", "message": "Only a finished run whose checks passed can be pinned."})
    spec = (run.plan_json or {}).get("replay")
    if not spec:
        raise HTTPException(409, {"code": "RUN_NOT_PINNABLE", "message": "This run was made before dashboards existed; run it again, then pin it."})
    try:
        return view(pin_spec(db, spec, req.title or run.question.replace("_", " ")), db.get(Dataset, spec["dataset_id"]))
    except Exception as e:
        db.rollback()
        raise HTTPException(422, error_of(e))


def pin_spec(db: Session, spec: dict, title: str) -> DashboardTile:
    """Run a spec once and keep it as a tile; one that cannot run is refused."""
    d, out = default_dashboard(db), rerun(db, spec)
    if out.get("errors"):
        raise AnalysisError(out["errors"][0]["code"], out["errors"][0]["message"])
    tile = DashboardTile(id=str(uuid.uuid4()), dashboard_id=d.id, dataset_id=spec["dataset_id"], kind=out["kind"], spec_json=spec,
                         title=title, history=[entry_of(out)])
    db.add(tile)
    db.commit()
    return tile


@router.delete("/tiles/{tile_id}")
def unpin(tile_id: str, db: Session = Depends(get_session)):
    tile = db.get(DashboardTile, tile_id)
    if not tile:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Tile not found"})
    UNPINNED[tile_id] = {c.key: getattr(tile, c.key) for c in DashboardTile.__table__.columns}
    for old in list(UNPINNED)[:-20]:
        del UNPINNED[old]
    db.delete(tile)
    db.commit()
    return {"removed": tile_id}


UNPINNED: dict[str, dict] = {}  # for Undo, until Ciara stops. shortcut: in memory; keep a removed_at column if Undo must survive a restart


@router.post("/tiles/{tile_id}/restore")
def restore(tile_id: str, db: Session = Depends(get_session)):
    """Undo an unpin: the same tile with its history, in its old place."""
    row = UNPINNED.pop(tile_id, None)
    if not row or not db.get(Dataset, row["dataset_id"]):
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "This tile cannot come back. Pin the answer again."})
    tile = DashboardTile(**row)
    db.add(tile)
    db.commit()
    return view(tile, db.get(Dataset, tile.dataset_id))


@router.post("/refresh")
def refresh(db: Session = Depends(get_session)):
    """Re-run every tile with its approved plan on the dataset's current data."""
    d = default_dashboard(db)
    tiles = list(db.scalars(select(DashboardTile).where(DashboardTile.dashboard_id == d.id).order_by(DashboardTile.created_at)))
    refresh_tiles(db, d, tiles)
    return dashboard_view(db, d)
