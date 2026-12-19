"""Answers made by rules, so they work with the AI off: where a change sits ('why did sales drop?') and customer groups
('who are my best customers?'). Each part is a run of its own with its report, and replays by itself when pinned."""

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
from ..engine.segments import customer_groups, groups_claim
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
    out = []
    for part, res in found.items():
        if only not in (None, part):
            continue
        meta = res["metadata"]
        split = meta["split"] if meta["split"] != "part" else None  # a re-run keeps the same column
        run = saved(db, ds, question, as_of, {"action": "drivers", "question": question, "part": part, "group": split}, res, split_claim(res),
                    ["the parts add up to the whole change"],  # splits() raises otherwise
                    [meta["method"], "This shows where the figure moved, not what made it move."])
        out.append({"answers": ANSWERS[part]} | run)
    return out


def segments(db: Session, ds: Dataset, action: dict, as_of: date) -> dict:
    """Customers per group, and what each group brings. A pinned part replays alone."""
    opener, columns, _ = table_opener(db, ds, "", {})
    res = customer_groups(ds.profile_json, columns, opener)
    claims = {"customers": groups_claim(res["customers"], res["sales"]), "sales": groups_claim(res["sales"])}
    part = action.get("part")
    runs = [saved(db, ds, "customer groups", as_of, {"action": "segments", "question": "customer groups", "part": p}, res[p], claims[p],
                  ["every customer is in exactly one group", "the groups add up to the whole file"],  # customer_groups() raises otherwise
                  res["notes"] if p == (part or "customers") else []) for p in ([part] if part else ["customers", "sales"])]
    for extra in runs[1:]:
        row = db.get(AnalysisRun, extra["run_id"])
        row.plan_json = {**row.plan_json, "extra_of": runs[0]["run_id"]}
    db.commit()
    return {**runs[0], "more": [{"answers": "What each group brings"} | r for r in runs[1:]], "more_by": "rules"}


def saved(db: Session, ds: Dataset, question: str, as_of: date, action: dict, result: dict, said: tuple[dict, dict], proven: list[str], notes: list[str]) -> dict:
    """Draw, check and keep one result table in the aggregate shape. `proven`: checks the engine raises on, so they hold here."""
    meta, (key, mid, _) = result["metadata"], result["columns"]
    claim, derived = said
    evidence = {**result, "derived": derived}
    spec = chart_spec({**result, "metadata": {**meta, "period": {"label": f"{meta['from']} to {meta['to']}"}}})
    spec["sort"], spec["title"] = "natural", spec["title"].replace(key, key.replace("_", " "))
    spec, figure = build_figure(spec, result)
    sentence, spans = render_claim(claim, evidence)
    errors = check_chart_matches_table(figure, result) + validate_claim(sentence, spans, claim, evidence)
    checks = {**{p: True for p in proven},
              "chart values equal table values": not any(e["code"] == "CHART_TABLE_MISMATCH" for e in errors),
              "every number in the sentence is bound to the result": not any(e["code"].startswith("CLAIM") for e in errors)}
    run_id, title = str(uuid.uuid4()), f"{meta['metric']} by {key.replace('_', ' ')}"
    db.add(AnalysisRun(id=run_id, question=title, plan_json={"tool": action["action"], "replay": action_replay(ds, action, as_of, None)},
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
                {"key": mid, "label": meta["metric"] + (" (₹)" if meta["unit"] == "INR" else ""), "style": meta["format"]},
                {"key": "row_count", "label": "Rows", "style": "int"}]}],
            "charts": [{"spec": spec, "figure": figure}], "method": {"lines": [f"Definition: {meta['definition']}.", *notes]},
            "checks": checks, "assumptions": ["Descriptive only: no cause is implied."]})
    db.commit()
    return {"kind": "aggregate", "run_id": run_id, "assumptions": notes, "planner": None,
            "result": {"columns": result["columns"], "rows": result["rows"], "metadata": meta}, "chart": {"spec": spec, "figure": figure},
            "sentence": sentence, "claim": claim, "spans": spans, "checks": checks, "errors": errors, "report_url": url}
