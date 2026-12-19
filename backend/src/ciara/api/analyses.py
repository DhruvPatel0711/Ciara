import hashlib
import json
import re
import uuid
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..db import AnalysisRun, Artifact, Claim, ConsentLog, Dataset, LineageEvent, Relationship, get_session
import duckdb
from sqlalchemy import select

from ..engine.analysis import AnalysisError, aggregate_metric, build_plan, compare_intent, find_metric, metric_contract, sql_expr
from ..engine.calculate import calculate, calculate_claim
from ..engine.joins import blocked_message, open_joined, related_columns
from ..engine.profile import open_table, qi
from ..engine.evidence import build_claim, derive, fmt, render_claim, stats_claim, validate_claim
from ..engine.report import (box_figure, build_figure, calculate_figure, chart_spec, check_box_matches_table, check_chart_matches_table,
                             check_forecast_matches_table, forecast_figure, pie_figure)
from ..engine.forecast import build_forecast, forecast_claim, forecast_result, forecast_series, is_forecast, monthly_series
from ..engine.export import render_docx, render_html, render_pdf, render_xlsx
from ..engine.change import build_change, change_claim, compute_change, is_change
from ..engine.periods import TIME_RE
from ..engine.pii import is_personal, mask
from ..engine.planner import more_calculations, plan_question, refuse_question, shared_result
from ..engine.shapes import shape_sql
from ..engine.sqlgate import SqlDenied, execute_readonly_sql
from ..engine.sqltraps import sql_risks
from ..engine.stats import SRM_NAME, StatsError, fifths, run as stats_run, segment_reversal, srm_check
from ..engine.together import plain_words
from ..engine.understand import PERIOD, PIE, PLAIN, asks_time_without_dates, default_calculation, group_names, in_words, offered, read_question, tokens, versus
from ..llm.router import PlannerUnavailable, plan_json
from .relationships import view as view_rel
from .runs import current_run, emit, step
from ..tools.schemas import AggregateMetricArgs, CalculateArgs
from ..engine.semantics import is_numeric_type

router = APIRouter(prefix="/api/analyses", tags=["analyses"])


class AnalysisRequest(BaseModel):
    dataset_id: str
    question: str = Field(min_length=3, max_length=300)
    as_of: date | None = None  # defaults to today; tests pin it
    after: str | None = Field(None, max_length=36)  # the plan or run just before this question in the chat, so 'now by city' has something to change


def run_dir(run_id: str) -> Path:
    d = settings.storage_dir / "runs" / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_artifact(db: Session, run_id: str, kind: str, name: str, content: str | bytes) -> str:
    data = content.encode() if isinstance(content, str) else content
    path = run_dir(run_id) / name
    path.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    art = Artifact(id=str(uuid.uuid4()), run_id=run_id, kind=kind, uri=str(path), sha256=sha, metadata_json={"name": name})
    db.add(art)
    db.add(LineageEvent(run_id=run_id, kind="artifact", tool=kind, output_hash=sha, policy_outcome="allowed"))
    return sha


def aggregate_core(db: Session, ds: Dataset, question: str, as_of: date, planner: dict | None = None) -> dict:
    card = ds.profile_json
    run_id = str(uuid.uuid4())
    related = related_for(db, ds)
    plan, metric, assumptions = build_plan(question, plan_card_for(card, related), as_of)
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
    step("validating", "Checking the chart and every number in the sentence")
    sentence, spans = render_claim(claim, evidence)
    errors = check_chart_matches_table(figure, result) + validate_claim(sentence, spans, claim, evidence)
    checks = {
        ("group totals reconcile to independent total" if result["metadata"]["additive"]
         else "overall value computed over all rows, not added up from groups"): result["metadata"]["reconciled"] is not False,
        "chart values equal table values": not any(e["code"] == "CHART_TABLE_MISMATCH" for e in errors),
        "every number in the sentence is bound to the result": not any(e["code"].startswith("CLAIM") for e in errors),
    }

    db.add(AnalysisRun(id=run_id, question=question, plan_json={**plan.model_dump(), "planner": planner,
                                                                    "replay": action_replay(ds, {"action": "aggregate", "question": question}, as_of, planner)},
                       model_id=planner["envelope"]["model"] if planner else "rules", temperature=0, status="failed" if errors else "complete"))
    save_artifact(db, run_id, "result_table", "result.json", json.dumps(evidence, default=str))
    save_artifact(db, run_id, "chart_spec", "chart.json", json.dumps({"spec": spec, "figure": figure}))
    db.add(Claim(id=str(uuid.uuid4()), run_id=run_id, text_template=claim["text_template"],
                 evidence_json={"claim": claim, "spans": spans}, validation_status="failed" if errors else "valid"))
    report_url = None
    if not errors:  # export is blocked unless every check passes
        meta, group = result["metadata"], result["columns"][0]
        period = meta["period"]["label"] if meta["period"] else "whole file"
        report_url = save_report(db, run_id, {
            "title": f"{meta['metric']} by {group}", "question": question, "run_id": run_id, "sentence": sentence,
            "dataset": dataset_view(ds), "scope": f"period: {period} · rows in scope: {meta['rows_in_scope']:,} of {ds.row_count:,}",
            "tables": [{"caption": spec["title"], "rows": result["rows"], "columns": [
                {"key": group, "label": group.replace("_", " ").title(), "style": "text"},
                {"key": meta["metric_id"], "label": meta["metric"] + (" (₹)" if meta["unit"] == "INR" else ""), "style": meta["format"]},
                {"key": "row_count", "label": "Rows", "style": "int"}]}],
            "charts": [{"spec": spec, "figure": figure}],
            "method": {"lines": [f"Definition: {meta['definition']}. Computed by DuckDB from the current snapshot of the file."],
                       "sql": meta["sql"], "params": meta["params"]},
            "checks": checks, "assumptions": assumptions + ["Descriptive only: no cause is implied."]})
    db.commit()
    return {
        "kind": "aggregate", "run_id": run_id, "plan": plan.model_dump(), "assumptions": assumptions, "planner": planner,
        "result": {"columns": result["columns"], "rows": result["rows"], "metadata": result["metadata"]},
        "chart": {"spec": spec, "figure": figure}, "sentence": sentence, "claim": claim, "spans": spans,
        "checks": checks, "errors": errors, "report_url": report_url,
    }


def calculate_core(db: Session, ds: Dataset, args: CalculateArgs, as_of: date, question: str | None = None, planner: dict | None = None,
                   notes: list[str] | None = None) -> dict:
    """X4a: one checked calculation on any file. Answers in the aggregate shape, so the Board, exports and Chat read it as they are."""
    related, said = related_for(db, ds), notes  # a re-run or a follow-up starts from what was asked, not from what the pie needed
    joined = next((c for c in (args.group_by, *(f.column for f in args.filters)) if c in related), "")  # one related column a question
    opener, columns, note = table_opener(db, ds, joined, related)
    step("computing", "Calculating over every row")
    pie, wanted = args.chart == "pie" and bool(args.group_by), args
    if pie:
        args = args.model_copy(update={"top": min(args.top, 5), "rest": "other"})  # more than six parts cannot be told apart
    result = calculate(args, ds.profile_json, columns, opener, as_of)
    if pie and not result["metadata"]["shares"]:
        if result["metadata"]["kind"] == "count_distinct":
            why = f"Some {result['metadata']['metric'].lower()} are in more than one group, so they are not parts of a whole. The pie shows rows instead."
            args = CalculateArgs.model_validate({**args.model_dump(), "metric": None, "how": "count", "column": None})
            result = calculate(args, ds.profile_json, columns, opener, as_of)
        else:
            why = f"{result['metadata']['metric']} does not add up to a whole, so this is drawn as bars, not a pie."
        notes = [*(notes or []), why]
    if pie and result["metadata"]["shares"]:
        result["metadata"]["chart"] = "pie"
    meta, (key, mid, _) = result["metadata"], result["columns"]
    assumptions = [*(notes or []), f"{meta['metric']} = {meta['definition']} (working definition, not certified).", *([note] if note else []), *result.pop("notes")]
    if result["join"]:
        assumptions.append(f"{result['join']['unmatched']:,} row(s) had no match in the related file and are shown as '(not matched)'.")
    claim, derived = calculate_claim(result)
    evidence = {**result, "derived": derived}
    drawn = calculate_figure(result)
    step("validating", "Checking the chart and every number in the sentence")
    sentence, spans = render_claim(claim, evidence)
    errors = (check_chart_matches_table(drawn[1], result) if drawn else []) + validate_claim(sentence, spans, claim, evidence)
    checks = {"every row is counted in exactly one group": True,  # calculate() raises otherwise
              **({"group totals reconcile to independent total": True} if meta["additive"] else {}),
              **({"chart values equal table values": not any(e["code"] == "CHART_TABLE_MISMATCH" for e in errors)} if drawn else {}),
              "every number in the sentence is bound to the result": not any(e["code"].startswith("CLAIM") for e in errors)}
    title = meta["metric"] + ("" if key == "scope" else f" by {key.replace('_', ' ')}")
    run_id, question = str(uuid.uuid4()), question or f"{title}, {meta['scope']}"
    db.add(AnalysisRun(id=run_id, question=question, plan_json={
        "tool": "calculate", "planner": planner,
        "replay": action_replay(ds, {"action": "calculate", "args": wanted.model_dump(), "question": question, "notes": said}, as_of, planner)},
        model_id=planner["envelope"]["model"] if planner else "rules", temperature=0, status="failed" if errors else "complete"))
    save_artifact(db, run_id, "result_table", "result.json", json.dumps(evidence, default=str))
    db.add(Claim(id=str(uuid.uuid4()), run_id=run_id, text_template=claim["text_template"], evidence_json={"claim": claim, "spans": spans},
                 validation_status="failed" if errors else "valid"))
    chart = {"spec": drawn[0], "figure": drawn[1]} if drawn else None  # the app draws a pie from the shares; the report gets its own figure
    shown = chart
    if meta.get("chart") == "pie":
        shown = {"spec": {**drawn[0], "mark": "pie", "alt_text": drawn[0]["alt_text"].replace("Bar chart", "Pie chart", 1)}, "figure": pie_figure(result, drawn[0]["title"])}
        errors += check_chart_matches_table(shown["figure"], result)
    report_url = None
    if not errors:
        report_url = save_report(db, run_id, {
            "title": title, "question": question, "run_id": run_id, "sentence": sentence, "dataset": dataset_view(ds),
            "scope": f"{meta['scope']} · rows in scope: {meta['rows_in_scope']:,} of {ds.row_count:,}",
            "tables": [{"caption": title, "rows": result["rows"], "columns": [
                {"key": key, "label": key.replace("_", " ").title(), "style": "text"},
                {"key": mid, "label": meta["metric"] + (" (₹)" if meta["unit"] == "INR" else ""), "style": meta["format"]},
                {"key": "row_count", "label": "Rows", "style": "int"}]}],
            "charts": [shown] if shown else [],
            "method": {"lines": [f"Definition: {meta['definition']}. Computed by DuckDB from the current snapshot of the file."], "sql": meta["sql"], "params": meta["params"]},
            "checks": checks, "assumptions": assumptions + ["Descriptive only: no cause is implied."]})
    db.commit()
    return {"kind": "aggregate", "run_id": run_id, "assumptions": assumptions, "planner": planner,
            "result": {"columns": result["columns"], "rows": result["rows"], "metadata": meta}, "chart": chart, "sentence": sentence,
            "claim": claim, "spans": spans, "checks": checks, "errors": errors, "report_url": report_url}


class CalculateRequest(BaseModel):
    dataset_id: str
    args: CalculateArgs
    as_of: date | None = None


@router.post("/calculate")
def calculate_route(req: CalculateRequest, db: Session = Depends(get_session)):
    """Count, add up, average, rank, split or follow time, on any file."""
    try:
        return execute(db, dataset_or_404(db, req.dataset_id), {"action": "calculate", "args": req.args.model_dump()}, req.as_of or date.today(), None)
    except AnalysisError as e:
        raise HTTPException(422, {"code": e.code, "message": e.message})


def change_core(db: Session, ds: Dataset, question: str, as_of: date) -> dict:
    card = ds.profile_json
    spec = build_change(question, card, as_of)
    opener, columns, _ = table_opener(db, ds, "", {})
    result = compute_change(spec, columns, opener)
    meta = result["metadata"]
    assumptions = [f"{meta['metric']} = {meta['definition']} (working definition, not certified)."] + [w["message"] for w in result["warnings"]]
    claim, derived = change_claim(result)
    evidence = {**result, "derived": derived}
    spec_c = chart_spec(result)
    spec_c["sort"], spec_c["title"] = "natural", f"{meta['metric']}: {derived['cur_label']} against earlier periods"
    spec_c, figure = build_figure(spec_c, result)
    step("validating", "Checking the chart and every number in the sentence")
    sentence, spans = render_claim(claim, evidence)
    errors = check_chart_matches_table(figure, result) + validate_claim(sentence, spans, claim, evidence)
    checks = {"percent changes computed by the engine from the table": True,
              "chart values equal table values": not any(e["code"] == "CHART_TABLE_MISMATCH" for e in errors),
              "every number in the sentence is bound to the result": not any(e["code"].startswith("CLAIM") for e in errors)}
    run_id = str(uuid.uuid4())
    db.add(AnalysisRun(id=run_id, question=question, plan_json={"tool": "period_change", "periods": [r["period"] for r in result["rows"]],
                                                      "replay": action_replay(ds, {"action": "change", "question": question}, as_of, None)},
                       model_id="rules", temperature=0, status="failed" if errors else "complete"))
    save_artifact(db, run_id, "result_table", "result.json", json.dumps(evidence, default=str))
    db.add(Claim(id=str(uuid.uuid4()), run_id=run_id, text_template=claim["text_template"], evidence_json={"claim": claim, "spans": spans},
                 validation_status="failed" if errors else "valid"))
    report_url = None
    if not errors:
        rows = [{**r, "change": None if r["key"] == "current" else meta["pct_change"].get(r["key"])} for r in result["rows"]]
        report_url = save_report(db, run_id, {
            "title": f"{meta['metric']}: period change", "question": question, "run_id": run_id, "sentence": sentence,
            "dataset": dataset_view(ds), "scope": f"data from {meta['data_range'][0]} to {meta['data_range'][1]}",
            "tables": [{"caption": "Periods compared", "rows": rows, "columns": [
                {"key": "period", "label": "Period", "style": "text"},
                {"key": meta["metric_id"], "label": meta["metric"] + (" (₹)" if meta["unit"] == "INR" else ""), "style": meta["format"]},
                {"key": "change", "label": "Current vs this period", "style": "pct"},
                {"key": "row_count", "label": "Rows", "style": "int"}]}],
            "charts": [{"spec": spec_c, "figure": figure}],
            "method": {"lines": [f"Definition: {meta['definition']}. Each period filtered on {spec['metric']['time_column']} (start inclusive, end exclusive).",
                                 "Percent change = (current − earlier) ÷ |earlier|, computed by the engine."], "sql": meta["sql"], "params": []},
            "checks": checks, "assumptions": assumptions + ["Descriptive only: no cause is implied."]})
    db.commit()
    return {"kind": "aggregate", "run_id": run_id, "assumptions": assumptions, "planner": None,
            "result": {"columns": result["columns"], "rows": result["rows"], "metadata": meta},
            "chart": {"spec": spec_c, "figure": figure}, "sentence": sentence, "claim": claim, "spans": spans,
            "warnings": result["warnings"], "checks": checks, "errors": errors, "report_url": report_url, "derived": derived}


def forecast_core(db: Session, ds: Dataset, question: str, as_of: date) -> dict:
    spec = build_forecast(question, ds.profile_json, as_of)
    opener, columns, _ = table_opener(db, ds, "", {})
    step("computing", "Building the monthly series and backtesting the models")
    series = monthly_series(spec, columns, opener)
    result = forecast_result(spec, series, forecast_series(series["values"], spec["horizon"]))
    meta = result["metadata"]
    claim, derived = forecast_claim(result)
    evidence = {**result, "derived": derived}
    spec_c, figure = forecast_figure(result)
    step("validating", "Checking the chart and every number in the sentence")
    sentence, spans = render_claim(claim, evidence)
    errors = check_forecast_matches_table(figure, result) + validate_claim(sentence, spans, claim, evidence)
    shown = meta["model"] != "seasonal_naive"
    assumptions = [f"{meta['metric']} = {meta['definition']} (working definition, not certified).",
                   f"Seasonal pattern (STL): strength {meta['seasonal_strength']:.2f} on a 0–1 scale; the peak month is {meta['peak_month']}.",
                   ("A forecast is an estimate from past months only; it does not know about events the data does not show." if shown else
                    "No model beat the same month last year on the backtest, so the numbers shown are that baseline, not a forecast.")]
    checks = {"model shown only if it beat the same month last year on a 12-month backtest": True,  # select() enforces it
              "chart values equal table values": not any(e["code"] == "CHART_TABLE_MISMATCH" for e in errors),
              "every number in the sentence is bound to the result": not any(e["code"].startswith("CLAIM") for e in errors)}
    run_id = str(uuid.uuid4())
    db.add(AnalysisRun(id=run_id, question=question, plan_json={"tool": "forecast", "model": meta["model"], "horizon": spec["horizon"],
                                                      "replay": action_replay(ds, {"action": "forecast", "question": question}, as_of, None)},
                       model_id="rules", temperature=0, status="failed" if errors else "complete"))
    save_artifact(db, run_id, "result_table", "result.json", json.dumps(evidence, default=str))
    db.add(Claim(id=str(uuid.uuid4()), run_id=run_id, text_template=claim["text_template"], evidence_json={"claim": claim, "spans": spans},
                 validation_status="failed" if errors else "valid"))
    report_url = None
    if not errors:
        money = meta["format"]
        report_url = save_report(db, run_id, {
            "title": f"{meta['metric']}: monthly forecast", "question": question, "run_id": run_id, "sentence": sentence,
            "dataset": dataset_view(ds), "scope": f"{meta['history_months']} complete months, data from {meta['data_range'][0]} to {meta['data_range'][1]}",
            "tables": [{"caption": "Monthly history and forecast", "rows": result["rows"], "columns": [
                {"key": "month", "label": "Month", "style": "text"}, {"key": "kind", "label": "Type", "style": "text"},
                {"key": meta["metric_id"], "label": meta["metric"] + (" (₹)" if meta["unit"] == "INR" else ""), "style": money},
                {"key": "lo", "label": "95% low", "style": money}, {"key": "hi", "label": "95% high", "style": money},
                {"key": "seasonal", "label": "Seasonal part (STL)", "style": money}]},
                {"caption": "Backtest on the last 12 months (average miss a month)", "rows": [
                    {"model": n, "mae": v} for n, v in [("same month last year", meta["mae_naive"]), *meta["mae"].items()]],
                 "columns": [{"key": "model", "label": "Model", "style": "text"}, {"key": "mae", "label": "Average miss", "style": money}]}],
            "charts": [{"spec": spec_c, "figure": figure}],
            "method": {"lines": [f"Definition: {meta['definition']}, added up per calendar month on {spec['metric']['time_column']}.",
                                 "STL (period 12, robust) splits the series into trend, seasonal part and remainder.",
                                 "Backtest: each model is fitted on all but the last 12 months and scored by its average absolute miss "
                                 "on those 12; the same month last year is the baseline to beat.",
                                 f"Shown: {meta['model_name']}" + (", refitted on all months, with its 95% prediction range." if shown else ".")],
                       "sql": meta["sql"], "params": []},
            "checks": checks, "assumptions": assumptions})
    db.commit()
    return {"kind": "aggregate", "run_id": run_id, "assumptions": assumptions, "planner": None,
            "result": {"columns": result["columns"], "rows": result["rows"], "metadata": meta},
            "chart": {"spec": spec_c, "figure": figure}, "sentence": sentence, "claim": claim, "spans": spans,
            "warnings": result["warnings"], "checks": checks, "errors": errors, "report_url": report_url, "derived": derived}


def action_replay(ds: Dataset, action: dict, as_of: date | None, planner: dict | None) -> dict:
    """What a dashboard tile re-runs: the approved action through execute(), never the planner again."""
    return {"dataset_id": ds.id, "kind": "action", "action": action, "as_of": as_of.isoformat() if as_of else None, "planner": planner}


def dataset_view(ds: Dataset) -> dict:
    return {"filename": ds.filename, "sha256": ds.sha256, "row_count": ds.row_count}


def save_report(db: Session, run_id: str, report: dict) -> str:
    """Report object + its HTML. PDF and XLSX render from the same object on first download."""
    save_artifact(db, run_id, "report_object", "report.json", json.dumps(report, default=str))
    save_artifact(db, run_id, "report_html", "report.html", render_html(report))
    return f"/api/analyses/{run_id}/report.html"  # .pdf / .xlsx / .docx sit beside it


EXPORTS = {"html": ("text/html", None),
           "pdf": ("application/pdf", render_pdf),
           "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", render_xlsx),
           "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", render_docx)}


@router.get("/{run_id}/report.{ext}")
def get_report(run_id: str, ext: str, db: Session = Depends(get_session)):
    try:
        uuid.UUID(run_id)  # also blocks path traversal
    except ValueError:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Report not found"})
    if ext not in EXPORTS:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Report format not available"})
    media, render = EXPORTS[ext]
    folder = settings.storage_dir / "runs" / run_id
    path = folder / f"report.{ext}"
    if not path.exists():
        obj = folder / "report.json"
        if render is None or not obj.exists():  # no report object means a check failed: export is blocked
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "Report not found"})
        save_artifact(db, run_id, f"report_{ext}", path.name, render(json.loads(obj.read_text(encoding="utf-8"))))
        db.commit()
    headers = {} if ext == "html" else {"Content-Disposition": f'attachment; filename="ciara-{run_id[:8]}.{ext}"'}
    return FileResponse(path, media_type=media, headers=headers)


class CompareRequest(BaseModel):
    dataset_id: str
    outcome: str  # a column, or a working metric id (e.g. net_sales) evaluated per row
    group: str
    expected_split: dict[str, float] | None = None  # experiment design shares; checked for sample-ratio mismatch
    segment: str | None = None  # a column to check the 2-group difference within (Simpson's paradox)


MAX_ROWS = 1_000_000


@router.post("/compare")
def compare(req: CompareRequest, db: Session = Depends(get_session)):
    """Compare an outcome across a grouping column (or two numeric columns). The engine routes the method."""
    try:
        return compare_core(db, dataset_or_404(db, req.dataset_id), req.outcome, req.group, expected_split=req.expected_split, segment=req.segment)
    except (AnalysisError, StatsError) as e:
        raise HTTPException(422, {"code": e.code, "message": e.message})


def compare_core(db: Session, ds: Dataset, outcome: str, group: str, planner: dict | None = None,
                 expected_split: dict | None = None, segment: str | None = None) -> dict:
    card = ds.profile_json
    cols = {c["name"]: c for c in card["columns"]}
    req = CompareRequest(dataset_id=ds.id, outcome=outcome, group=group, expected_split=expected_split, segment=segment)
    if segment and segment not in cols:
        raise AnalysisError("COLUMN_NOT_FOUND", f"No column {segment}")
    outcome_sql, unit, outcome_kind = outcome_expr(req.outcome, card, cols)
    related = related_for(db, ds)
    if req.group in related:
        group_kind = "category"
    elif req.group in cols:
        g = cols[req.group]
        code = CODE_NAME.search(req.group) and (g.get("distinct") or 0) <= 12  # payment_type 1 to 5 names kinds of payment; 4 is not twice 2
        group_kind = "numeric" if is_numeric_type(g["physical_type"]) and g["semantic_type"] not in ("identifier", "category", "boolean") and not code else "category"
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
        seg = f', "{segment}"::VARCHAR AS s' if segment else ""
        df = con.execute(f"SELECT {outcome_sql} AS y, {gsql} AS g{seg} FROM t{sample}").df()
    finally:
        con.close()
    srm = None
    if group_kind == "category" and (expected_split or re.search(SRM_NAME, req.group.lower().replace("_", " "))):
        srm = srm_check(df["g"].dropna().value_counts().to_dict(), expected_split)  # raises before any effect is computed
    res = stats_run(df[["y", "g"]], "y", "g", {"y": outcome_kind, "g": group_kind})
    res["srm"] = srm
    if res["method"] == "correlation" and (steps := fifths(df[["y", "g"]], "y", "g")):
        res["describe"] = steps  # two numbers: the outcome in five steps of the other, for the chart
    if segment and outcome_kind == "numeric":
        res["segments"], reversal = segment_reversal(df.dropna(), "y", "g", "s")
        if reversal:
            res["warnings"].insert(0, reversal)
    res["sampled"] = bool(sample)
    for r in res.get("describe", []):
        r[req.group] = r.pop("g")
    meds = {str(r[req.group]): r["median"] for r in res.get("describe", [])}
    if res["method"] != "correlation":
        res["gaps"] = {a: {b: meds[b] - meds[a] for b in meds} for a in meds}  # gaps[a][b]: how far median b is above median a
    claim, derived = stats_claim(res, req.outcome, req.group, unit)
    evidence = {"stats": res, "derived": derived}
    step("validating", "Checking the chart and every number in the sentence")
    sentence, spans = render_claim(claim, evidence)
    errors = validate_claim(sentence, spans, claim, evidence)
    plain = plain_words(res, req.outcome, req.group)
    chart = None
    if "describe" in res:
        spec, fig = box_figure(res, req.group, req.outcome, unit)
        errors += check_box_matches_table(fig, res, req.group)
        chart = {"spec": spec, "figure": fig}
    run_id = str(uuid.uuid4())
    db.add(AnalysisRun(id=run_id, question=f"compare {req.outcome} by {req.group}", plan_json={"tool": "run_stats", "method": res["method"], "args": req.model_dump(), "planner": planner,
                                                                                         "replay": {"dataset_id": ds.id, "kind": "compare", "args": req.model_dump(exclude={"dataset_id"}), "planner": planner}},
                       model_id=planner["envelope"]["model"] if planner else "rules:router", temperature=0, status="failed" if errors else "complete"))
    save_artifact(db, run_id, "stats_result", "stats.json", json.dumps(evidence, default=str))
    db.add(Claim(id=str(uuid.uuid4()), run_id=run_id, text_template=claim["text_template"], evidence_json={"claim": claim, "spans": spans},
                 validation_status="failed" if errors else "valid"))
    report_url = None
    if not errors:
        report_url = save_report(db, run_id, compare_report(ds, run_id, req, res, sentence, chart, unit, plain))
    db.commit()
    return {"kind": "compare", "run_id": run_id, "method": res["method"], "rejected": res["rejected"], "result": res,
            "sentence": sentence, "plain": plain, "claim": claim, "chart": chart, "warnings": res["warnings"], "errors": errors,
            "planner": planner, "report_url": report_url, "unit": unit}  # the UI shows ₹ only on money outcomes


def compare_report(ds: Dataset, run_id: str, req: CompareRequest, res: dict, sentence: str, chart: dict | None, unit: str | None, plain: str) -> dict:
    money = "inr" if unit == "INR" else "num"
    e = res["effect"]
    test_rows = [{"item": "Method", "value": res["method"].replace("_", " ")},
                 {"item": res["test"]["name"] + " p-value", "value": fmt(res["test"]["p"], "p").lstrip("= ")}]
    if e.get("value") is not None:
        ci = f" (95% CI {fmt(e['ci_low'], 'r')} to {fmt(e['ci_high'], 'r')})" if e.get("ci_low") is not None else ""
        test_rows.append({"item": f"Effect ({e['kind'].replace('_', ' ')})", "value": fmt(e["value"], "r") + ci})
    tables = [{"caption": "Test result", "rows": test_rows, "columns": [
        {"key": "item", "label": "", "style": "text"}, {"key": "value", "label": "Value", "style": "text"}]}]
    if res.get("describe"):
        tables.insert(0, {"caption": f"{req.outcome.replace('_', ' ')} by {req.group.replace('_', ' ')}", "rows": res["describe"], "columns": [
            {"key": req.group, "label": req.group.replace("_", " ").title(), "style": "text"}, {"key": "n", "label": "n", "style": "int"},
            *[{"key": k, "label": k.title() if k != "q1" and k != "q3" else k.upper(), "style": money} for k in ("median", "mean", "q1", "q3")]]})
    if res.get("segments"):
        tables.append({"caption": f"Within each {req.segment.replace('_', ' ')}", "rows": res["segments"], "columns": [
            {"key": "segment", "label": req.segment.replace("_", " ").title(), "style": "text"}, {"key": "mean_a", "label": f"Mean {res['segments'][0]['a']}", "style": money},
            {"key": "mean_b", "label": f"Mean {res['segments'][0]['b']}", "style": money}, {"key": "difference", "label": "Difference", "style": money},
            {"key": "n", "label": "n", "style": "int"}]})
    if res.get("posthoc"):
        tables.append({"caption": "Pairwise comparisons (Holm-adjusted)", "rows": [
            {"pair": f"{x['a']} vs {x['b']}", "p": fmt(x["p"], "p").lstrip("= "), "adj": fmt(x["p_adjusted"], "p").lstrip("= ")} for x in res["posthoc"]],
            "columns": [{"key": "pair", "label": "Pair", "style": "text"}, {"key": "p", "label": "p", "style": "text"},
                        {"key": "adj", "label": "Adjusted p", "style": "text"}]})
    checks = {"every number in the sentence is bound to the result": True}
    if chart:
        checks["box plot values equal the group summary"] = True
    dropped = res.get("n_dropped_missing_or_suppressed") or 0
    return {
        "title": f"{req.outcome.replace('_', ' ').capitalize()} across {req.group.replace('_', ' ')}", "question": f"compare {req.outcome} by {req.group}",
        "run_id": run_id, "sentence": sentence, "dataset": dataset_view(ds),
        "scope": f"rows used: {res['n']:,} of {ds.row_count:,}" + (f" ({dropped:,} left out: missing or small groups)" if dropped else "")
                 + (" · random sample" if res.get("sampled") else ""),
        "tables": tables, "charts": [chart] if chart else [],
        "method": {"lines": [f"Method chosen by the engine: {res['method'].replace('_', ' ')}."]
                   + [f"Not {x['method'].replace('_', ' ')}: {x['why']}." for x in res["rejected"]]},
        "checks": checks,
        "assumptions": [plain] + [w["message"] for w in res["warnings"]] + ["Association only: no cause is implied."]}


def dataset_or_404(db: Session, dataset_id: str) -> Dataset:
    ds = db.get(Dataset, dataset_id)
    if not ds:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Dataset not found"})
    if (ds.profile_json or {}).get("stage") in ("preview", "failed"):  # big file: full card still running or it failed
        raise HTTPException(409, {"code": "PROFILE_PENDING", "message": "The data card is still being built for this file. Try again when it is ready."})
    return ds


CARD_OUTDATED = ("This file's data card was made by an older version of Ciara and no longer matches the file. "
                 "Upload the file again to use it.")
def refused(db: Session, ds: Dataset, question: str, e: AnalysisError | StatsError, as_of: date, after: str | None = None) -> HTTPException:
    """A question that got no answer is kept and counted like any other, and comes back with questions that would work."""
    db.rollback()
    db.add(AnalysisRun(id=str(uuid.uuid4()), question=question, status="refused", temperature=0, model_id="rules",
                       plan_json={"dataset_id": ds.id, "problem": {"code": e.code, "message": e.message}, "after": after}))
    db.commit()
    return HTTPException(422, {"code": e.code, "message": e.message, "options": ways_on(question, e, ds.profile_json, as_of)})


def ways_on(question: str, e: AnalysisError | StatsError, card: dict, as_of: date) -> list[str]:
    if e.code == "PERIOD_AMBIGUOUS":
        if m := re.search(r"\b(last|previous|this) year\b", question, re.I):
            return [question[: m.start()] + f"{m.group(1).lower()} {kind} year" + question[m.end():] for kind in ("calendar", "financial")]
        if m := re.search(r"\bq([1-4])\s+(20\d\d)\b", question, re.I):
            n, y = m.group(1), int(m.group(2))
            return [question[: m.start()] + x + question[m.end():] for x in (f"calendar Q{n} {y}", f"Q{n} FY{y}-{str(y + 1)[2:]}")]
    return [] if e.code in ("QUESTION_REFUSED", "CARD_OUTDATED") else offered(card, as_of)


PLANNER_FALLBACK = {"METRIC_UNDEFINED", "COLUMN_NOT_FOUND", "NEEDS_CLARIFICATION"}


@router.post("")
def run_analysis(req: AnalysisRequest, db: Session = Depends(get_session)):
    """Plan and run in one call (no approval step)."""
    ds = dataset_or_404(db, req.dataset_id)
    as_of = req.as_of or date.today()
    try:
        p = plan_or_broad(db, ds, req.question, as_of, req.after)
        if p["planner"] and ds.profile_json.get("data_class") in ("personal", "sensitive"):
            return {"kind": "plan", **save_plan(db, ds, req.question, as_of, p)}  # AI-read question on personal data: user approves first
        return finish(db, ds, req.question, execute(db, ds, p["action"], as_of, p["planner"]), p, as_of)
    except (AnalysisError, StatsError) as e:
        raise refused(db, ds, req.question, e, as_of, req.after)


@router.post("/plan")
def plan_analysis(req: AnalysisRequest, db: Session = Depends(get_session)):
    """Decide what to run and say it in plain words. Nothing is calculated until the plan is approved."""
    ds = dataset_or_404(db, req.dataset_id)
    as_of = req.as_of or date.today()
    try:
        p = plan_or_broad(db, ds, req.question, as_of, req.after)
    except AnalysisError as e:
        raise refused(db, ds, req.question, e, as_of, req.after)
    return save_plan(db, ds, req.question, as_of, p)


def save_plan(db: Session, ds: Dataset, question: str, as_of: date, p: dict) -> dict:
    plan_id = str(uuid.uuid4())
    db.add(AnalysisRun(id=plan_id, question=question, status="waiting_for_user", temperature=0,
                       plan_json={**p, "dataset_id": ds.id, "as_of": as_of.isoformat()},
                       model_id=p["planner"]["envelope"]["model"] if p["planner"] else "rules"))
    db.commit()
    emit(plan_id, "queued", question)
    emit(plan_id, "waiting_for_user", "Plan ready; nothing runs until you approve it")
    return {"plan_id": plan_id, **p}


def pending_plan(db: Session, plan_id: str) -> AnalysisRun:
    row = db.get(AnalysisRun, plan_id)
    if not row or row.status != "waiting_for_user":
        raise HTTPException(409, {"code": "PLAN_NOT_PENDING", "message": "This plan was already run or cancelled; ask again."})
    return row


@router.post("/plans/{plan_id}/approve")
def approve_plan(plan_id: str, db: Session = Depends(get_session)):
    row = pending_plan(db, plan_id)
    p = row.plan_json
    row.status = "approved"
    db.commit()
    emit(plan_id, "running", "Calculating in the engine")
    token = current_run.set(plan_id)
    try:
        ds, as_of = dataset_or_404(db, p["dataset_id"]), date.fromisoformat(p["as_of"])
        out = finish(db, ds, row.question, execute(db, ds, p["action"], as_of, p["planner"]), p, as_of)
    except (AnalysisError, StatsError) as e:
        emit(plan_id, "failed", f"{e.code}: {e.message}")
        raise HTTPException(422, {"code": e.code, "message": e.message, "options": ways_on(row.question, e, ds.profile_json, as_of)})
    except Exception:
        emit(plan_id, "failed", "Internal error")
        raise
    finally:
        current_run.reset(token)
    row.plan_json = {**p, "run_id": out["run_id"]}
    db.commit()
    errors = out.get("errors") or []
    emit(plan_id, "failed" if errors else "complete", f"{errors[0]['code']}: {errors[0]['message']}" if errors else out["run_id"])
    return out


class PlanEdit(BaseModel):
    question: str | None = Field(None, min_length=3, max_length=300)  # re-plan from new words
    sql: str | None = Field(None, min_length=1, max_length=4000)  # replace the AI-drafted SQL; the gate checks it at run time


@router.post("/plans/{plan_id}/edit")
def edit_plan(plan_id: str, req: PlanEdit, db: Session = Depends(get_session)):
    """Replace a waiting plan with an edited one. The old plan is closed; the new one waits for approval like any plan."""
    row = pending_plan(db, plan_id)
    p = row.plan_json
    ds, as_of = dataset_or_404(db, p["dataset_id"]), date.fromisoformat(p["as_of"])
    if req.sql is not None and p["action"]["action"] == "sql":
        note = "You edited the SQL; the SQL gate checks it again before it runs."
        question = row.question
        new = {"action": {**{k: v for k, v in p["action"].items() if k != "template"}, "sql": req.sql}, "planner": p["planner"], "steps": p["steps"], "after": p.get("after"),
               "assumptions": p["assumptions"] + ([note] if note not in p["assumptions"] else [])}
    elif req.question is not None and req.sql is None:
        question = req.question
        try:
            new = plan_or_broad(db, ds, question, as_of, p.get("after"))
        except AnalysisError as e:
            raise refused(db, ds, question, e, as_of, p.get("after"))
    else:
        raise HTTPException(422, {"code": "PLAN_EDIT_INVALID", "message": "Send a new question, or new SQL for a SQL plan."})
    row.status = "edited"
    db.commit()
    emit(plan_id, "cancelled", "Edited; replaced by a new plan")
    return {**save_plan(db, ds, question, as_of, new), "replaces": plan_id}


@router.post("/plans/{plan_id}/cancel")
def cancel_plan(plan_id: str, db: Session = Depends(get_session)):
    pending_plan(db, plan_id).status = "cancelled"
    db.commit()
    emit(plan_id, "cancelled", "Cancelled by you")
    return {"plan_id": plan_id, "status": "cancelled"}


def plan_card_for(card: dict, related: dict) -> dict:
    return {**card, "columns": card["columns"] + [{"name": n, "physical_type": "VARCHAR", "role": "dimension",
                                                   "semantic_type": "category"} for n in related]}


CODE_NAME = re.compile(r"(type|id|code|class|category|kind|status|segment|channel|region)$", re.I)


class Unread(AnalysisError):
    """The rules could not read these words and the AI is not there to: answered with a default that says so."""

    def __init__(self, words: list[str], lead: str = ""):
        super().__init__("NEEDS_CLARIFICATION", "The question was not clear.")
        self.words, self.lead = [w for w in words if w not in BROAD_WORDS], lead  # `lead`: what is known to be in the way


BROAD_WORDS = set("run full scale analysis analyse analyze analytic overview summary summarise summarize explore insight everything "
                  "report reports comprehensive thorough deep dive indepth create make prepare generate write give complete detailed detail help understand explain simply important interesting know something anything".split())


def plan_or_broad(db: Session, ds: Dataset, question: str, as_of: date, after: str | None = None) -> dict:
    return {**broad_or_plan(db, ds, question, as_of, after), "after": after}


COMMON = set("day week month quarter year time date hour minute people person".split())  # words of any question ('how much do people tip'), not a wish for that column


def names_in(filename: str, card: dict | None) -> set[str]:
    return {t for n in [filename, *(c["name"] for c in (card or {}).get("columns", []))] for t in tokens(n)}


def held_elsewhere(db: Session, ds: Dataset, words: list[str]) -> dict[str, list[str]]:
    """Each word this file has no column for, with the uploaded files that do have one. The engine looks; the AI is not asked."""
    known = names_in(ds.filename, ds.profile_json) | COMMON | {t for c in ds.profile_json["columns"] for v in group_names(c) for t in tokens(str(v["value"]))}  # 'South' is a group here
    others = [(d.filename, names_in(d.filename, d.profile_json)) for d in db.scalars(select(Dataset).order_by(Dataset.created_at.desc()))
              if d.id != ds.id and d.filename != ds.filename]
    held = {w: files for w in dict.fromkeys(words) if w.isalpha() and not set(tokens(w)) & known and (files := list(dict.fromkeys(f for f, names in others if set(tokens(w)) & names)))}
    look = [c["name"] for c in ds.profile_json["columns"] if c["role"] == "dimension" and c["semantic_type"] == "category" and 20 < c["distinct"] <= 5000 and not is_personal(c)]
    if held and look:  # the card keeps 20 values a column: 'India' is in the covid file, and india_sales.csv is not the place to look
        opener, columns, _ = table_opener(db, ds, "", {})
        with duckdb.connect() as con:
            opener(con)
            for name in set(look) & columns:
                for (v,) in con.execute(f"SELECT DISTINCT lower({qi(name)}::VARCHAR) FROM t WHERE lower({qi(name)}::VARCHAR) IN ({', '.join('?' * len(held))})", list(held)).fetchall():
                    held.pop(v, None)
                if not held:
                    break
    return held


def missing_note(db: Session, ds: Dataset, words: list[str], by_ai: bool = False) -> str:
    """'This file has nothing called review', plus the uploaded file that does. Only for words no column carries."""
    known = names_in(ds.filename, ds.profile_json)
    words = [w for w in dict.fromkeys(words) if not set(tokens(w)) <= known and not w.isdigit()]
    if not words:
        return ""
    held = held_elsewhere(db, ds, words)
    has = dict.fromkeys(f for files in held.values() for f in files)
    found = f" Your file {' and '.join(list(has)[:2])} may have it." if has else ""
    if len(words) > 1 and not by_ai:  # often another language or a longer wish, not missing data
        return f"Without the AI, Ciara could not read {', '.join(repr(w) for w in words[:4])}.{found}"
    return f"This file has nothing called {' or '.join(repr(w) for w in words[:3])}.{found}"


def broad_or_plan(db: Session, ds: Dataset, question: str, as_of: date, after: str | None) -> dict:
    """A question too broad to read ("all analysis") still gets an answer: a default the file supports, said up front.
    Only NEEDS_CLARIFICATION falls back; a metric the file cannot give (METRIC_UNDEFINED) stays an honest refusal."""
    try:
        return plan_core(db, ds, question, as_of, after)
    except AnalysisError as e:
        if e.code != "NEEDS_CLARIFICATION":
            raise
        asked = e
    card, related = ds.profile_json, related_for(db, ds)
    if card.get("candidate_questions"):
        picked = offered(card, as_of)[0]
        p = plan_core(db, ds, picked, as_of)
    else:
        cols = card["columns"]
        few = lambda c: 2 <= (c.get("distinct") or 0) <= 12  # noqa: E731  (a code or category: a group, never an outcome)
        measures = sorted((c for c in cols if c.get("role") == "measure" and not few(c)), key=lambda c: c.get("semantic_type") != "currency")
        groups = sorted((c for c in cols if few(c) and (c.get("role") == "dimension" or c.get("role") == "measure")),
                        key=lambda c: (c["distinct"] < 3, not CODE_NAME.search(c["name"]), c["distinct"]))  # a named code with 3+ values first
        if not (measures and groups and measures[0].get("semantic_type") == "currency"):  # customers, places, reviews: any file has rows to count by something
            args = default_calculation(card).model_copy(update={"chart": "pie" if PIE.search(question.lower()) else None})
            p = calculate_plan(db, ds, args, [], None, related, as_of)
            picked = in_words(args, card, {c["name"] for c in card["columns"]}, as_of)
        else:
            outcome, group = measures[0]["name"], groups[0]["name"]
            guard_group(db, ds, group, related)
            p = {"action": {"action": "compare", "outcome": outcome, "group": group}, "planner": None,
                 "assumptions": ["This shows an association, not a cause."], "steps": compare_steps(outcome, group)}
            picked = f"{outcome.replace('_', ' ')} across {group.replace('_', ' ')}"
    if isinstance(asked, Unread):
        lead = asked.lead or missing_note(db, ds, asked.words) or "Your question was broad."
        p["broad"] = f"{lead} Ciara answered: {picked}. Ask for something narrower to change it."
    else:
        p["broad"] = f"Your question was broad ({asked.message}), so Ciara answered: {picked}. Ask for something narrower to change it."
    p["assumptions"] = [p["broad"], *p["assumptions"]]
    return p


def said_broad(out: dict, p: dict) -> dict:
    """The answer to a broad question carries the note saying what was picked, so it is never read as the question asked."""
    if p.get("broad"):
        out["assumptions"] = [p["broad"], *out.get("assumptions", [])]
    return out


def finish(db: Session, ds: Dataset, question: str, out: dict, p: dict, as_of: date) -> dict:
    """What a chat answer carries besides its result: the note on what was picked, the calculations the AI asked for after seeing
    the totals, and what the next question needs to change this one."""
    row = db.get(AnalysisRun, out["run_id"])
    row.plan_json = {**row.plan_json, "asked": question, "after": p.get("after")}
    db.commit()
    if "more" not in out:  # an overview already holds its own
        out["more"], out["more_by"] = look_again(db, ds, question, out, p, as_of), "ai"
    return said_broad(out, p)


WHY = re.compile(r"\b(why|reasons?|explain|what (drove|moved|made|caused|is behind|was behind))\b")


def look_again(db: Session, ds: Dataset, question: str, out: dict, p: dict, as_of: date) -> list[dict]:
    """Up to two more checked calculations. Not for a file with personal data (the user approved one calculation, not these), and not
    with the local model (slow, and the benchmark shows it plans poorly). A failure here never costs the answer."""
    planner, card = p["planner"], ds.profile_json
    by_cloud = bool(planner) and planner["envelope"]["provider"] != "ollama"
    if out["kind"] != "aggregate" or out["errors"] or out["result"]["metadata"].get("model") or card.get("data_class") in ("personal", "sensitive"):
        return []
    if not (by_cloud or (not planner and WHY.search(question.lower()))) or not (shown := shared_result(out, card)):
        return []
    step("computing", "Looking at the totals again")
    more = []
    try:
        calcs, envelope = more_calculations(question, p["action"].get("args") or {"question": p["action"].get("question")}, shown, card,
                                              lambda s, u, sc: plan_json(s, u, sc, quick=True))
        log_consent(db, envelope, "choose more calculations from the totals (no rows)")
    except (AnalysisError, PlannerUnavailable):
        return []
    for calc in calcs:
        try:
            got = execute(db, ds, {"action": "calculate", "args": calc}, as_of, {"action": "calculate", "envelope": envelope, "rules_said": "SECOND_LOOK"})
        except AnalysisError:
            continue
        row = db.get(AnalysisRun, got["run_id"])
        row.plan_json = {**row.plan_json, "extra_of": out["run_id"]}
        db.commit()
        more.append(got)
    return more


def log_consent(db: Session, envelope: dict, purpose: str) -> None:
    if envelope["provider"] == "ollama":
        return
    db.add(ConsentLog(id=str(uuid.uuid4()), provider=envelope["provider"], model=envelope["model"], data_class="summaries_and_groups",
                      fields_sent=envelope["sent"]["columns"], purpose=purpose, user_decision="policy: summaries + group names, no rows (user, 2026-12-18)"))
    db.commit()


def ran_before(db: Session, ds: Dataset, after: str | None, as_of: date) -> list[dict]:
    """The last three questions of this chat on this file, newest first: {question, action, args when it was one calculation}."""
    out = []
    while after and len(out) < 3:
        row = db.get(AnalysisRun, after)
        p = (row.plan_json if row else None) or {}
        replay = p.get("replay") or {}
        if (p.get("dataset_id") or replay.get("dataset_id")) != ds.id:
            break
        action = p.get("action") or replay.get("action") or ({"action": "compare", **replay["args"]} if replay.get("kind") == "compare" else {})
        out.append({"question": p.get("asked") or row.question, "action": action, "args": action_args(action, ds.profile_json, as_of)})
        after = p.get("after")
    return out


def action_args(action: dict, card: dict, as_of: date) -> CalculateArgs | None:
    """An earlier answer as one calculation, so a follow-up can change part of it."""
    if action.get("action") == "calculate":
        return CalculateArgs.model_validate(action["args"])
    if action.get("action") == "aggregate":
        try:
            a = build_plan(action["question"], card, as_of)[0].steps[0].args
        except AnalysisError:  # grouped by a related file's column, or the card changed since
            return None
        period = PERIOD.search(re.sub(r"[^a-z0-9]+", " ", action["question"].lower())) if a["period"] else None
        return CalculateArgs(metric=a["metric"], group_by=a["group_by"][0], period=period.group() if period else None)
    if action.get("action") == "compare":
        if any(m["id"] == action["outcome"] for m in card.get("candidate_metrics", [])):
            return CalculateArgs(metric=action["outcome"], group_by=action["group"])
        c = next((c for c in card["columns"] if c["name"] == action["outcome"]), None)
        return CalculateArgs(how="avg", column=c["name"], group_by=action["group"]) if c and c["role"] == "measure" else None
    return None


def calculate_plan(db: Session, ds: Dataset, args: CalculateArgs, notes: list[str], question: str | None, related: dict, as_of: date,
                   planner: dict | None = None) -> dict:
    for c in (args.group_by, *(f.column for f in args.filters)):
        if c:
            guard_group(db, ds, c, related)
    words = in_words(args, ds.profile_json, {c["name"] for c in ds.profile_json["columns"]} | set(related), as_of)
    if planner:
        notes = [*notes, f"The AI read your question as: {words}."]
    return {"action": {"action": "calculate", "args": args.model_dump(), "question": question, "notes": notes}, "planner": planner, "assumptions": notes,
            "steps": [f"Work out {words}.", "Check that every row is counted once and that totals agree with an independent total.",
                      "Draw the chart from the same table and write one sentence; every number in it must point to a table cell."]}


def plan_core(db: Session, ds: Dataset, question: str, as_of: date, after: str | None = None) -> dict:
    """Rules first (fast, deterministic). If they cannot read the question, the LLM planner picks one engine action."""
    refuse_question(question, ds.profile_json)  # skill S1.4: before the rules, so nothing reads a refused question
    from .replies import read_request, request_plan  # it runs calculations through this module

    last = db.get(AnalysisRun, after) if after else None
    if last and (last.plan_json or {}).get("dataset_id", ((last.plan_json or {}).get("replay") or {}).get("dataset_id")) != ds.id:
        last = None
    asked_for = None if compare_intent(question, ds.profile_json) else read_request(question, last)
    if asked_for and asked_for["action"] != "full":
        return request_plan(asked_for)
    related = related_for(db, ds)
    if is_forecast(question):  # A2: rules only, and a refusal here is final (never handed to the planner)
        question = named_metric(question, ds.profile_json)
        spec = build_forecast(question, ds.profile_json, as_of)
        m = spec["metric"]
        return {"action": {"action": "forecast", "question": question}, "planner": None,
                "assumptions": [f"{m['name']} = {m['definition']} (working definition, not certified).",
                                "Only complete calendar months are used; a month with no rows stops the forecast."],
                "steps": [f"Add up {m['name']} for every complete month and show its seasonal pattern (STL).",
                          "Fit exponential smoothing and seasonal ARIMA on all but the last 12 months; measure each one's miss on those 12 "
                          "against the same month last year.",
                          f"Show a model's forecast for the next {spec['horizon']} month(s) only if it beat that baseline; otherwise show "
                          "the baseline, labelled as untested."]}
    spec = None
    pair = None if compare_intent(question, ds.profile_json) else versus(question, ds.profile_json)
    if pair:  # 'online vs store': two groups of one column, before 'vs' is read as two periods
        read = read_question(pair[0], ds.profile_json, as_of, None, ds.filename)
        if read["args"] and read["args"].group_by == pair[1]["column"]:
            args = CalculateArgs.model_validate({**read["args"].model_dump(), "filters": [*(f.model_dump() for f in read["args"].filters), pair[1]]})
            return calculate_plan(db, ds, args, read["notes"], question, related, as_of)
    if not pair and is_change(question):  # period-over-period: rules only, the planner has no change action
        try:
            spec = build_change(question, ds.profile_json, as_of)
        except AnalysisError as e:
            if e.message.startswith("Which period") and not TIME_RE.search(question.lower()) and (end := data_end(ds.profile_json)):
                q = f"{question} last month"  # 'why did sales drop?': the last full month the file holds, said in the answer
                as_of, said = min(as_of, end + timedelta(days=1)), "You did not say which month, so this is the last full month in the file."
                spec = build_change(q, ds.profile_json, as_of)
                m = spec["metric"]
                return {"action": {"action": "change", "question": q, "as_of": as_of.isoformat(), "notes": [said]}, "planner": None, "assumptions": [said],
                        "steps": [f"Compare {m['name']} in {spec['current'].label} with the month before and the same month last year."]}
            if e.code != "METRIC_UNDEFINED":  # 'which region is weak compared to others' names no metric: read on
                raise
    if spec:
        m = spec["metric"]
        return {"action": {"action": "change", "question": question}, "planner": None,
                "assumptions": [f"{m['name']} = {m['definition']} (working definition, not certified)."],
                "steps": [f"Compute {m['name']} for {spec['current'].label}, {spec['previous'].label} and {spec['last_year'].label} "
                          "(the same period last year, when the data has it).",
                          "If the current period is not complete, compare every period on the same first days only.",
                          "Compute the percent changes in the engine; the sentence leads with the same period last year."]}
    if asks_time_without_dates(question, ds.profile_json):  # known without the AI, which guesses here
        raise Unread([], "This file has no date column, so it cannot show anything over time.")
    card = plan_card_for(ds.profile_json, related)
    pie = PIE.search(question.lower())
    tpl = shape_sql(question, ds.profile_json)  # skill S1.3: a common shape filled into a fixed SQL template
    if tpl and tpl["name"] in ("top_n", "median", "share"):  # these words change the aggregation: never a plain total from the rules below
        return template_plan(db, ds, tpl, related)
    if pie:  # 'net sales by region as a pie': the rules below only draw bars
        before = ran_before(db, ds, after, as_of)
        read = read_question(question, card, as_of, before[0]["args"] if before else None, ds.filename)
        if read["args"]:
            return calculate_plan(db, ds, read["args"], read["notes"], None if read["follow"] else question, related, as_of)
    if hit := compare_intent(question, card):  # skill S1.2: compare wording, read by rules
        outcome, group = hit
        guard_group(db, ds, group, related)
        return {"action": {"action": "compare", "outcome": outcome, "group": group}, "planner": None,
                "assumptions": [f"Read as: is {outcome.replace('_', ' ')} different across {group.replace('_', ' ')}, or does it go with it? "
                                "This shows an association, not a cause."],
                "steps": compare_steps(outcome, group)}
    try:
        plan, metric, assumptions = build_plan(question, card, as_of)
        guard_group(db, ds, plan.steps[0].args["group_by"][0], related)
        return {"action": {"action": "aggregate", "question": question}, "planner": None, "assumptions": assumptions,
                "steps": aggregate_steps(metric, plan.steps[0].args)}
    except AnalysisError as e:
        if e.code not in PLANNER_FALLBACK:
            raise
        rules_error = e
    if tpl:
        return template_plan(db, ds, tpl, related)
    before = ran_before(db, ds, after, as_of)
    read = read_question(question, card, as_of, before[0]["args"] if before else None, ds.filename)  # X4b: near names, defaults and follow-ups, by rules
    if read["args"]:
        return calculate_plan(db, ds, read["args"], read["notes"], None if read["follow"] else question, related, as_of)
    if asked_for and not [w for w in read["unread"] if w not in BROAD_WORDS]:  # 'run full scale analysis', and nothing else named
        return request_plan(asked_for)
    if not (rules_error.code != "NEEDS_CLARIFICATION" and read["unread"] and re.search(r"\b(by|per|each|how many)\b", question.lower())):  # 'churn by region' names its measure: refused, not swapped
        rules_error = Unread(read["unread"])
    # Policy (plan: Privacy): a file with personal or sensitive columns is planned by the local model only.
    data_class = ds.profile_json.get("data_class", "internal")
    personal = data_class in ("personal", "sensitive")
    cloud_ok = not personal or settings.cloud_with_personal
    said = [{"question": b["question"], "ran": b["args"].model_dump(exclude_none=True) if b["args"] else b["action"]} for b in reversed(before)]
    try:
        plan, envelope = plan_question(question, ds.profile_json, related, lambda s, u, sc: plan_json(s, u, sc, allow_cloud=cloud_ok),
                                       said, groups=not (personal and cloud_ok))  # a personal file's group names stay on this computer
    except AnalysisError as e:
        if e.code == "PLAN_SCHEMA_INVALID":
            if isinstance(rules_error, Unread):  # an unusable plan is no plan: the default answers, and says so
                raise rules_error
            raise AnalysisError(e.code, missing_note(db, ds, list(held_elsewhere(db, ds, read["unread"])), by_ai=True) or e.message)
        if e.code == "NEEDS_CLARIFICATION" and (held := held_elsewhere(db, ds, read["unread"])):  # the AI asks back; the engine knows which file has it
            raise Unread([], missing_note(db, ds, list(held), by_ai=True))
        raise
    except PlannerUnavailable:
        if isinstance(rules_error, Unread):
            raise rules_error
        if not cloud_ok:
            raise AnalysisError("PII_CLOUD_BLOCKED", rules_error.message + " This file has personal data, so only the local model may plan it, "
                                "and it did not answer. Start Ollama and try again, or ask in words the rules understand.")
        held = missing_note(db, ds, list(held_elsewhere(db, ds, read["unread"])), by_ai=True)
        raise AnalysisError(rules_error.code, (held or rules_error.message) + " (The AI planner is unavailable.)")
    if envelope["provider"] != "ollama" and not cloud_ok:  # defence in depth: the router must not have gone to the cloud
        raise AnalysisError("PII_CLOUD_BLOCKED", "This file has personal data; a cloud model may not plan it.")
    log_consent(db, envelope, "plan a question (no rows)")
    calc = plan.get("calc") or {}
    by = next((c for c in ds.profile_json["columns"] if c["name"] == calc.get("group_by")), None)
    if plan["action"] == "calculate" and calc.get("how") in ("avg", "median") and not calc["filters"] and by and by["role"] == "measure" and by["distinct"] > 50:
        plan = {**plan, "action": "compare", "outcome": calc["column"], "group": by["name"]}  # 'do longer trips tip more?': two numbers, not 4,320 groups
    planner = {"action": plan["action"], "plan": plan, "envelope": envelope, "rules_said": rules_error.code}
    if plan["action"] == "compare":
        guard_group(db, ds, plan["group"], related)
        assumptions = []
        action = {"action": "compare", "outcome": plan["outcome"], "group": plan["group"]}
        steps = compare_steps(plan["outcome"], plan["group"])
    elif plan["action"] == "calculate":
        p = calculate_plan(db, ds, CalculateArgs.model_validate({**plan["calc"], "chart": "pie" if pie else None}), [], question, related, as_of, planner)
        action, assumptions, steps = p["action"], p["assumptions"], p["steps"]
    else:
        assumptions = []
        action = {"action": "sql", "sql": plan["sql"], "purpose": plan.get("purpose") or question}
        steps = ["Run a read-only query that the AI drafted (shown below); the SQL gate checks it first.",
                 "Show the table with its SQL. No sentence: the engine does not narrate a query it did not build."]
    if planner["envelope"]["provider"] != "ollama" and not personal and action["action"] == "calculate":
        steps.append("Let the AI look at the totals and ask for up to two more calculations; each is checked the same way.")
    p = {"action": action, "planner": planner, "assumptions": assumptions, "steps": steps}
    missing = [str(w) for w in plan.get("missing") or [] if len(tokens(str(w))) <= 2 and set(tokens(str(w))) <= set(tokens(question)) - PLAIN]
    if note := missing_note(db, ds, list(held_elsewhere(db, ds, read["unread"])) or missing, by_ai=True):  # the engine, not the AI, confirms that it is missing
        p["broad"] = f"{note} Ciara answered the closest question this file can."
        p["assumptions"] = [p["broad"], *assumptions]
    return p


def data_end(card: dict) -> date | None:
    """Latest date in the file's date column, or None when there is none."""
    col = next((c for c in card["columns"] if c["role"] == "timestamp"), None)
    try:
        return date.fromisoformat(str(col["max"])[:10]) if col and col.get("max") else None
    except ValueError:
        return None


def named_metric(question: str, card: dict) -> str:
    """'What will I sell next month?' names no metric; the file's money total is what is sold."""
    metrics = card.get("candidate_metrics", [])
    if find_metric(question.lower(), metrics) or not re.search(r"\b(sell|sold|earn|make)\b", question.lower()):
        return question
    total = next((m for m in metrics if m.get("kind") == "sum" and m.get("unit") == "INR"), None)
    return f"{question} ({total['say'][0]})" if total else question


def template_plan(db: Session, ds: Dataset, tpl: dict, related: dict) -> dict:
    guard_group(db, ds, tpl["group"], related)
    return {"action": {"action": "sql", "sql": tpl["sql"], "purpose": tpl["purpose"], "template": tpl["name"]}, "planner": None,
            "assumptions": [f"Read as: {tpl['purpose']} (a fixed query template; the SQL is shown below)."],
            "steps": ["Run a fixed read-only query template that the rules filled in (shown below); the SQL gate checks it first.",
                      "Show the table with its SQL."]}


def compare_steps(outcome: str, group: str) -> list[str]:
    return [f"Compare {outcome.replace('_', ' ')} across {group.replace('_', ' ')}; "
            "the engine picks the test from the data (group count, skew, sample size).",
            "Draw a box plot from the group summary and check it matches.",
            "Write one sentence that reports an association, not a cause; every number points to the result."]


def aggregate_steps(metric: dict, args: dict) -> list[str]:
    group = args["group_by"][0].replace("_", " ")
    period = f" in {args['period']['label']}" if args.get("period") else " over the whole file"
    return [f"Add up {metric['name']} ({metric['definition']}) for each {group}{period}.",
            "Check that the group totals add up to an independent total.",
            "Draw a bar chart from the same table and check it matches.",
            "Write one sentence; every number in it must point to a table cell."]


def execute(db: Session, ds: Dataset, action: dict, as_of: date, planner: dict | None) -> dict:
    try:
        return run_action(db, ds, action, as_of, planner)
    except duckdb.BinderException:  # the saved card names columns the file does not have; the message would quote them
        raise AnalysisError("CARD_OUTDATED", CARD_OUTDATED)


def run_action(db: Session, ds: Dataset, action: dict, as_of: date, planner: dict | None) -> dict:
    if action["action"] == "aggregate":
        return aggregate_core(db, ds, action["question"], as_of, planner)
    if action["action"] == "compare":
        return compare_core(db, ds, action["outcome"], action["group"], planner)
    if action["action"] == "calculate":
        return calculate_core(db, ds, CalculateArgs.model_validate(action["args"]), as_of, action.get("question"), planner, action.get("notes"))
    if action["action"] == "change":
        out = change_core(db, ds, action["question"], date.fromisoformat(action["as_of"]) if action.get("as_of") else as_of)
        out = {**out, "assumptions": [*(action.get("notes") or []), *out["assumptions"]]}
        if WHY.search(action["question"].lower()) and not out["errors"]:
            from .drivers import split_runs

            if more := split_runs(db, ds, action["question"], date.fromisoformat(action["as_of"]) if action.get("as_of") else as_of):
                for m in more:  # part of this answer, not a question of its own
                    row = db.get(AnalysisRun, m["run_id"])
                    row.plan_json = {**row.plan_json, "extra_of": out["run_id"]}
                db.commit()
                out |= {"more": more, "more_by": "rules"}
        return out
    if action["action"] == "drivers":
        from .drivers import split_runs

        return split_runs(db, ds, action["question"], as_of, action["part"], action["group"])[0]
    if action["action"] == "forecast":
        return forecast_core(db, ds, action["question"], as_of)
    if action["action"] != "sql":
        from .replies import reply

        return reply(db, ds, action, as_of)
    return sql_core(db, ds, action["sql"], action["purpose"], planner, action.get("template"))


def sql_core(db: Session, ds: Dataset, sql: str, purpose: str, planner: dict | None, template: str | None = None) -> dict:
    """Read-only query result shown as a table with its SQL. No sentence: the model wrote the query, so the engine
    does not narrate numbers it cannot bind to a checked calculation."""
    try:
        result = execute_readonly_sql(sql, ds.profile_json, settings.storage_dir / "derived")
    except SqlDenied as e:
        raise AnalysisError(e.code, e.message)
    # shortcut: masks personal columns only when returned under their own name; an alias slips through (the SQL is shown for approval)
    personal = {c["name"] for c in ds.profile_json["columns"] if is_personal(c)} & set(result["columns"])
    result["rows"] = [{k: mask(v) if k in personal else v for k, v in r.items()} for r in result["rows"]]
    run_id = str(uuid.uuid4())
    db.add(AnalysisRun(id=run_id, question=purpose, plan_json={"tool": "execute_readonly_sql", "sql": result["sql"], "planner": planner,
                                                       "replay": action_replay(ds, {"action": "sql", "sql": sql, "purpose": purpose, "template": template}, None, planner)},
                       model_id=planner["envelope"]["model"] if planner else f"rules:{template}" if template else "user:sql", temperature=0, status="complete"))
    save_artifact(db, run_id, "sql_result", "result.json", json.dumps(result, default=str))
    db.commit()
    warning = ({"code": "RULES_TEMPLATE_SQL", "message": "This table comes from a fixed query template the rules filled in; the SQL is shown."} if template
               else {"code": "MODEL_WRITTEN_SQL", "message": "This table comes from a query the AI drafted; check the SQL before relying on it."} if planner
               else {"code": "EDITED_SQL", "message": "This table comes from SQL you edited; check it before relying on it."})
    doubts = [] if template else [{"code": "SQL_TRAP", "message": m} for m in sql_risks(result["sql"], ds.profile_json)]
    return {"kind": "sql", "run_id": run_id, "result": result, "sentence": None, "planner": planner, "errors": [], "warnings": [warning, *doubts]}


def related_for(db: Session, ds: Dataset) -> dict:
    rels = [view_rel(r) for r in db.scalars(select(Relationship).where(Relationship.approved.is_(True)))]
    cards = {d.id: d.profile_json for d in db.scalars(select(Dataset)) if "stage" not in (d.profile_json or {})}  # skip big files still profiling
    return related_columns(ds.id, ds.profile_json, rels, cards)


def guard_group(db: Session, ds: Dataset, column: str, related: dict) -> None:
    """No table, chart or test is broken down by a personal column: each group label would name a person."""
    cards = [ds.profile_json] + ([db.get(Dataset, related[column]["rel"]["right_dataset_id"]).profile_json] if column in related else [])
    if any(c["name"] == column and is_personal(c) for card in cards for c in card["columns"]):
        raise AnalysisError("PII_GROUP_BLOCKED", f"'{column}' holds personal data, so results are not broken down by it "
                            "(each group would name a person). Group by a category such as a city or channel instead.")


def table_opener(db: Session, ds: Dataset, column: str, related: dict):
    """Opener for view t over the current snapshot, joined to an approved related file when `column` lives there."""
    card, derived = ds.profile_json, settings.storage_dir / "derived"
    columns = {c["name"] for c in card["columns"]}
    guard_group(db, ds, column, related)
    if column not in related:
        r = card["reader"]
        return (lambda con: open_table(con, Path(r["read_path"]), r["kind"], derived, check_rows=False, whole_rows=bool(r.get("rejected_rows")))), columns, None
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
        numeric = is_numeric_type(c["physical_type"]) and c["semantic_type"] not in ("identifier",)
        if not numeric and c["parse"] and c["parse"].get("kind") == "number":
            raise AnalysisError("COLUMN_NEEDS_PARSING", f"'{name}' holds numbers as text; convert it first.")
        return f'"{name}"' if numeric else f'"{name}"::VARCHAR', c.get("unit"), "numeric" if numeric else "category"
    metric = metric_contract(name, card)  # raises METRIC_UNDEFINED
    if metric["kind"] != "sum":  # a ratio or distinct count has no per-row value to test
        raise AnalysisError("METRIC_UNDEFINED", f"'{metric['name']}' is a ratio or count across rows, not a per-row value; ask for it by a column instead.")
    return sql_expr(metric["formula_ast"]["expr"], set(cols)), metric["unit"], "numeric"
