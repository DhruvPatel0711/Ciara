"""X4c/X4d: requests that are not one calculation. "Full analysis", "make a dashboard", "put this on my dashboard", "send it to Excel",
"is anything wrong?", "who buys again?", "match customers with orders", "what do people complain about?".
Read by rules, so they work with the AI off. Every figure comes from the engine; nothing here calls a model."""

import re
import uuid

import duckdb
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import AnalysisRun, DashboardTile, Dataset, Relationship
from ..engine.analysis import AnalysisError
from ..engine.calculate import indian_group, label_of
from ..engine.overview import odd_values, quality
from ..engine.pii import is_personal
from ..engine.profile import qi
from ..engine.segments import needs
from ..engine.semantics import ends_in_id
from ..engine.stats import StatsError
from ..engine.together import finding, numbers
from ..engine.understand import first_look, full_look, offered, title_of
from ..tools.schemas import CalculateArgs
from .runs import step

BOARD = r"(?:dash ?board|board)\b"
ASKS = [
    ("dashboard", re.compile(rf"\b(make|build|create|set up|generate|prepare)\b.{{0,24}}\b{BOARD}")),
    ("pin", re.compile(rf"\b(pin|put|add|save|keep|send)\b.{{0,24}}\b{BOARD}|^pin (it|this|that)\b")),
    ("export", re.compile(r"\b(send|export|download|save|give|open|get)\b.{0,24}\b(excel|xlsx|pdf|word|docx|spreadsheet)\b")),
    ("explain", re.compile(r"\bexplain (that|this|it)\b|\b(in|with) (simple|plain|easy) words\b|\bwhat does (that|this|it) mean\b|\bsimpler\b")),
    ("quality", re.compile(r"\b(anything|something|what s|what is|is there|are there|any|how much)\b.{0,16}\b(missing|wrong|empty|blank|duplicates?)\b|"
                           r"\bduplicate (rows|records)\b|\bcan i trust\b|\b(data|file) quality\b")),
    ("repeat", re.compile(r"\bwho\b.{0,16}\b(again|back|repeatedly)\b|\b(buy|buys|order|orders|come|comes|came) (again|back)\b|\brepeat (customers?|buyers?)\b")),
    ("segments", re.compile(r"\b(customer|buyer|shopper|client) (groups?|segments?|types?)\b|\brfm\b|\b(segment|group) (my |our |the )?(customers|buyers|shoppers|clients)\b|"
                            r"\b(best|lost|risky) (customers|buyers|shoppers|clients)\b|\b(customers|buyers|shoppers|clients)\b.{0,16}\b(at risk|losing|lost|gone quiet)\b|"
                            r"\b(losing|lost)\b.{0,12}\b(customers|buyers|shoppers|clients)\b")),
    ("match", re.compile(r"\b(match|join|link|connect|combine|merge)\b.{0,40}\b(with|to)\b")),
    ("themes", re.compile(r"\b(complain|complaining|complaints? about|themes?|topics)\b|\bwhat (do|are|did) .{0,24}\b(say|saying|talk|talking|write)\b")),
    ("help", re.compile(r"\bwhat (can|could|should) (i|you|we)\b.{0,12}\b(ask|do|answer)\b|^help$")),
    ("full", re.compile(r"\b(analy[sz]e|analysis|overview|summary|summari[sz]e|insights?|reports?|comprehensive|deep dive|in depth|in detail|detailed)\b|\btell me (everything|about (this|the|my) (file|data))\b|\bwhat is (in )?this (file|data)\b")),
]
SPLIT = re.compile(r"\b(by|per|each)\b")
EXT = [("xlsx", "Excel", r"excel|xlsx|spreadsheet"), ("pdf", "PDF", r"pdf"), ("docx", "Word", r"word|docx")]


def read_request(question: str, last: AnalysisRun | None) -> dict | None:
    """The action a request names, or None. A question with its own split ('complaints by borough') stays a question."""
    q = " ".join(re.findall(r"[a-z0-9]+", question.lower()))
    for kind, rx in ASKS:
        if not rx.search(q) or (kind in ("repeat", "full", "quality", "help", "segments") and SPLIT.search(q)):
            continue
        if kind == "themes" and SPLIT.search(q):
            continue
        if kind in ("pin", "export", "explain"):
            if not last:
                return {"action": "note", "title": "Nothing to use yet", "lines": ["Ask a question first. Then I can pin its answer, send it to Excel or explain it."]}
            return {"action": kind, "run_id": last.id, "format": next((e for e, _, p in EXT if re.search(p, q)), "xlsx")}
        return {"action": kind}
    return None


STEPS = {
    "full": "Look at the whole file: how complete it is, its main figure, how that changes over time, how the whole is split, and what moves together.",
    "dashboard": "Pick the figures that say most about this file, calculate each one and pin them to the Dashboard.",
    "pin": "Pin your last answer to the Dashboard, where it follows this file.",
    "export": "Give you the file for your last answer.", "explain": "Say your last answer in simpler words.",
    "quality": "Count empty cells, unreadable rows and exact copies in this file.",
    "repeat": "Follow each customer from the first purchase and count who comes back.",
    "segments": "Score every customer on how recently, how often and how much they bought, and count who is best, regular, new, at risk or lost.",
    "match": "Look for columns this file shares with your other files.", "themes": "Find the column that holds what people wrote.",
    "help": "List questions this file can answer.", "note": "Tell you what is needed first.",
}


def request_plan(action: dict) -> dict:
    return {"action": action, "planner": None, "assumptions": [], "steps": [STEPS[action["action"]]]}


def note(db: Session, ds: Dataset, title: str, lines: list[str], links: list[dict] = (), options: list[str] = (), go: str | None = None) -> dict:
    """A reply in words: what was found or done, with links, a screen to open or questions to press."""
    run_id = str(uuid.uuid4())
    db.add(AnalysisRun(id=run_id, question=title, plan_json={"tool": "note", "dataset_id": ds.id}, model_id="rules", temperature=0, status="complete"))
    db.commit()
    return {"kind": "note", "run_id": run_id, "title": title, "lines": list(lines), "links": list(links), "options": list(options), "go": go,
            "planner": None, "errors": [], "report_url": None}


def reply(db: Session, ds: Dataset, action: dict, as_of) -> dict:
    return {"full": full, "dashboard": dashboard, "pin": pin, "export": export, "explain": explain, "quality": checkup, "repeat": repeat, "segments": groups_of,
            "match": match, "themes": themes, "help": helped, "note": said}[action["action"]](db, ds, action, as_of)


def said(db, ds, action, as_of):
    return note(db, ds, action["title"], action["lines"], options=offered(ds.profile_json, as_of))


def helped(db, ds, action, as_of):
    return note(db, ds, "Questions this file can answer", ["Press one, or type your own. You can change an answer afterwards: 'now by …', 'only 2026', 'as a pie'."],
                options=["full analysis", *offered(ds.profile_json, as_of), *(["customer groups"] if not lacking(ds.profile_json) else []), "is anything missing or wrong?"])


def about(db: Session, ds: Dataset, as_of) -> list[str]:
    """Size, gaps and what looks unusual. Each check is fixed here and counted over every row."""
    from .work import on_table  # work.py reads this module's neighbours

    q, card = on_table(db, ds, quality), ds.profile_json
    out = [f"{indian_group(q['rows'])} rows and {len(card['columns'])} columns."]
    if q["filled_share"] is not None:
        out[0] = out[0][:-1] + ("; every cell is filled in." if q["filled_share"] == 1 else f"; {q['filled_share']:.1%} of the cells are filled in.")
    out += [f"{label_of(c['name'])} is empty in {indian_group(q['rows'] - c['filled'])} rows ({1 - c['share']:.1%})." for c in q["columns"] if c["share"] < 0.95][:3]
    out += [w["message"] for w in card["warnings"] if w["code"] in ("DUPLICATE_ROWS", "ROWS_REJECTED", "NUMBERS_AS_TEXT", "DATE_AMBIGUOUS")][:4]
    odd = on_table(db, ds, lambda con, card: odd_values(con, card, as_of))
    out += [f"{label_of(o['column'])}: {indian_group(o['rows'])} row(s) {o['text']}." for o in sorted(odd, key=lambda o: -o["rows"])[:8]]
    return out


def full(db, ds, action, as_of):
    from .analyses import execute

    step("computing", "Looking at the whole file")
    runs, facts = [], about(db, ds, as_of)
    for answers, args in full_look(ds.profile_json):
        try:
            runs.append({"answers": answers} | execute(db, ds, {"action": "calculate", "args": args.model_dump(), "question": None}, as_of, None))
        except AnalysisError:  # a figure this file cannot give is left out of the overview
            continue
    if not runs:
        return note(db, ds, "About this file", facts)
    runs += together(db, ds, full_look(ds.profile_json)[0][1].group_by)
    if len(numbers(ds.profile_json)) > 1 and "kind" in runs[-1] and runs[-1]["kind"] != "compare":
        facts.append("No two numbers in this file clearly move together, so no statistical chart is shown.")
    for extra in runs[1:]:
        row = db.get(AnalysisRun, extra["run_id"])
        row.plan_json = {**row.plan_json, "extra_of": runs[0]["run_id"]}
    db.commit()
    return {**runs[0], "about": facts, "more": runs[1:], "more_by": "rules"}


def together(db: Session, ds: Dataset, group: str | None) -> list[dict]:
    """The one statistical chart, only when the data supports it."""
    from .analyses import compare_core, table_opener

    step("computing", "Looking for numbers that move together")
    opener, _, _ = table_opener(db, ds, "", {})
    with duckdb.connect() as con:
        opener(con)
        found = finding(con, ds.profile_json, group)
    if not found:
        return []
    try:
        out = compare_core(db, ds, *found)
    except (AnalysisError, StatsError):
        return []
    return [{"answers": "What moves together" if out["method"] == "correlation" else "Where the groups really differ"} | out]


def dashboard(db, ds, action, as_of):
    from .dashboards import pin_spec

    have = [t.spec_json.get("action", {}).get("args") for t in db.scalars(select(DashboardTile).where(DashboardTile.dataset_id == ds.id))]
    made, kept = [], 0
    for args in first_look(ds.profile_json):
        if args.model_dump() in have:
            kept += 1
            continue
        title = title_of(args, ds.profile_json)
        spec = {"dataset_id": ds.id, "kind": "action", "action": {"action": "calculate", "args": args.model_dump(), "question": title}, "as_of": None, "planner": None}
        try:
            pin_spec(db, spec, title)
            made.append(title)
        except AnalysisError:
            continue
    lines = [*[f"Pinned: {t}." for t in made], *(["The others were on your Dashboard already."] if made and kept else [])]
    return note(db, ds, "Your Dashboard is ready" if made else "Nothing new to pin", lines or ["These cards are on your Dashboard already."], go="board")


def last_run(db: Session, action: dict) -> AnalysisRun:
    """The answer a request points at; a plan stands for the run it became."""
    row = db.get(AnalysisRun, action["run_id"])
    if row and (row.plan_json or {}).get("run_id"):
        row = db.get(AnalysisRun, row.plan_json["run_id"])
    if not row or row.status != "complete" or (row.plan_json or {}).get("tool") == "note":
        raise AnalysisError("NEEDS_CLARIFICATION", "There is no finished answer before this one. Ask a question first.")
    return row


def pin(db, ds, action, as_of):
    from .dashboards import pin_spec

    row = last_run(db, action)
    spec = (row.plan_json or {}).get("replay")
    if not spec:
        raise AnalysisError("RUN_NOT_PINNABLE", "That answer cannot be run again by itself, so it cannot be pinned.")
    title = row.question.replace("_", " ")
    pin_spec(db, spec, title)
    return note(db, ds, "Pinned to your Dashboard", [f"'{title}' is on your Dashboard and follows {ds.filename}."], go="board")


def export(db, ds, action, as_of):
    row = last_run(db, action)
    ext, name, _ = next(x for x in EXT if x[0] == action["format"])
    from .work import report_of

    if not report_of(row.id):
        raise AnalysisError("REPORT_NOT_READY", "That answer has no report to export.")
    return note(db, ds, f"Your {name} file", [f"It holds the answer to '{row.question.replace('_', ' ')}', its table and how it was worked out."],
                links=[{"label": f"Download {name}", "url": f"/api/analyses/{row.id}/report.{ext}"}])


def explain(db, ds, action, as_of):
    from .work import report_of

    row, rep = last_run(db, action), None
    rep = report_of(row.id)
    if not rep:
        raise AnalysisError("REPORT_NOT_READY", "That answer has no sentence to explain.")
    plain = [f"The answer: {rep['sentence']}", f"It looks at: {rep['scope']}.", *[f"How it was worked out: {x}" for x in rep["method"]["lines"][:1]]]
    if any("counted once overall" in x or "distinct" in x for x in (rep["sentence"], *rep["method"]["lines"])):
        plain.append("'Distinct' means each one is counted once, however many rows it has.")
    return note(db, ds, "In simpler words", plain)


def checkup(db, ds, action, as_of):
    facts = about(db, ds, as_of)
    if not any(w["code"] == "DUPLICATE_ROWS" for w in ds.profile_json["warnings"]):
        facts.append("No row is an exact copy of another.")
    return note(db, ds, "What is missing or wrong in this file", facts, go="files")


def repeat(db, ds, action, as_of):
    cols = ds.profile_json["columns"]
    who = next((m["columns"][0] for m in ds.profile_json["candidate_metrics"] if m["id"] == "customers"), None)
    when = next((c["name"] for c in cols if c["role"] == "timestamp" and c["physical_type"].upper().startswith(("DATE", "TIMESTAMP"))), None)
    if who and when:
        from . import extra
        return extra.cohort(extra.CohortRequest(dataset_id=ds.id, customer=who, date=when), db)
    lacks = " and no ".join(n for n, x in (("customer column", who), ("date column", when)) if not x)
    able = [d.filename for d in db.scalars(select(Dataset)) if d.id != ds.id and "stage" not in (d.profile_json or {"stage": 1})
            and any(m["id"] == "customers" for m in d.profile_json["candidate_metrics"]) and any(c["role"] == "timestamp" for c in d.profile_json["columns"])]
    more = [f"Your file {able[0]} has both."] if able else []
    return note(db, ds, "Who buys again cannot be read from this file", [f"It has no {lacks}. A customer and a date are both needed to see a second purchase.", *more], options=offered(ds.profile_json, as_of))


def lacking(card: dict) -> list[str]:
    """What customer groups need and this file does not have, in words."""
    n = needs(card)
    return [w for w, k in (("customer column", "customer"), ("date column", "date"), ("money column", "money")) if not n[k]]


def groups_of(db, ds, action, as_of):
    from .drivers import segments

    if lacks := lacking(ds.profile_json):
        return note(db, ds, "Customer groups cannot be read from this file", [f"It has no {' and no '.join(lacks)}. Groups need who bought, when and for how much."],
                    options=offered(ds.profile_json, as_of))
    step("computing", "Scoring every customer")
    return segments(db, ds, action, as_of)


def match(db, ds, action, as_of):
    from .relationships import infer_relationships, view
    from .work import on_table

    step("computing", "Comparing columns across your files")
    if not any(ds.id in (r.left_table_id, r.right_table_id) for r in db.scalars(select(Relationship))):
        infer_relationships(db)
    found = [view(r) for r in db.scalars(select(Relationship).order_by(Relationship.approved.desc(), Relationship.confidence.desc()))
             if ds.id in (r.left_table_id, r.right_table_id)][:4]
    if not found:
        on_table(db, ds, lambda con, card: con.execute(f"SELECT {', '.join(qi(c['name']) for c in card['columns'])} FROM t LIMIT 0"))  # an outdated card was not compared at all: say that instead
        return note(db, ds, "No match found", [f"No column of {ds.filename} holds the same values as a column of your other files."], go="files")
    lines = [f"{r['left_filename']} and {r['right_filename']} share {r['left_column']}" + (", and you approved the link." if r["approved"] else ".") for r in found]
    return note(db, ds, "Files that can be matched", [*lines, "Open Links to check a match before it is used. After you approve it, ask by any column of the other file."], go="links")


def themes(db, ds, action, as_of):
    named = lambda c: re.search(r"\b(feedback|comment|comments|review|reviews|text|remark|remarks|message|complaint)\b", label_of(c["name"]).lower())  # noqa: E731
    texts = [c["name"] for c in sorted(ds.profile_json["columns"], key=lambda c: not named(c)) if not is_personal(c) and not ends_in_id(c["name"])
             and "VARCHAR" in c["physical_type"].upper() and (c["semantic_type"] == "free_text" or named(c))]
    if not texts:
        return note(db, ds, "This file has no written answers", ["Themes need a column of comments or reviews."], options=offered(ds.profile_json, as_of))
    if next(c for c in ds.profile_json["columns"] if c["name"] == texts[0])["distinct"] * 5 <= (ds.row_count or 0):  # 195 complaint types on a million rows: already sorted into themes
        from .analyses import execute

        args = CalculateArgs(how="count", group_by=texts[0])
        return execute(db, ds, {"action": "calculate", "args": args.model_dump(), "question": None, "notes": [f"'{label_of(texts[0])}' repeats the same words, so each is counted as it is."]}, as_of, None)
    return note(db, ds, f"People wrote in '{label_of(texts[0])}'", ["Press the button to group it into themes. A model on this computer drafts them, you check them, then every answer is counted."],
                go="tool:codebook")

