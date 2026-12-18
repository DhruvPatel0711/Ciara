"""Read-only views for the Board and the data card: a file at a glance, how complete its rows are, what was asked so far,
and the route from the upload to one answer. Nothing here calls a model or leaves this computer."""

import json
from datetime import timedelta

import duckdb
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import AnalysisRun, Artifact, Dataset, DashboardTile, RunEvent, Transform, get_session, now
from ..engine.overview import overview, quality
from .analyses import dataset_or_404, related_for, table_opener

router = APIRouter(tags=["work"])

KEEP = 2000  # shortcut: the log reads the newest 2,000 runs; page it if one person ever asks more
RECENT, LISTED, TICKS = 6, 10, 14


def on_table(db: Session, ds: Dataset, fn):
    opener, _, _ = table_opener(db, ds, "", {})
    with duckdb.connect() as con:
        opener(con)
        try:
            return fn(con, ds.profile_json)
        except duckdb.BinderException:  # the saved card names columns the file does not have; the message would quote them, so it is not passed on
            raise HTTPException(409, {"code": "CARD_OUTDATED", "message": "This file's data card was made by an older version of Ciara and no longer "
                                      "matches the file. Upload the file again to use it."})


@router.get("/api/datasets/{dataset_id}/overview")
def get_overview(dataset_id: str, db: Session = Depends(get_session)):
    return on_table(db, dataset_or_404(db, dataset_id), overview)


@router.get("/api/datasets/{dataset_id}/quality")
def get_quality(dataset_id: str, db: Session = Depends(get_session)):
    return on_table(db, dataset_or_404(db, dataset_id), quality)


def local(t) -> str:
    """The metadata DB stores local time without a zone; add the zone so a browser reads it right."""
    return t.astimezone().isoformat()


def dataset_of(p: dict) -> str | None:
    return p.get("dataset_id") or (p.get("replay") or {}).get("dataset_id") or (p.get("args") or {}).get("dataset_id")


def words_of(p: dict) -> str | None:
    """The question as typed, when asking it again means the same thing. A tool run has settings instead of words."""
    action = (p.get("replay") or {}).get("action") or p.get("action") or {}
    return action.get("question") if isinstance(action, dict) else None


def asked(db: Session) -> list[dict]:
    """Everything you asked, newest first: finished runs, plans still waiting, and plans whose run failed.
    A plan that ran is the same question as its run, and a Board refresh is not a question, so neither is counted."""
    refreshes = {h["run_id"] for t in db.scalars(select(DashboardTile)) for h in t.history}
    problems = dict(db.execute(select(RunEvent.run_id, RunEvent.message).where(RunEvent.state == "failed").order_by(RunEvent.id)).all())
    files = {d.id: d for d in db.scalars(select(Dataset))}
    out = []
    for r in db.scalars(select(AnalysisRun).order_by(AnalysisRun.started_at.desc()).limit(KEEP)):
        p = r.plan_json or {}
        if p.get("tile") or r.id in refreshes:
            continue
        state = {"complete": "checked", "failed": "failed", "waiting_for_user": "waiting"}.get(r.status)
        if r.status == "approved" and not p.get("run_id") and r.id in problems:
            state = "failed"
        if not state:
            continue
        ds = files.get(dataset_of(p) or "")
        out.append({"id": r.id, "started": r.started_at, "question": r.question.replace("_", " "), "ask": words_of(p) if ds else None,
                    "state": state, "dataset_id": ds.id if ds else None, "filename": ds.filename if ds else None,
                    "rows": ds.row_count if ds else None, "problem": problems.get(r.id)})
    return out


def report_of(run_id: str) -> dict | None:
    f = settings.storage_dir / "runs" / run_id / "report.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def tally(name: str, items: list[dict]) -> dict:
    """`ticks[k]` is how many items the first k + 1 ticks stand for, so the UI never works a count out."""
    n, k = len(items), min(TICKS, len(items))
    return {"name": name, "count": n, "ticks": [round((i + 1) * n / k) for i in range(k)],
            "items": [i["question"] for i in items[:LISTED]], "more": max(0, n - LISTED)}


def files_in(items: list[dict], start, end) -> dict[str, str]:
    return {i["dataset_id"]: i["filename"] for i in items if i["dataset_id"] and start <= i["started"].astimezone() < end}


@router.get("/api/work")
def get_work(db: Session = Depends(get_session)):
    items = asked(db)
    total = len(items)
    exported = set(db.scalars(select(Artifact.run_id).where(Artifact.kind.in_(("report_pdf", "report_xlsx", "report_docx")))))
    checked = [i for i in items if i["state"] == "checked"]
    states = []
    for key, name in (("checked", "Checked"), ("waiting", "Waiting"), ("failed", "Failed")):
        n = sum(i["state"] == key for i in items)
        states.append({"name": name, "count": n, "share": n / total if total else 0})
    files, at = {}, now() + timedelta(minutes=1)
    for period, days in (("Monthly", 30), ("Weekly", 7)):
        here = files_in(items, at - timedelta(days=days), at)
        before = files_in(items, at - timedelta(days=2 * days), at - timedelta(days=days))
        names = list(here.values())  # the file asked about last comes first
        files[period] = {"count": len(here), "delta": len(here) - len(before), "days": days,
                         "items": names[:LISTED], "more": max(0, len(names) - LISTED)}
    recent = []
    for i in items[:RECENT]:
        rep = report_of(i["id"]) if i["state"] == "checked" else None
        recent.append({**{k: v for k, v in i.items() if k != "started"}, "at": local(i["started"]), "sentence": rep and rep["sentence"],
                       "report_url": f"/api/analyses/{i['id']}/report.html" if rep else None})
    return {"total": total, "states": states, "files": files, "recent": recent,
            "tally": [tally("Asked", items), tally("Checked", checked), tally("Exported", [i for i in checked if i["id"] in exported])]}


@router.get("/api/analyses/{run_id}/route")
def get_route(run_id: str, db: Session = Depends(get_session)):
    """The stops one answer passed. `from` lists the stops on the way to each one, itself included."""
    run = db.get(AnalysisRun, run_id)
    ds = db.get(Dataset, dataset_of(run.plan_json or {}) or "") if run else None
    if not ds:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "No route for this answer"})
    stops: list[dict] = []

    def stop(kind: str, name: str, did: str, at, rows: int | None, after: list[int]) -> int:
        n = len(stops)
        stops.append({"kind": kind, "name": name, "did": did, "at": local(at) if at else None, "rows": rows,
                      "from": sorted({n, *(x for a in after for x in stops[a]["from"])})})
        return n

    last = stop("file", ds.filename, "Uploaded, kept unchanged", ds.created_at, (ds.raw_profile_json or {}).get("row_count"), [])
    steps = list(db.scalars(select(Transform).where(Transform.dataset_id == ds.id, Transform.status == "applied",
                                                    Transform.created_at <= run.started_at).order_by(Transform.seq)))
    if steps:
        did = "You approved: " + ", ".join(s.operation.replace("_", " ") for s in steps)
        last = stop("clean", "Cleaned", did, steps[-1].created_at, (steps[-1].preview_json or {}).get("rows_out"), [last])
    f = settings.storage_dir / "runs" / run_id / "result.json"
    result = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    if result.get("join"):
        rel = related_for(db, ds).get(result["columns"][0], {}).get("rel")
        if rel:
            other = db.get(Dataset, rel["right_dataset_id"])
            side = stop("side", other.filename, "Uploaded, kept unchanged", other.created_at, other.row_count, [])
            last = stop("join", "Joined", f"Matched on {rel['left_column']}", None, ds.row_count, [last, side])
    rows = result.get("rows")
    last = stop("answer", "Answer", run.question.replace("_", " "), run.started_at, len(rows) if isinstance(rows, list) else None, [last])
    if report_of(run_id):
        stop("report", "Report", "Ready as HTML, PDF, Excel and Word", run.started_at, None, [last])
    return {"stops": stops}
