"""Deterministic analyses beyond group totals: cohort retention (gold 3), price/volume decomposition (gold 25) and
multi-file union with schema mapping (gold 21). All numbers come from DuckDB over the current snapshots."""

import re

import duckdb

from .analysis import AnalysisError
from .profile import qi


def cohort_retention(con: duckdb.DuckDBPyConnection, customer: str, date_col: str, max_months: int = 12) -> dict:
    """Cohort = month of a customer's first activity. Retention in month k = active customers / cohort size, reported
    only for cohorts whose month k is inside the data. The pooled rate divides by customers at risk (cohorts that reached
    month k), never by all customers."""
    c, d = qi(customer), qi(date_col)
    # shortcut: a partial last month counts as observed; trim it before asking if the data stops mid-month
    con.execute(f"""CREATE TEMP TABLE act AS
        WITH a AS (SELECT DISTINCT {c} AS cust, date_trunc('month', {d}::DATE) AS m FROM t WHERE {c} IS NOT NULL AND {d} IS NOT NULL),
             f AS (SELECT cust, min(m) AS cohort FROM a GROUP BY cust)
        SELECT f.cohort, a.cust, date_diff('month', f.cohort, a.m) AS k FROM a JOIN f USING (cust)""")
    last = con.execute("SELECT max(cohort + to_months(k::INTEGER)) FROM act").fetchone()[0]
    if last is None:
        raise AnalysisError("NO_ROWS_IN_PERIOD", "No customers with dates.")
    cells = con.execute(f"""SELECT cohort, k, count(DISTINCT cust) FROM act WHERE k <= {int(max_months)} GROUP BY 1, 2 ORDER BY 1, 2""").fetchall()
    sizes = {co: n for co, k, n in cells if k == 0}
    observable = {co: (last.year - co.year) * 12 + last.month - co.month for co in sizes}
    rows = []
    for co in sorted(sizes):
        r = {"cohort": co.strftime("%Y-%m"), "customers": sizes[co]}
        for k in range(0, min(observable[co], max_months) + 1):
            r[f"month_{k}"] = next((n for cc, kk, n in cells if cc == co and kk == k), 0) / sizes[co]
        rows.append(r)
    pooled = []
    for k in range(0, max_months + 1):
        at_risk = sum(n for co, n in sizes.items() if observable[co] >= k)
        if not at_risk:
            break
        active = sum(n for co, kk, n in cells if kk == k and observable[co] >= k)
        pooled.append({"month": k, "at_risk": at_risk, "active": active, "retention": active / at_risk})
    days = [n for (n,) in con.execute(f"SELECT count(DISTINCT {d}::DATE) FROM t WHERE {c} IS NOT NULL AND {d} IS NOT NULL GROUP BY {c}").fetchall()]
    bought = [n for n in (sum(x >= k for x in days) for k in range(1, 5)) if n]
    repeat = [{"times": k + 1, "customers": n, "left": n - bought[k + 1] if k + 1 < len(bought) else None,
               "share_of": [n / b for b in bought]} for k, n in enumerate(bought)]  # share_of[j]: against the customers of step j
    width = max((len(r) - 2 for r in rows), default=0)
    return {"columns": ["cohort", "customers", *[f"month_{k}" for k in range(width)]], "rows": rows, "pooled": pooled, "repeat": repeat,
            "last_month": last.strftime("%Y-%m"), "total_customers": sum(sizes.values())}


def price_volume(con: duckdb.DuckDBPyConnection, item: str, qty: str, revenue_sql: str, date_col: str, base: tuple[str, str], current: tuple[str, str]) -> dict:
    """Revenue change between two periods = volume + price + new − lost, exactly. Per item with sales in both:
    volume = (q1 − q0) · p0, price = (p1 − p0) · q1, where p = revenue / quantity. Items sold in one period only are 'new' or 'lost'."""
    i, q, d = qi(item), qi(qty), qi(date_col)
    sql = f"""SELECT {i}::VARCHAR AS item,
        sum({q}) FILTER (WHERE {d} >= ?::DATE AND {d} < ?::DATE), sum({revenue_sql}) FILTER (WHERE {d} >= ?::DATE AND {d} < ?::DATE),
        sum({q}) FILTER (WHERE {d} >= ?::DATE AND {d} < ?::DATE), sum({revenue_sql}) FILTER (WHERE {d} >= ?::DATE AND {d} < ?::DATE)
        FROM t GROUP BY 1 ORDER BY 1"""
    rows = []
    for name, q0, r0, q1, r1 in con.execute(sql, [*base, *base, *current, *current]).fetchall():
        q0, r0, q1, r1 = (float(x or 0) for x in (q0, r0, q1, r1))
        row = {"item": name, "qty_base": q0, "revenue_base": r0, "qty_current": q1, "revenue_current": r1, "volume": 0.0, "price": 0.0, "new": 0.0, "lost": 0.0}
        if q0 and q1:
            p0, p1 = r0 / q0, r1 / q1
            row.update(volume=(q1 - q0) * p0, price=(p1 - p0) * q1)
        elif q1:
            row["new"] = r1
        elif q0:
            row["lost"] = -r0
        else:
            continue
        row["change"] = r1 - r0
        rows.append(row)
    tot_sql = f"SELECT sum({revenue_sql}) FROM t WHERE {d} >= ?::DATE AND {d} < ?::DATE"
    r0, r1 = (float(con.execute(tot_sql, list(p)).fetchone()[0] or 0) for p in (base, current))
    totals = {k: sum(r[k] for r in rows) for k in ("volume", "price", "new", "lost")}
    explained = sum(totals.values())
    if abs(explained - (r1 - r0)) > max(1e-9 * abs(r1), 0.005):  # independent totals must be fully explained
        raise AnalysisError("RECONCILIATION_FAILED", f"Effects add up to {explained}, revenue changed by {r1 - r0}.")
    return {"rows": rows, "totals": {**totals, "base": r0, "current": r1, "change": r1 - r0}, "reconciled": True}


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def union_mapping(cards: list[dict]) -> list[dict]:
    """Map each file's columns onto the first file's: same name, then same name ignoring case and punctuation (applied),
    then one unmatched column of the same meaning (suggested, the user confirms). Anything else stays as its own column."""
    base = {c["name"]: c for c in cards[0]["columns"]}
    out = []
    for card in cards[1:]:
        cols, used, entries = card["columns"], set(), []
        for c in cols:
            hit = c["name"] if c["name"] in base else next((b for b in base if norm(b) == norm(c["name"])), None)
            if hit:
                used.add(hit)
                entries.append({"column": c["name"], "target": hit, "status": "same" if hit == c["name"] else "renamed"})
        for c in cols:
            if any(e["column"] == c["name"] for e in entries):
                continue
            free = [b for b, bc in base.items() if b not in used and bc["semantic_type"] == c["semantic_type"]]
            if len(free) == 1:
                used.add(free[0])
                entries.append({"column": c["name"], "target": free[0], "status": "suggested",
                                "why": f"the only unmatched {c['semantic_type']} column in the first file"})
            else:
                entries.append({"column": c["name"], "target": c["name"], "status": "extra"})
        missing = [b for b in base if b not in used]
        out.append({"columns": entries, "missing": missing})
    return out
