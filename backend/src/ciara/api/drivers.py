"""'Why did sales drop?': the change answer, then where the change sits. Rules only, so it works with the AI off.
Each split is a run of its own with its report, and replays by itself when pinned."""

import json
import uuid
from datetime import date

from sqlalchemy.orm import Session

from ..db import AnalysisRun, Claim, Dataset
from ..engine.analysis import AnalysisError
from ..engine.change import build_change, compute_change
from ..engine.drivers import split_claim, splits
from ..engine.evidence import render_claim, validate_claim
from ..engine.report import build_figure, chart_spec, check_chart_matches_table
from .analyses import action_replay, dataset_view, guard_group, save_artifact, save_report, table_opener

ANSWERS = {"factors": "What the change is made of", "groups": "Where it moved"}


def split_runs(db: Session, ds: Dataset, question: str, as_of: date, only: str | None = None, group: str | None = None) -> list[dict]:
    spec = build_change(question, ds.profile_json, as_of)
    if group:
        guard_group(db, ds, group, {})
    opener, columns, _ = table_opener(db, ds, "", {})
    found = splits(spec, compute_change(spec, columns, opener), ds.profile_json, columns, opener, group)
    if only and only not in found:
        raise AnalysisError("NO_ROWS_IN_PERIOD", "This change cannot be split that way for the current periods.")
    return [saved(db, ds, question, as_of, part, res) for part, res in found.items() if only in (None, part)]


def saved(db: Session, ds: Dataset, question: str, as_of: date, part: str, result: dict) -> dict:
    meta, key = result["metadata"], result["columns"][0]
    claim, derived = split_claim(result)
    evidence = {**result, "derived": derived}
    spec = chart_spec({**result, "metadata": {**meta, "period": {"label": f"{meta['from']} to {meta['to']}"}}})
    spec["sort"] = "natural"
    spec, figure = build_figure(spec, result)
    sentence, spans = render_claim(claim, evidence)
    errors = check_chart_matches_table(figure, result) + validate_claim(sentence, spans, claim, evidence)
    checks = {"the parts add up to the whole change": True,  # splits() raises otherwise
              "chart values equal table values": not any(e["code"] == "CHART_TABLE_MISMATCH" for e in errors),
              "every number in the sentence is bound to the result": not any(e["code"].startswith("CLAIM") for e in errors)}
    assumptions = [meta["method"], "This shows where the figure moved, not what made it move."]
    run_id, title = str(uuid.uuid4()), f"{meta['metric']} by {key.replace('_', ' ')}"
    group = meta["split"] if meta["split"] != "part" else None  # a re-run keeps the same column
    action = {"action": "drivers", "question": question, "part": part, "group": group}
    db.add(AnalysisRun(id=run_id, question=title, plan_json={"tool": "drivers", "replay": action_replay(ds, action, as_of, None)},
                       model_id="rules", temperature=0, status="failed" if errors else "complete"))
    save_artifact(db, run_id, "result_table", "result.json", json.dumps(evidence, default=str))
    db.add(Claim(id=str(uuid.uuid4()), run_id=run_id, text_template=claim["text_template"], evidence_json={"claim": claim, "spans": spans},
                 validation_status="failed" if errors else "valid"))
    url = None
    if not errors:
        url = save_report(db, run_id, {
            "title": title, "question": question, "run_id": run_id, "sentence": sentence, "dataset": dataset_view(ds), "scope": f"{meta['from']} to {meta['to']}",
            "tables": [{"caption": title, "rows": result["rows"], "columns": [
                {"key": key, "label": key.replace("_", " ").title(), "style": "text"},
                {"key": "change", "label": meta["metric"] + (" (₹)" if meta["unit"] == "INR" else ""), "style": meta["format"]},
                {"key": "row_count", "label": "Rows", "style": "int"}]}],
            "charts": [{"spec": spec, "figure": figure}], "method": {"lines": [f"Definition: {meta['definition']}.", meta["method"]]},
            "checks": checks, "assumptions": ["Descriptive only: no cause is implied."]})
    db.commit()
    return {"kind": "aggregate", "answers": ANSWERS[part], "run_id": run_id, "assumptions": assumptions, "planner": None,
            "result": {"columns": result["columns"], "rows": result["rows"], "metadata": meta}, "chart": {"spec": spec, "figure": figure},
            "sentence": sentence, "claim": claim, "spans": spans, "checks": checks, "errors": errors, "report_url": url}
