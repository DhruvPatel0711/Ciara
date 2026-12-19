"""Customer groups (RFM): how recently, how often and how much each customer bought, scored 1 to 5 against the other customers of the file.
One customer is in exactly one group. Only group totals leave this module, never a customer."""

import duckdb

from .analysis import AnalysisError, metric_contract, sql_expr
from .evidence import fmt, indian_group
from .profile import qi
from .semantics import CUSTOMER_RE, ends_in_id

FEWEST = 20  # below this, a fifth of the customers is a handful of people
ORDER = ["Best", "Regular", "New", "At risk", "Lost"]
RULES = ["Each customer gets 1 to 5 for how recently, how often and how much they bought, compared with the other customers in this file; equal figures get equal scores.",
         "Best: 4 or 5 on all three. New: 4 or 5 for recency, and the first purchase is recent too. Regular: the others who bought recently enough.",
         "At risk: 1 or 2 for recency, but 4 or 5 for how often or how much. Lost: 1 or 2 for recency and neither."]


def needs(card: dict) -> dict:
    """{customer, date, money, orders}; a value is None when the file does not have it."""
    metrics = card.get("candidate_metrics", [])
    who = next((m["columns"][0] for m in metrics if m["id"] == "customers"), None) or next(
        (c["name"] for c in card["columns"] if CUSTOMER_RE.search(c["name"]) and ends_in_id(c["name"])), None)  # 50 customers or fewer: the card calls their id a category
    when = next((c["name"] for c in card["columns"] if c["role"] == "timestamp" and c["physical_type"].upper().startswith(("DATE", "TIMESTAMP"))
                 and not any(w["code"] == "DATE_AMBIGUOUS" for w in c.get("warnings", []))), None)
    money = next((m["id"] for m in metrics if m.get("kind", "sum") == "sum" and m.get("format") == "inr"), None)
    return {"customer": who, "date": when, "money": money, "orders": next((m["id"] for m in metrics if m["id"] == "order_count"), None)}


def customer_groups(card: dict, columns: set[str], open_view) -> dict:
    n = needs(card)
    metric = metric_contract(n["money"], card)
    c, d = qi(n["customer"]), f"{qi(n['date'])}::DATE"
    times = sql_expr(metric_contract("order_count", card)["formula_ast"], columns) if n["orders"] else f"count(DISTINCT {d})"
    money = sql_expr(metric["formula_ast"], columns)
    keep = f"{c} IS NOT NULL AND trim({c}::VARCHAR) <> '' AND {d} IS NOT NULL"
    score = lambda by: f"least(5, floor(percent_rank() OVER (ORDER BY {by}) * 5)::INT + 1)"  # noqa: E731  (ties share a rank, so they share a score)
    con = duckdb.connect()
    try:
        open_view(con)
        con.execute(f"""CREATE TEMP TABLE who AS SELECT *, {score('last')} AS r, {score('times')} AS f, {score('spent')} AS m FROM (
            SELECT {c} AS id, min({d}) AS first, max({d}) AS last, count(DISTINCT {d}) AS days, {times} AS times, coalesce({money}, 0)::DOUBLE AS spent, count(*) AS n
            FROM t WHERE {keep} GROUP BY 1)""")
        people, end, start = con.execute("SELECT count(*), max(last), min(first) FROM who").fetchone()
        if people < FEWEST:
            raise AnalysisError("SAMPLE_TOO_SMALL", f"This file has {people} customers with a date. Groups compare customers with each other, which needs at least {FEWEST}.")
        if start == end:
            raise AnalysisError("NO_ROWS_IN_PERIOD", "Every purchase in this file is on one day, so nobody can be called recent or lost.")
        # the usual wait between two purchases: someone still inside it has not gone quiet, whatever their rank
        wait = con.execute("SELECT median(date_diff('day', first, last) / (days - 1)) FROM who WHERE days > 1").fetchone()[0]
        con.execute("""CREATE TEMP TABLE grouped AS SELECT *, CASE
                WHEN r >= 4 AND f >= 4 AND m >= 4 THEN 'Best'
                WHEN r >= 4 AND first >= (SELECT min(last) FROM who WHERE r >= 4) THEN 'New'
                WHEN r >= 3 OR date_diff('day', last, ?::DATE) <= ? THEN 'Regular'
                WHEN f >= 4 OR m >= 4 THEN 'At risk' ELSE 'Lost' END AS g FROM who""", [end, wait or 0])
        got = {r[0]: r[1:] for r in con.execute("SELECT g, count(*), sum(spent), sum(n), median(date_diff('day', last, ?::DATE)), median(times), avg(spent) FROM grouped GROUP BY 1", [end]).fetchall()}
        total, rows, all_rows = con.execute(f"SELECT coalesce({money}, 0)::DOUBLE, count(*), (SELECT count(*) FROM t) FROM t WHERE {keep}").fetchone()
    finally:
        con.close()
    if sum(v[0] for v in got.values()) != people or sum(v[2] for v in got.values()) != rows or abs(sum(v[1] for v in got.values()) - total) > max(1e-9 * abs(total), 0.005):
        raise AnalysisError("RECONCILIATION_FAILED", "The customer groups do not add up to the whole file.")
    once = "orders" if n["orders"] else "days with a purchase"
    style = metric["format"]
    facts = [f"{g}: usually {fmt(got[g][4], 'num')} {once}, {fmt(got[g][5], style)} spent per customer, last purchase {fmt(got[g][3], 'num')} days before {end}."
             for g in ORDER if g in got]
    notes = [*facts, *RULES]
    if wait:
        notes.append(f"Customers who come back usually wait {fmt(wait, 'num')} days, so nobody who bought within that time is called at risk or lost.")
    if rows < all_rows:
        notes.append(f"{indian_group(all_rows - rows)} row(s) have no customer or no date and are left out.")
    base = {"period": None, "reconciled": True, "additive": True, "rows_in_scope": rows, "grain": None, "from": str(start), "to": str(end)}

    def table(mid: str, i: int, whole: float, **meta) -> dict:
        lines = [{"customer_group": g, mid: float(got[g][i]), "row_count": int(got[g][2])} for g in ORDER if g in got]
        shares = {x["customer_group"]: x[mid] / whole for x in lines} if whole > 0 and all(x[mid] >= 0 for x in lines) else None
        return {"kind": "result_table", "columns": ["customer_group", mid, "row_count"], "rows": lines, "metadata": {**base, "metric_id": mid, "total": whole, "shares": shares, **meta}}
    return {"notes": notes,
            "customers": table("customers", 0, float(people), metric="Customers", unit=None, format="num", kind="count", definition=f"count of different {n['customer']}"),
            "sales": table("spent", 1, total, metric=metric["name"], unit=metric["unit"], format=style, kind="sum", definition=metric["definition"])}


def groups_claim(result: dict, sales: dict | None = None) -> tuple[dict, dict]:
    """The sentence for one table. With `sales`, the customers' sentence also says what the best ones bring."""
    meta, mid = result["metadata"], result["columns"][1]
    by = {r["customer_group"]: r[mid] for r in result["rows"]}
    top = max(by, key=by.get)
    d = {"total": meta["total"], "top": top, "top_value": by[top], "metric": meta["metric"], "from": meta["from"], "to": meta["to"]}
    styles = {"total": meta["format"], "top_value": meta["format"], "risk": meta["format"], "lost": meta["format"]}
    if sales:
        text = "{{total}} customers bought from {{from}} to {{to}}. The largest group is {{top}}, with {{top_value}}."
        if "Best" in by and (money := sales["metadata"]["shares"]):
            d |= {"best": meta["shares"]["Best"], "best_money": money["Best"], "money": sales["metadata"]["metric"]}
            text += " The best customers are {{best}} of all customers and bring {{best_money}} of {{money}}."
        quiet = [(k, g, w) for k, g, w in (("risk", "At risk", "{{risk}} are at risk"), ("lost", "Lost", "{{lost}} are lost")) if g in by]
        d |= {k: by[g] for k, g, _ in quiet}
        text += f" {' and '.join(w for *_, w in quiet)}." if quiet else ""
    else:
        text = "{{metric}} from {{from}} to {{to}} was {{total}}. The group {{top}} brings the most, {{top_value}}"
        if meta["shares"]:
            d["top_share"] = meta["shares"][top]
            text += ", {{top_share}} of the total"
        text += "."
    return {"text_template": text, "allowed_interpretation": "descriptive",
            "assertions": [{"op": "max", "group_pointer": "/derived/top", "over": "/rows", "value_key": mid}],
            "bindings": [{"token": k, "pointer": f"/derived/{k}", "format": styles.get(k, "pct" if k in ("best", "best_money", "top_share") else "text")}
                         for k in d if "{{" + k + "}}" in text]}, d
