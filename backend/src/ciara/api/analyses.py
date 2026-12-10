import hashlib
import json
import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..db import AnalysisRun, Artifact, Claim, ConsentLog, Dataset, LineageEvent, Relationship, get_session
import duckdb
from sqlalchemy import select

from ..engine.analysis import AnalysisError, aggregate_metric, build_plan, metric_contract, sql_expr
from ..engine.joins import blocked_message, open_joined, related_columns
from ..engine.profile import open_table
from ..engine.evidence import build_claim, derive, render_claim, stats_claim, validate_claim
from ..engine.report import box_figure, build_figure, chart_spec, check_box_matches_table, check_chart_matches_table, render_html
from ..engine.planner import plan_question
from ..engine.sqlgate import SqlDenied, execute_readonly_sql
from ..engine.stats import StatsError, run as stats_run
from ..llm.router import PlannerUnavailable, plan_json
from .relationships import view as view_rel
from ..tools.schemas import AggregateMetricArgs

router = APIRouter(prefix="/api/analyses", tags=["analyses"])


class AnalysisRequest(BaseModel):
    dataset_id: str
    question: str = Field(min_length=3, max_length=300)
    as_of: date | None = None  # defaults to today; tests pin it


def run_dir(run_id: str) -> Path:
    d = settings.storage_dir / "runs" / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_artifact(db: Session, run_id: str, kind: str, name: str, content: str) -> str:
    path = run_dir(run_id) / name
    path.write_text(content, encoding="utf-8")
    sha = hashlib.sha256(content.encode()).hexdigest()
    art = Artifact(id=str(uuid.uuid4()), run_id=run_id, kind=kind, uri=str(path), sha256=sha, metadata_json={"name": name})
    db.add(art)
    db.add(LineageEvent(run_id=run_id, kind="artifact", tool=kind, output_hash=sha, policy_outcome="allowed"))
    return sha


def aggregate_core(db: Session, ds: Dataset, question: str, as_of: date, planner: dict | None = None) -> dict:
    card = ds.profile_json
    run_id = str(uuid.uuid4())
    related = related_for(db, ds)
    plan_card = {**card, "columns": card["columns"] + [{"name": n, "physical_type": "VARCHAR", "role": "dimension",
                                                         "semantic_type": "category"} for n in related]}
    plan, metric, assumptions = build_plan(question, plan_card, as_of)
    args = AggregateMetricArgs.model_validate(plan.steps[0].args)
    opener, columns, note = table_opener(db, ds, args.group_by[0], related)
    if note:
        assumptions.append(note)
    if args.period:
        time_col = next(c for c in card["columns"] if c["name"] == metric["time_column"])
        if any(w["code"] == "DATE_AMBIGUOUS" for w in time_col.get("warnings", [])):
            raise AnalysisError("DATE_AMBIGUOUS", f"'{time_col['name']}' could be dd/mm or mm/dd; confirm the format before a period question.")
    result = aggregate_metric(args, metric, columns, opener)
    if result.get("join"):
        assumptions.append(f"{result['join']['unmatched']:,} row(s) had no match in the related file and are shown as '(not matched)'.")

    derived = derive(result)
    evidence = {**result, "derived": derived}
    spec, figure = build_figure(chart_spec(result), result)
    claim = build_claim(result, derived)
    sentence, spans = render_claim(claim, evidence)
    errors = check_chart_matches_table(figure, result) + validate_claim(sentence, spans, claim, evidence)
    checks = {
        "group totals reconcile to independent total": result["metadata"]["reconciled"],
        "chart values equal table values": not any(e["code"] == "CHART_TABLE_MISMATCH" for e in errors),
        "every number in the sentence is bound to the result": not any(e["code"].startswith("CLAIM") for e in errors),
    }

    db.add(AnalysisRun(id=run_id, question=question, plan_json={**plan.model_dump(), "planner": planner},
                       model_id=planner["envelope"]["model"] if planner else "rules", temperature=0, status="failed" if errors else "complete"))
    save_artifact(db, run_id, "result_table", "result.json", json.dumps(evidence, default=str))
    save_artifact(db, run_id, "chart_spec", "chart.json", json.dumps({"spec": spec, "figure": figure}))
    db.add(Claim(id=str(uuid.uuid4()), run_id=run_id, text_template=claim["text_template"],
                 evidence_json={"claim": claim, "spans": spans}, validation_status="failed" if errors else "valid"))
    report_url = None
    if not errors:  # export is blocked unless every check passes
        report = render_html(title=f"{result['metadata']['metric']} by {result['columns'][0]}", question=question,
                             sentence=sentence, result=result, spec=spec, figure=figure, assumptions=assumptions,
                             dataset={"filename": ds.filename, "sha256": ds.sha256, "row_count": ds.row_count},
                             checks=checks, run_id=run_id)
        save_artifact(db, run_id, "report_html", "report.html", report)
        report_url = f"/api/analyses/{run_id}/report.html"
    db.commit()
    return {
        "kind": "aggregate", "run_id": run_id, "plan": plan.model_dump(), "assumptions": assumptions, "planner": planner,
        "result": {"columns": result["columns"], "rows": result["rows"], "metadata": result["metadata"]},
        "chart": {"spec": spec, "figure": figure}, "sentence": sentence, "claim": claim, "spans": spans,
        "checks": checks, "errors": errors, "report_url": report_url,
    }


@router.get("/{run_id}/report.html")
def get_report(run_id: str):
    try:
        uuid.UUID(run_id)  # also blocks path traversal
    except ValueError:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Report not found"})
    path = settings.storage_dir / "runs" / run_id / "report.html"
    if not path.exists():
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Report not found"})
    return FileResponse(path, media_type="text/html")


class CompareRequest(BaseModel):
    dataset_id: str
    outcome: str  # a column, or a working metric id (e.g. net_sales) evaluated per row
    group: str


NUMERIC = ("INT", "DOUBLE", "FLOAT", "DECIMAL", "REAL", "NUMERIC", "HUGEINT")
MAX_ROWS = 1_000_000


@router.post("/compare")
def compare(req: CompareRequest, db: Session = Depends(get_session)):
    """Compare an outcome across a grouping column (or two numeric columns). The engine routes the method."""
    try:
        return compare_core(db, dataset_or_404(db, req.dataset_id), req.outcome, req.group)
    except (AnalysisError, StatsError) as e:
        raise HTTPException(422, {"code": e.code, "message": e.message})


def compare_core(db: Session, ds: Dataset, outcome: str, group: str, planner: dict | None = None) -> dict:
    card = ds.profile_json
    cols = {c["name"]: c for c in card["columns"]}
    req = CompareRequest(dataset_id=ds.id, outcome=outcome, group=group)
    outcome_sql, unit, outcome_kind = outcome_expr(req.outcome, card, cols)
    related = related_for(db, ds)
    if req.group in related:
        group_kind = "category"
    elif req.group in cols:
        g = cols[req.group]
        group_kind = "numeric" if any(t in g["physical_type"].upper() for t in NUMERIC) and g["semantic_type"] not in ("identifier", "category", "boolean") else "category"
        if group_kind == "category" and g["semantic_type"] == "identifier":
            raise AnalysisError("GROUP_IS_ID", f"'{req.group}' is an ID; group by a category instead.")
    else:
        raise AnalysisError("COLUMN_NOT_FOUND", f"No column {req.group}")
    opener, _, _ = table_opener(db, ds, req.group, related)
    con = duckdb.connect()
    try:
        opener(con)
        n = con.execute("SELECT count(*) FROM t").fetchone()[0]
        sample = f" USING SAMPLE reservoir({MAX_ROWS} ROWS) REPEATABLE (42)" if n > MAX_ROWS else ""
        gsql = f'"{req.group}"' if group_kind == "numeric" else f'"{req.group}"::VARCHAR'
        df = con.execute(f"SELECT {outcome_sql} AS y, {gsql} AS g FROM t{sample}").df()
    finally:
        con.close()
    res = stats_run(df, "y", "g", {"y": outcome_kind, "g": group_kind})
    res["sampled"] = bool(sample)
    for r in res.get("describe", []):
        r[req.group] = r.pop("g")
    claim, derived = stats_claim(res, req.outcome, req.group, unit)
    evidence = {"stats": res, "derived": derived}
    sentence, spans = render_claim(claim, evidence)
    errors = validate_claim(sentence, spans, claim, evidence)
    chart = None
    if "describe" in res:
        spec, fig = box_figure(res, req.group, req.outcome, unit)
        errors += check_box_matches_table(fig, res, req.group)
        chart = {"spec": spec, "figure": fig}
    run_id = str(uuid.uuid4())
    db.add(AnalysisRun(id=run_id, question=f"compare {req.outcome} by {req.group}", plan_json={"tool": "run_stats", "method": res["method"], "args": req.model_dump(), "planner": planner},
                       model_id=planner["envelope"]["model"] if planner else "rules:router", temperature=0, status="failed" if errors else "complete"))
    save_artifact(db, run_id, "stats_result", "stats.json", json.dumps(evidence, default=str))
    db.add(Claim(id=str(uuid.uuid4()), run_id=run_id, text_template=claim["text_template"], evidence_json={"claim": claim, "spans": spans},
                 validation_status="failed" if errors else "valid"))
    db.commit()
    return {"kind": "compare", "run_id": run_id, "method": res["method"], "rejected": res["rejected"], "result": res,
            "sentence": sentence, "claim": claim, "chart": chart, "warnings": res["warnings"], "errors": errors, "planner": planner}


def dataset_or_404(db: Session, dataset_id: str) -> Dataset:
    ds = db.get(Dataset, dataset_id)
    if not ds:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Dataset not found"})
    return ds


PLANNER_FALLBACK = {"METRIC_UNDEFINED", "COLUMN_NOT_FOUND", "NEEDS_CLARIFICATION"}


@router.post("")
def run_analysis(req: AnalysisRequest, db: Session = Depends(get_session)):
    """Rules first (fast, deterministic). If they cannot read the question, the LLM planner picks one engine action."""
    ds = dataset_or_404(db, req.dataset_id)
    as_of = req.as_of or date.today()
    try:
        return aggregate_core(db, ds, req.question, as_of)
    except AnalysisError as e:
        if e.code not in PLANNER_FALLBACK:
            raise HTTPException(422, {"code": e.code, "message": e.message})
        rules_error = e
    try:
        related = related_for(db, ds)
        plan, envelope = plan_question(req.question, ds.profile_json, related, plan_json)
        if envelope["provider"] != "ollama":
            db.add(ConsentLog(id=str(uuid.uuid4()), provider=envelope["provider"], model=envelope["model"], data_class="schema_only",
                              fields_sent=envelope["sent"]["columns"], purpose="plan a question (no cell values)",
                              user_decision="policy: names + stats only (user, 2026-12-10)"))
            db.commit()
        planner = {"action": plan["action"], "plan": plan, "envelope": envelope, "rules_said": rules_error.code}
        if plan["action"] == "aggregate":
            canonical = f"net sales by {plan['group_by']}" + (" last quarter" if plan["period"] == "last_quarter" else "")
            return aggregate_core(db, ds, canonical, as_of, planner)
        if plan["action"] == "compare":
            return compare_core(db, ds, plan["outcome"], plan["group"], planner)
        return sql_core(db, ds, plan["sql"], plan.get("purpose") or req.question, planner)
    except PlannerUnavailable:
        raise HTTPException(422, {"code": rules_error.code, "message": rules_error.message + " (The AI planner is unavailable.)"})
    except (AnalysisError, StatsError) as e:
        raise HTTPException(422, {"code": e.code, "message": e.message})


def sql_core(db: Session, ds: Dataset, sql: str, purpose: str, planner: dict) -> dict:
    """Read-only query result shown as a table with its SQL. No sentence: the model wrote the query, so the engine
    does not narrate numbers it cannot bind to a checked calculation."""
    try:
        result = execute_readonly_sql(sql, ds.profile_json, settings.storage_dir / "derived")
    except SqlDenied as e:
        raise AnalysisError(e.code, e.message)
    run_id = str(uuid.uuid4())
    db.add(AnalysisRun(id=run_id, question=purpose, plan_json={"tool": "execute_readonly_sql", "sql": result["sql"], "planner": planner},
                       model_id=planner["envelope"]["model"], temperature=0, status="complete"))
    save_artifact(db, run_id, "sql_result", "result.json", json.dumps(result, default=str))
    db.commit()
    return {"kind": "sql", "run_id": run_id, "result": result, "sentence": None, "planner": planner, "errors": [],
            "warnings": [{"code": "MODEL_WRITTEN_SQL", "message": "This table comes from a query the AI drafted; check the SQL before relying on it."}]}


def related_for(db: Session, ds: Dataset) -> dict:
    rels = [view_rel(r) for r in db.scalars(select(Relationship).where(Relationship.approved.is_(True)))]
    cards = {d.id: d.profile_json for d in db.scalars(select(Dataset))}
    return related_columns(ds.id, ds.profile_json, rels, cards)


def table_opener(db: Session, ds: Dataset, column: str, related: dict):
    """Opener for view t over the current snapshot, joined to an approved related file when `column` lives there."""
    card, derived = ds.profile_json, settings.storage_dir / "derived"
    columns = {c["name"] for c in card["columns"]}
    if column not in related:
        r = card["reader"]
        return (lambda con: open_table(con, Path(r["read_path"]), r["kind"], derived, check_rows=False)), columns, None
    link = related[column]
    rel = link["rel"]
    if not link["safe"]:
        raise AnalysisError("JOIN_MULTIPLIES_MEASURE", blocked_message(column, rel))
    dim = db.get(Dataset, rel["right_dataset_id"]).profile_json
    note = (f"'{column}' comes from {rel['right_filename']}, joined on {rel['left_column']} = {rel['right_column']} "
            f"(approved, {rel['cardinality'].replace('_', '-')}).")
    return (lambda con: open_joined(con, card, dim, rel, column, derived)), columns | {column}, note


def outcome_expr(name: str, card: dict, cols: dict) -> tuple[str, str | None, str]:
    if name in cols:
        c = cols[name]
        numeric = any(t in c["physical_type"].upper() for t in NUMERIC) and c["semantic_type"] not in ("identifier",)
        if not numeric and c["parse"] and c["parse"].get("kind") == "number":
            raise AnalysisError("COLUMN_NEEDS_PARSING", f"'{name}' holds numbers as text; convert it first.")
        return f'"{name}"' if numeric else f'"{name}"::VARCHAR', c.get("unit"), "numeric" if numeric else "category"
    metric = metric_contract(name, card)  # raises METRIC_UNDEFINED
    return sql_expr(metric["formula_ast"]["expr"], set(cols)), metric["unit"], "numeric"
