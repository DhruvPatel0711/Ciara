"""A3: Bayesian A/B (on request only), difference-in-differences and the text codebook. Each returns tables plus a
report whose sentence holds no number; every number sits in an engine-computed table."""

from datetime import date as Date

import duckdb
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from ..db import Dataset, get_session
from ..engine import codebook as cb
from ..engine.analysis import AnalysisError
from ..engine.experiments import bayes_ab, did
from ..engine.pii import is_personal
from ..engine.profile import qi
from ..engine.stats import StatsError, srm_check
from ..llm.router import PlannerUnavailable, plan_json
from .analyses import dataset_or_404, guard_group, outcome_expr, table_opener
from .extra import column_of, record

router = APIRouter(prefix="/api/analyses", tags=["analyses"])


def fail(e: AnalysisError | StatsError):
    return HTTPException(422, {"code": e.code, "message": e.message})


def report_run(kind: str, run_id: str, url: str, result: dict, report: dict, warnings: list[dict]) -> dict:
    return {"kind": "report", "tool": kind, "run_id": run_id, "result": result, "warnings": warnings, "report_url": url,
            "report": {k: report[k] for k in ("title", "sentence", "scope", "tables", "method", "checks", "assumptions")}}


def save(db: Session, ds: Dataset, kind: str, args: dict, result: dict, report: dict, warnings: list[dict]) -> dict:
    run_id, url = record(db, ds, kind, args, result, report)
    return report_run(kind, run_id, url, result, report, warnings)


class BayesRequest(BaseModel):
    dataset_id: str
    outcome: str  # a 0/1 or true/false column
    group: str
    expected_split: dict[str, float] | None = None


@router.post("/bayes_ab")
def bayes(req: BayesRequest, db: Session = Depends(get_session)):
    ds = dataset_or_404(db, req.dataset_id)
    cols = {c["name"]: c for c in ds.profile_json["columns"]}
    try:
        for name in (req.outcome, req.group):
            if name not in cols:
                raise AnalysisError("COLUMN_NOT_FOUND", f"No column {name}")
        opener, _, _ = table_opener(db, ds, req.group, {})
        y, g = qi(req.outcome), qi(req.group)
        with duckdb.connect() as con:
            opener(con)
            values = {str(v).lower() for (v,) in con.execute(f"SELECT DISTINCT {y}::VARCHAR FROM t WHERE {y} IS NOT NULL LIMIT 3").fetchall()}
            if not values <= {"0", "1", "true", "false", "0.0", "1.0"}:
                raise AnalysisError("OUTCOME_NOT_BINARY", f"Bayesian A/B here reads a yes/no outcome (0/1 or true/false); '{req.outcome}' has other values. "
                                    "For an amount, use Compare groups.")
            rows = con.execute(f"SELECT {g}::VARCHAR, count(*), sum(CASE WHEN lower({y}::VARCHAR) IN ('1', 'true', '1.0') THEN 1 ELSE 0 END) "
                               f"FROM t WHERE {y} IS NOT NULL AND {g} IS NOT NULL GROUP BY 1").fetchall()
        counts = {k: (int(n), int(c)) for k, n, c in rows}
        srm = srm_check({k: n for k, (n, _) in counts.items()}, req.expected_split)  # raises before any effect
        res = bayes_ab(counts)
    except (AnalysisError, StatsError) as e:
        raise fail(e)
    res["srm"] = srm
    a, b = res["a"], res["b"]
    pr = res["priors"]
    report = {
        "title": f"Bayesian A/B: {req.outcome.replace('_', ' ')} for {b} vs {a}",
        "sentence": f"The probability that {b} converts better than {a}, and each arm's credible interval, are in the tables below "
                    "(posterior uncertainty given the model and the prior).",
        "scope": f"rows used: {sum(n for n, _ in counts.values()):,} of {ds.row_count:,}",
        "tables": [{"caption": "Posterior by arm (prior Beta(1, 1))", "rows": res["arms"], "columns": [
                        {"key": "group", "label": req.group.replace("_", " ").title(), "style": "text"}, {"key": "rows", "label": "Rows", "style": "int"},
                        {"key": "conversions", "label": "Conversions", "style": "int"}, {"key": "rate", "label": "Observed rate", "style": "pct"},
                        {"key": "lo", "label": "95% credible from", "style": "pct"}, {"key": "hi", "label": "to", "style": "pct"}]},
                   {"caption": f"Probability {b} beats {a}", "rows": [
                        {"prior": "Beta(1, 1), uniform", "p": pr["uniform"]["p_b_beats_a"]},
                        {"prior": "Beta(½, ½), Jeffreys (sensitivity)", "p": pr["jeffreys"]["p_b_beats_a"]}], "columns": [
                        {"key": "prior", "label": "Prior", "style": "text"}, {"key": "p", "label": f"P({b} beats {a})", "style": "pct"}]}],
        "method": {"lines": [res["method"], f"Sample-ratio check passed (chi-square p = {srm['p']:.3g})."]},
        "checks": {"sample-ratio check passed before any result": True, "posterior is exact (conjugate), no sampler": True},
        "assumptions": ["Rows are independent and were assigned at random.", "A credible interval is posterior uncertainty given this model and "
                        "prior, not a confidence interval.", "Chosen on request; the default comparison stays the frequentist test."]}
    return save(db, ds, "bayes_ab", req.model_dump(), res, report, [])


class DidRequest(BaseModel):
    dataset_id: str
    outcome: str  # a numeric column or a per-row metric id
    unit: str  # e.g. store
    treated: list[str] = Field(min_length=1)
    start: Date  # first day of the first month after the change
    date: str | None = None


@router.post("/did")
def diff_in_diff(req: DidRequest, db: Session = Depends(get_session)):
    ds = dataset_or_404(db, req.dataset_id)
    card = ds.profile_json
    cols = {c["name"]: c for c in card["columns"]}
    try:
        if req.unit not in cols:
            raise AnalysisError("COLUMN_NOT_FOUND", f"No column {req.unit}")
        if req.start.day != 1:
            raise AnalysisError("DID_START_NOT_MONTH", "The change date must be the first day of a month (the panel is monthly).")
        y_sql, unit, kind = outcome_expr(req.outcome, card, cols)
        if kind != "numeric":
            raise AnalysisError("COLUMN_NEEDS_PARSING", f"'{req.outcome}' is not numeric.")
        when = column_of(card, req.date, ("timestamp",))
        opener, _, _ = table_opener(db, ds, req.unit, {})
        u = qi(req.unit)
        with duckdb.connect() as con:
            opener(con)
            panel = con.execute(f"""SELECT {u}::VARCHAR AS unit, date_trunc('month', {qi(when)}::DATE) AS month, sum({y_sql}) AS y
                FROM t WHERE {u} IS NOT NULL AND {qi(when)} IS NOT NULL GROUP BY 1, 2""").df()
        unknown = sorted(set(req.treated) - set(panel["unit"]))
        if unknown:
            raise AnalysisError("COLUMN_NOT_FOUND", f"No {req.unit} named {', '.join(unknown[:5])}.")
        panel = panel.assign(month=pd.to_datetime(panel["month"]), treated=panel["unit"].isin(req.treated), y=panel["y"].astype(float))
        res = did(panel, pd.Timestamp(req.start))
    except AnalysisError as e:
        raise fail(e)
    money = "inr" if unit == "INR" else "num"
    d = res["design"]
    what = req.outcome.replace("_", " ")
    sentence = (f"Difference-in-differences: the estimated effect of the change on {what} per {req.unit.replace('_', ' ')} per month "
                "is in the table below; the design check passed (trends before the change run in parallel)."
                if d["passed"] else
                f"Treated and comparison {req.unit.replace('_', ' ')}s changed differently around {req.start}, but the design check failed, "
                "so the difference below is an association only.")
    est_label = "Estimated effect" if d["passed"] else "Difference in change (association)"
    report = {
        "title": f"{what.capitalize()}: treated vs comparison {req.unit.replace('_', ' ')}s around {req.start}",
        "sentence": sentence,
        "scope": f"{d['units']['treated']} treated and {d['units']['control']} comparison units · {d['pre_periods']} months before, {d['post_periods']} after",
        "tables": [{"caption": "Difference-in-differences", "rows": [
                        {"item": est_label, "value": res["estimate"]}, {"item": "95% interval from", "value": res["lo"]},
                        {"item": "to", "value": res["hi"]}], "columns": [{"key": "item", "label": "", "style": "text"}, {"key": "value", "label": "Per unit-month", "style": money}]},
                   {"caption": "Design check", "rows": [
                        {"check": "Months before the change (3 needed)", "result": str(d["pre_periods"])},
                        {"check": "Pre-trend test p (alarm below 0.05)", "result": "—" if d["pretrend_p"] is None else f"{d['pretrend_p']:.3g}"},
                        {"check": "Outcome", "result": "passed" if d["passed"] else "failed: " + "; ".join(d["reasons"])}],
                    "columns": [{"key": "check", "label": "Check", "style": "text"}, {"key": "result", "label": "Result", "style": "text"}]},
                   {"caption": "Mean per unit by month", "rows": res["means"], "columns": [
                        {"key": "month", "label": "Month", "style": "text"}, {"key": "period", "label": "", "style": "text"},
                        {"key": "treated", "label": "Treated", "style": money}, {"key": "comparison", "label": "Comparison", "style": money}]}],
        "method": {"lines": [res["method"]]},
        "checks": {"design check ran before any causal word": True, "design check passed": d["passed"]},
        "assumptions": ([w["message"] for w in res["warnings"]] +
                        ["Causal reading assumes the treated units would have kept the comparison units' trend without the change, "
                         "and that nothing else changed for them at the same time."] if d["passed"] else
                        [w["message"] for w in res["warnings"]] + ["Association only: no cause is implied."])}
    return save(db, ds, "did", req.model_dump(mode="json"), res, report, res["warnings"])


class ProposeRequest(BaseModel):
    dataset_id: str
    column: str


def text_column(ds: Dataset, column: str) -> dict:
    c = next((c for c in ds.profile_json["columns"] if c["name"] == column), None)
    if not c:
        raise AnalysisError("COLUMN_NOT_FOUND", f"No column {column}")
    if is_personal(c):
        raise AnalysisError("PII_TEXT_BLOCKED", f"'{column}' holds personal data, so it is not coded or quoted.")
    if "VARCHAR" not in c["physical_type"].upper():
        raise AnalysisError("NOT_TEXT", f"'{column}' is not a text column.")
    return c


@router.post("/codebook/propose")
def propose(req: ProposeRequest, db: Session = Depends(get_session)):
    """A draft for the user to edit. Only the local model sees the masked sample; nothing is counted or saved here."""
    ds = dataset_or_404(db, req.dataset_id)
    try:
        text_column(ds, req.column)
        opener, _, _ = table_opener(db, ds, "", {})
        with duckdb.connect() as con:
            opener(con)
            profile = cb.text_stats(con, req.column)
            sample = cb.sample_texts(con, req.column)
    except AnalysisError as e:
        raise fail(e)
    try:
        obj, envelope = plan_json(cb.SYSTEM, cb.prompt(req.column, sample), cb.SCHEMA, allow_cloud=False)
        with duckdb.connect() as con:
            opener(con)
            codes, dropped = cb.keep_found(con, req.column, cb.Codebook.model_validate(obj).model_dump())
        draft = cb.Codebook(codes=codes)
    except PlannerUnavailable as e:
        raise HTTPException(503, {"code": "PLANNER_UNAVAILABLE", "message": f"The local model is not running ({e}); write the codes by hand."})
    except ValidationError:
        raise HTTPException(422, {"code": "CODEBOOK_INVALID", "message": "The local model's draft did not fit the codebook shape, or none of its keywords "
                                  "appear in the answers; write the codes by hand or try again."})
    return {"profile": profile, "sample_size": len(sample), "draft": draft.model_dump(), "dropped_keywords": dropped, "envelope": envelope}


class ApplyRequest(cb.Codebook):
    dataset_id: str
    column: str


@router.post("/codebook")
def apply_codebook(req: ApplyRequest, db: Session = Depends(get_session)):
    """The approved codebook, applied by the engine to every answer."""
    ds = dataset_or_404(db, req.dataset_id)
    try:
        text_column(ds, req.column)
        guard_group(db, ds, req.column, {})
        opener, _, _ = table_opener(db, ds, "", {})
        with duckdb.connect() as con:
            opener(con)
            res = cb.apply(con, req.column, req)
    except AnalysisError as e:
        raise fail(e)
    what = req.column.replace("_", " ")
    report = {
        "title": f"Themes in {what}",
        "sentence": f"How many answers in {what} mention each approved theme, and how many mention none, are in the tables below.",
        "scope": f"answered: {res['answered']:,} of {ds.row_count:,} rows",
        "tables": [{"caption": "Answers per theme", "rows": [{**c, "quotes": " | ".join(c["quotes"])} for c in res["codes"]], "columns": [
                        {"key": "code", "label": "Theme", "style": "text"}, {"key": "responses", "label": "Answers", "style": "int"},
                        {"key": "share", "label": "Share", "style": "pct"}, {"key": "keywords", "label": "Keywords", "style": "text"},
                        {"key": "quotes", "label": "Example answers (masked)", "style": "text"}]},
                   {"caption": "Coverage", "rows": [{"item": "Answers with no theme", "value": res["uncoded"]},
                                                    {"item": "Answers with at least one theme", "value": res["answered"] - res["uncoded"]}],
                    "columns": [{"key": "item", "label": "", "style": "text"}, {"key": "value", "label": "Answers", "style": "int"}]}],
        "method": {"lines": [res["method"], "The themes and keywords were approved by you; a local model may have drafted them, but it labelled no answer."]},
        "checks": {"every count comes from the engine, not a model": True, "personal values masked in quotes": True},
        "assumptions": ["Keyword matching misses answers that use other words for a theme; read the uncoded count.", "Descriptive only: no cause is implied."]}
    return save(db, ds, "codebook", req.model_dump(), res, report, [])
