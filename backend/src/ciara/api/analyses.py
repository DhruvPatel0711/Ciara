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
from ..db import AnalysisRun, Artifact, Claim, Dataset, LineageEvent, get_session
from ..engine.analysis import AnalysisError, aggregate_metric, build_plan
from ..engine.profile import open_table
from ..engine.evidence import build_claim, derive, render_claim, validate_claim
from ..engine.report import build_figure, chart_spec, check_chart_matches_table, render_html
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


@router.post("")
def run_analysis(req: AnalysisRequest, db: Session = Depends(get_session)):
    ds = db.get(Dataset, req.dataset_id)
    if not ds:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Dataset not found"})
    card = ds.profile_json
    columns = {c["name"] for c in card["columns"]}
    as_of = req.as_of or date.today()
    run_id = str(uuid.uuid4())
    reader = card.get("reader", {})
    # xlsx questions run on the selected table, stored as Parquet at profile time
    kind, path = ("parquet", Path(reader["read_path"])) if ds.source_type == "xlsx" else (ds.source_type, Path(ds.raw_uri))
    try:
        plan, metric, assumptions = build_plan(req.question, card, as_of)
        args = AggregateMetricArgs.model_validate(plan.steps[0].args)
        if args.period:
            time_col = next(c for c in card["columns"] if c["name"] == metric["time_column"])
            if any(w["code"] == "DATE_AMBIGUOUS" for w in time_col.get("warnings", [])):
                raise AnalysisError("DATE_AMBIGUOUS", f"'{time_col['name']}' could be dd/mm or mm/dd; confirm the format before a period question.")
        result = aggregate_metric(args, metric, columns,
                                  lambda con: open_table(con, path, kind, settings.storage_dir / "derived", check_rows=False))
    except AnalysisError as e:
        raise HTTPException(422, {"code": e.code, "message": e.message})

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

    db.add(AnalysisRun(id=run_id, question=req.question, plan_json=plan.model_dump(), model_id="rules:s0",
                       temperature=0, status="failed" if errors else "complete"))
    save_artifact(db, run_id, "result_table", "result.json", json.dumps(evidence, default=str))
    save_artifact(db, run_id, "chart_spec", "chart.json", json.dumps({"spec": spec, "figure": figure}))
    db.add(Claim(id=str(uuid.uuid4()), run_id=run_id, text_template=claim["text_template"],
                 evidence_json={"claim": claim, "spans": spans}, validation_status="failed" if errors else "valid"))
    report_url = None
    if not errors:  # export is blocked unless every check passes
        report = render_html(title=f"{result['metadata']['metric']} by {result['columns'][0]}", question=req.question,
                             sentence=sentence, result=result, spec=spec, figure=figure, assumptions=assumptions,
                             dataset={"filename": ds.filename, "sha256": ds.sha256, "row_count": ds.row_count},
                             checks=checks, run_id=run_id)
        save_artifact(db, run_id, "report_html", "report.html", report)
        report_url = f"/api/analyses/{run_id}/report.html"
    db.commit()
    return {
        "run_id": run_id, "plan": plan.model_dump(), "assumptions": assumptions,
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
