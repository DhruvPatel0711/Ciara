"""A file at a glance: its main metric by day, month, weekday and group, and how completely its rows are filled.
Every figure the overview shows, hover states included, is computed here; the UI only draws and formats it."""

import re
from datetime import date

import duckdb

from ..tools.schemas import CalculateArgs
from .analysis import AnalysisError, metric_contract, sql_expr
from .pii import is_personal
from .profile import qi
from .semantics import is_numeric_type, words_of
from .understand import said

DAYS, MONTHS, TOP = 60, 8, 5
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
ZONES = [("Poor", 0, 25), ("Low", 25, 50), ("Fair", 50, 75), ("Good", 75, 100)]


def usable_metrics(card: dict) -> list[dict]:
    """The first metric that adds up, then orders and customers. One whose columns are still text is left out."""
    cands = card.get("candidate_metrics", [])
    main = next((m["id"] for m in cands if m.get("kind", "sum") == "sum"), None)
    out = []
    for mid in [main, "order_count", "customers"]:
        if mid and any(m["id"] == mid for m in cands):
            try:
                out.append(metric_contract(mid, card))
            except AnalysisError:
                pass
    return out or [{"id": "rows", "name": "Rows", "kind": "count", "additive": True, "format": "num", "formula_ast": {"agg": "count"}}]  # any file has rows


def day_column(card: dict) -> str | None:
    """The date column, unless its values are still text or could be read two ways."""
    c = next((c for c in card["columns"] if c["role"] == "timestamp"), None)
    if not c or not c["physical_type"].startswith(("DATE", "TIMESTAMP")) or any(w["code"] == "DATE_AMBIGUOUS" for w in c.get("warnings", [])):
        return None
    return qi(c["name"])


def overview(con: duckdb.DuckDBPyConnection, card: dict) -> dict:
    metrics = usable_metrics(card)
    out = {"metrics": [{"id": m["id"], "name": m["name"], "format": m["format"]} for m in metrics],
           "days": [], "months": [], "averages": {}, "weekdays": [], "groups": [], "totals": None}
    names = {c["name"] for c in card["columns"]}
    ids = [m["id"] for m in metrics]
    values = ", ".join(sql_expr(m["formula_ast"], names) for m in metrics)
    main, main_sql = metrics[0], sql_expr(metrics[0]["formula_ast"], names)

    def row(vals) -> dict:
        return {i: float(v or 0) for i, v in zip(ids, vals)}

    def ask(m: dict, **split) -> str | None:  # the card as a question for Chat
        return said(CalculateArgs(**({"how": "count"} if m["id"] == "rows" else {"metric": m["id"]}), **split), card)

    d = day_column(card)
    out["asks"] = {"total": ask(main), "month": ask(main, grain="month"), "day": ask(main, grain="day"), "weekday": ask(main, grain="weekday"),
                   "second": ask(metrics[1], grain="day") if len(metrics) > 1 else None}
    if d:
        # Days and months with no rows are left out, never filled with a zero
        got = con.execute(f"SELECT {d}::DATE AS day, {values} FROM t WHERE {d} IS NOT NULL GROUP BY 1 ORDER BY 1 DESC LIMIT {DAYS}").fetchall()
        # a date that falls once a month (every row on the 15th, say) is a month, and the months below already show it
        if len(got) >= 2 * len({(r[0].year, r[0].month) for r in got}):
            out["days"] = [{"day": r[0].isoformat(), "values": row(r[1:])} for r in reversed(got)]
        by_month = f"SELECT date_trunc('month', {d})::DATE AS month, {values} FROM t WHERE {d} IS NOT NULL GROUP BY 1 ORDER BY 1 DESC LIMIT {MONTHS}"
        got = con.execute(by_month).fetchall()
        out["months"] = [{"month": r[0].isoformat(), "values": row(r[1:])} for r in reversed(got)]
        if out["months"]:
            out["averages"] = {i: sum(m["values"][i] for m in out["months"]) / len(out["months"]) for i in ids}
        if main["additive"]:
            got = con.execute(f"SELECT isodow({d}) AS w, {main_sql} FROM t WHERE {d} IS NOT NULL GROUP BY 1 ORDER BY 1").fetchall()
            out["weekdays"] = [{"name": WEEKDAYS[w - 1], "value": float(v or 0)} for w, v in got]
    if not out["months"]:  # nothing to draw over time: the whole file's figures, so every file has a card
        out["totals"] = row(con.execute(f"SELECT {values} FROM t").fetchone())
    dims = sorted((c for c in card["columns"] if c["role"] == "dimension" and c["semantic_type"] == "category"
                   and not is_personal(c) and 2 <= (c.get("distinct") or 0) <= 50), key=lambda c: c["distinct"])
    for c in dims[:3]:
        got = con.execute(f"SELECT {qi(c['name'])}::VARCHAR, count(*), {main_sql} FROM t WHERE {qi(c['name'])} IS NOT NULL "
                          f"GROUP BY 1 ORDER BY 3 DESC NULLS LAST LIMIT {TOP}").fetchall()
        out["groups"].append({"column": c["name"], "ask": ask(main, group_by=c["name"]), "rows": [{"name": n, "rows": k, "value": float(v or 0)} for n, k, v in got]})
    return out


def quality(con: duckdb.DuckDBPyConnection, card: dict) -> dict:
    """How many of each row's columns are filled. Rows are listed by number and by the columns they miss, never by value."""
    cols = [c["name"] for c in card["columns"]]
    filled = " + ".join(f"({qi(c)} IS NOT NULL)::INT" for c in cols)
    counts = ", ".join(f"count({qi(c)})" for c in cols)
    total, *per_col = con.execute(f"SELECT count(*), {counts} FROM t").fetchone()
    if not total or not cols:
        return {"rows": total, "filled_share": None, "zones": [], "columns": []}
    case = " ".join(f"WHEN pct < {hi} THEN {i}" for i, (_, _, hi) in enumerate(ZONES[:-1]))
    missing = ", ".join(f"CASE WHEN {qi(c)} IS NULL THEN {i} END" for i, c in enumerate(cols))
    con.execute(f"""CREATE TEMP TABLE row_fill AS SELECT rn, pct, CASE {case} ELSE {len(ZONES) - 1} END AS zone, gaps FROM (
        SELECT row_number() OVER () AS rn, 100.0 * ({filled}) / {len(cols)} AS pct,
               list_filter([{missing}], lambda x: x IS NOT NULL) AS gaps FROM t)""")
    sizes = dict(con.execute("SELECT zone, count(*) FROM row_fill GROUP BY 1").fetchall())
    zones = []
    for i, (name, lo, hi) in enumerate(ZONES):
        got = con.execute("SELECT rn, gaps FROM row_fill WHERE zone = ? ORDER BY pct, rn LIMIT 10", [i]).fetchall()
        n = sizes.get(i, 0)
        zones.append({"name": name, "lo": lo, "hi": hi, "rows": n, "more": n - len(got),
                      "examples": [{"row": rn, "missing": [cols[g] for g in gaps]} for rn, gaps in got]})
    worst = sorted((c for c in zip(cols, per_col) if c[1] < total), key=lambda c: c[1])[:4]
    return {"rows": total, "filled_share": sum(per_col) / (total * len(cols)), "zones": zones,
            "columns": [{"name": c, "filled": n, "share": n / total} for c, n in worst]}


PLACEHOLDER_DAYS = ("1900-01-01", "1970-01-01", "9999-12-31")
PLACEHOLDER_NUMBERS = (999, 9999, 99999, 999999)
EARLIER = re.compile(r"\b(order|ordered|invoice|created|start|purchase|booked|opened|pickup)\b")
LATER = re.compile(r"\b(ship|shipped|deliver|delivered|delivery|end|closed|resolved|returned|dropoff|completed)\b")


def odd_values(con: duckdb.DuckDBPyConnection, card: dict, today: date) -> list[dict]:
    """Values that are filled in but cannot be right, or stand for 'unknown'. Counted over every row, only reported: nothing is changed."""
    cols = [c for c in card["columns"] if not is_personal(c)]
    dates = [c["name"] for c in cols if c["role"] == "timestamp" and c["physical_type"].upper().startswith(("DATE", "TIMESTAMP"))
             and not any(w["code"] == "DATE_AMBIGUOUS" for w in c.get("warnings", []))]
    out = []

    def count(cond: str, *params) -> int:
        return con.execute(f"SELECT count(*) FILTER (WHERE {cond}) FROM t", list(params)).fetchone()[0]

    def add(code: str, column: str, n: int, text: str) -> None:
        if n:
            out.append({"code": code, "column": column, "rows": n, "text": text})
    for c in dates:
        d = f"{qi(c)}::DATE"
        add("PLACEHOLDER_DATE", c, count(f"{d} IN (?::DATE, ?::DATE, ?::DATE)", *PLACEHOLDER_DAYS), "hold a date that usually means 'unknown', such as 1 Jan 1900")
        if not EARLIER.search(words_of(c)) and len(dates) > 1:
            continue  # a due or delivery date may lie ahead
        add("FUTURE_DATE", c, count(f"{d} > ?::DATE AND {d} <> ?::DATE", today.isoformat(), PLACEHOLDER_DAYS[2]), "are dated after today")
    first = [c for c in dates if EARLIER.search(words_of(c)) and not LATER.search(words_of(c))]
    last = [c for c in dates if LATER.search(words_of(c)) and not EARLIER.search(words_of(c))]
    if len(first) == 1:
        for c in last:
            add("DATES_REVERSED", c, count(f"{qi(c)} < {qi(first[0])}"), f"come before {first[0].replace('_', ' ')}")
    for c in cols:
        if c["role"] != "measure" or not is_numeric_type(c["physical_type"]):
            continue
        q, rows = qi(c["name"]), card["row_count"]
        negative = count(f"{q} < 0")
        if negative * 20 < rows:  # more than that is how the file records refunds
            add("NEGATIVE", c["name"], negative, "are below zero: refunds, or a slip")
        for v in PLACEHOLDER_NUMBERS:
            n, top, under = con.execute(f"SELECT count(*) FILTER (WHERE {q} = {v}), max({q}), max({q}) FILTER (WHERE {q} < {v}) FROM t").fetchone()
            if n > 1 and top == v and under is not None and under * 2 < v:
                add("PLACEHOLDER_NUMBER", c["name"], n, f"are exactly {v}, far above every other value: often a stand-in for 'unknown'")
    for c in cols:
        if c["role"] == "dimension" and c["semantic_type"] == "category" and "VARCHAR" in c["physical_type"].upper():
            q = qi(c["name"])
            n = con.execute(f"SELECT coalesce(sum(k), 0) FROM (SELECT sum(k) - max(k) AS k FROM (SELECT {q} AS v, count(*) AS k FROM t WHERE {q} IS NOT NULL GROUP BY 1) GROUP BY lower(trim(v)))").fetchone()[0]
            add("SPELLINGS", c["name"], int(n), "write a name another way (capitals or spaces), so one group is split in two")
    return out
