"""Cohort retention, price/volume decomposition and multi-file union. Tables plus a report; the sentence holds no number,
so nothing needs binding: every number is in a table the engine computed."""

import hashlib
import json
import uuid
from datetime import date as Date
from pathlib import Path

import duckdb
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..db import AnalysisRun, Dataset, get_session
from ..engine.analysis import AnalysisError
from ..engine.analytics import cohort_retention, price_volume, union_mapping
from ..engine.profile import open_table, profile_file, qi, sql_lit, sql_str
from .analyses import dataset_or_404, dataset_view, guard_group, outcome_expr, save_artifact, save_report, table_opener

router = APIRouter(tags=["analyses"])


def fail(e: AnalysisError):
    return HTTPException(422, {"code": e.code, "message": e.message})


def column_of(card: dict, name: str | None, roles: tuple[str, ...], pattern: str = "") -> str:
    """The named column, or the one the file makes clear. An unsure one is asked for in plain words, never guessed: an order number is not a customer."""
    cols = card["columns"]
    if name:
        if name not in {c["name"] for c in cols}:
            raise AnalysisError("COLUMN_NOT_FOUND", f"No column {name}")
        return name
    people = next((m["columns"][0] for m in card.get("candidate_metrics", []) if m["id"] == "customers"), None) if pattern == "cust" else None
    hit = people or next((c["name"] for c in cols if c["role"] in roles and pattern in c["name"].lower()), None)
    if not hit:
        raise AnalysisError("NEEDS_CLARIFICATION", "This file has no date column, and following anything over time needs one." if "timestamp" in roles
                            else "Ciara could not tell which column names your customers. Pick it under Run a tool, Cohort retention.")
    return hit


def record(db: Session, ds: Dataset, kind: str, args: dict, result: dict, report: dict) -> tuple[str, str]:
    run_id = str(uuid.uuid4())
    db.add(AnalysisRun(id=run_id, question=kind, plan_json={"tool": kind, "args": args, "replay": {"dataset_id": ds.id, "kind": kind, "args": args}}, model_id="rules", temperature=0, status="complete"))
    save_artifact(db, run_id, "result_table", "result.json", json.dumps(result, default=str))
    url = save_report(db, run_id, {"question": kind.replace("_", " "), "run_id": run_id, "dataset": dataset_view(ds), "charts": [],
                                   "assumptions": ["Descriptive only: no cause is implied."], **report})
    db.commit()
    return run_id, url


class CohortRequest(BaseModel):
    dataset_id: str
    customer: str | None = None
    date: str | None = None
    max_months: int = Field(12, ge=1, le=36)


@router.post("/api/analyses/cohort")
def cohort(req: CohortRequest, db: Session = Depends(get_session)):
    ds = dataset_or_404(db, req.dataset_id)
    try:
        cust = column_of(ds.profile_json, req.customer, ("foreign_key", "primary_key"), "cust")
        when = column_of(ds.profile_json, req.date, ("timestamp",))
        opener, _, _ = table_opener(db, ds, "", {})
        with duckdb.connect() as con:
            opener(con)
            res = cohort_retention(con, cust, when, req.max_months)
    except AnalysisError as e:
        raise fail(e)
    res["method"] = (f"Cohort = month of each {cust}'s first {when}. Retention in month k = customers active in month k ÷ cohort size, "
                     "only for cohorts whose month k is inside the data; the pooled rate divides by customers at risk.")
    months = [c for c in res["columns"] if c.startswith("month_")]
    run_id, url = record(db, ds, "cohort_retention", req.model_dump(), res, {
        "title": "Customer retention by monthly cohort", "sentence": "Share of each monthly cohort still buying in each later month (tables below).",
        "scope": f"customers: {res['total_customers']:,} · data to {res['last_month']}",
        "tables": [{"caption": "Retention by cohort (share of the cohort active)", "rows": res["rows"], "columns": [
                       {"key": "cohort", "label": "Cohort", "style": "text"}, {"key": "customers", "label": "Customers", "style": "int"},
                       *[{"key": m, "label": f"Month {m[6:]}", "style": "pct"} for m in months]]},
                   {"caption": "Pooled retention (customers at risk only)", "rows": res["pooled"], "columns": [
                       {"key": "month", "label": "Month", "style": "int"}, {"key": "at_risk", "label": "At risk", "style": "int"},
                       {"key": "active", "label": "Active", "style": "int"}, {"key": "retention", "label": "Retention", "style": "pct"}]}],
        "method": {"lines": [res["method"]]},
        "checks": {"retention shown only for months inside the data": True, "pooled rate divides by customers at risk": True}})
    return {"kind": "cohort", "run_id": run_id, "result": res, "report_url": url}


class DecomposeRequest(BaseModel):
    dataset_id: str
    item: str
    qty: str
    revenue: str = "net_sales"  # a column, or a per-row metric id
    date: str | None = None
    base: tuple[Date, Date]  # start inclusive, end exclusive
    current: tuple[Date, Date]


@router.post("/api/analyses/decompose")
def decompose(req: DecomposeRequest, db: Session = Depends(get_session)):
    ds = dataset_or_404(db, req.dataset_id)
    card = ds.profile_json
    try:
        cols = {c["name"]: c for c in card["columns"]}
        for name in (req.item, req.qty):
            if name not in cols:
                raise AnalysisError("COLUMN_NOT_FOUND", f"No column {name}")
        rev_sql, unit, kind = outcome_expr(req.revenue, card, cols)
        if kind != "numeric":
            raise AnalysisError("COLUMN_NEEDS_PARSING", f"'{req.revenue}' is not numeric.")
        if req.revenue in cols and cols[req.revenue].get("additive") != "additive":  # a unit price summed is not revenue
            raise AnalysisError("METRIC_NOT_ADDITIVE", f"'{req.revenue}' is a price, rate or balance, so its total means nothing; pick a revenue column or metric.")
        when = column_of(card, req.date, ("timestamp",))
        guard_group(db, ds, req.item, {})
        opener, _, _ = table_opener(db, ds, "", {})
        with duckdb.connect() as con:
            opener(con)
            res = price_volume(con, req.item, req.qty, rev_sql, when, tuple(d.isoformat() for d in req.base), tuple(d.isoformat() for d in req.current))
    except AnalysisError as e:
        raise fail(e)
    res["method"] = "volume = (q1 − q0) × p0; price = (p1 − p0) × q1; p = revenue ÷ quantity; items in one period only are new or lost."
    money = "inr" if unit == "INR" else "num"
    period = lambda p: f"{p[0]} to {p[1]} (end exclusive)"
    effects = ("volume", "price", "new", "lost")
    t = res["totals"]
    run_id, url = record(db, ds, "price_volume", req.model_dump(mode="json"), res, {
        "title": f"{req.revenue.replace('_', ' ').capitalize()} change: price, volume, new and lost {req.item.replace('_', ' ')}",
        "sentence": "The change between the two periods splits into volume, price, new and lost items; the parts add up to the total change exactly.",
        "scope": f"base {period(req.base)} · current {period(req.current)}",
        "tables": [{"caption": "Bridge from base to current", "columns": [{"key": "part", "label": "", "style": "text"}, {"key": "value", "label": "Amount", "style": money}],
                    "rows": [{"part": "Base period", "value": t["base"]}, *[{"part": k.capitalize(), "value": t[k]} for k in effects],
                             {"part": "Current period", "value": t["current"]}, {"part": "Total change", "value": t["change"]}]},
                   {"caption": f"By {req.item.replace('_', ' ')}", "rows": res["rows"], "columns": [
                       {"key": "item", "label": req.item.replace("_", " ").title(), "style": "text"},
                       {"key": "revenue_base", "label": "Base", "style": money}, {"key": "revenue_current", "label": "Current", "style": money},
                       *[{"key": k, "label": k.capitalize(), "style": money} for k in effects], {"key": "change", "label": "Change", "style": money}]}],
        "method": {"lines": [res["method"]]},
        "checks": {"volume + price + new + lost equals the total change": res["reconciled"]}})
    return {"kind": "decomposition", "run_id": run_id, "result": res, "report_url": url}


class UnionRequest(BaseModel):
    dataset_ids: list[str] = Field(min_length=2, max_length=24)
    confirmed: dict[str, dict[str, str]] = {}  # dataset_id -> {column: target} for suggested renames the user accepted


@router.post("/api/datasets/union/preview")
def union_preview(req: UnionRequest, db: Session = Depends(get_session)):
    sets = [dataset_or_404(db, i) for i in req.dataset_ids]
    maps = union_mapping([d.profile_json for d in sets])
    return {"base": sets[0].filename, "files": [{"dataset_id": d.id, "filename": d.filename, **m} for d, m in zip(sets[1:], maps)]}


@router.post("/api/datasets/union")
def union(req: UnionRequest, db: Session = Depends(get_session)):
    """New dataset = the files stacked, columns renamed as mapped, plus source_file. Sources are not changed."""
    sets = [dataset_or_404(db, i) for i in req.dataset_ids]
    maps = union_mapping([d.profile_json for d in sets])
    renames: list[dict[str, str]] = [{}]
    for d, m in zip(sets[1:], maps):
        ok = req.confirmed.get(d.id, {})
        pending = [e for e in m["columns"] if e["status"] == "suggested" and ok.get(e["column"]) != e["target"]]
        if pending:
            raise HTTPException(422, {"code": "UNION_MAPPING_UNCONFIRMED", "message": f"{d.filename}: confirm "
                                      + ", ".join(f"{e['column']} → {e['target']}" for e in pending) + " (or rename them first)."})
        renames.append({e["column"]: e["target"] for e in m["columns"] if e["status"] in ("renamed", "suggested")})
    derived = settings.storage_dir / "derived"
    derived.mkdir(parents=True, exist_ok=True)
    out = derived / f"union-{uuid.uuid4()}.parquet"
    with duckdb.connect() as con:
        parts = []
        for n, (d, ren) in enumerate(zip(sets, renames)):
            r = d.profile_json["reader"]
            open_table(con, Path(r["read_path"]), r["kind"], derived, check_rows=False, name=f"u{n}")
            sel = ", ".join(f"{qi(c['name'])} AS {qi(ren.get(c['name'], c['name']))}" for c in d.profile_json["columns"])
            parts.append(f"SELECT {sel}, {sql_lit(d.filename)} AS source_file FROM u{n}")
        con.execute(f"COPY ({' UNION ALL BY NAME '.join(parts)}) TO {sql_str(out)} (FORMAT parquet)")
    profile = profile_file(out, "parquet", derived)
    ds = Dataset(id=str(uuid.uuid4()), sha256=hashlib.sha256(out.read_bytes()).hexdigest(), filename=f"union of {len(sets)} files",
                 source_type="parquet", raw_uri=str(out), row_count=profile["row_count"], profile_json=profile, raw_profile_json=profile)
    db.add(ds)
    db.commit()
    return {"id": ds.id, "filename": ds.filename, "row_count": ds.row_count, "profile": profile,
            "sources": [{"dataset_id": d.id, "filename": d.filename, "rows": d.row_count} for d in sets]}
