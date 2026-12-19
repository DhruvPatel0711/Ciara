"""SQL that runs but can return a wrong number. The gate (sqlgate.py) decides what is safe to run; this says what to doubt in the result.
Rules chosen from nimrodfisher/data-analytics-skills (sql-review, MIT); read from the parsed tree and the data card, not by pattern."""

import sqlglot
from sqlglot import exp


def sql_risks(sql: str, card: dict) -> list[str]:
    tree = sqlglot.parse_one(sql, read="duckdb")
    cols = {c["name"].lower(): c for c in card["columns"]}
    out = []
    if any(isinstance(side, exp.Null) for n in tree.find_all(exp.EQ, exp.NEQ) for side in (n.left, n.right)):
        out.append("It compares with NULL using = or <>, which is never true, so those rows are lost. IS NULL was probably meant.")
    if any(isinstance(n.this, exp.In) and n.this.args.get("query") for n in tree.find_all(exp.Not)):
        out.append("It uses NOT IN with a query: one empty value in that list makes the whole result empty.")
    if any(n.this.find(exp.Div) for n in tree.find_all(exp.Avg)):
        out.append("It averages a ratio worked out row by row, so a tiny row counts as much as a big one. The total divided by the total is usually meant.")
    for n in tree.find_all(exp.Between):
        c = cols.get(n.this.name.lower()) if isinstance(n.this, exp.Column) else None
        high = n.args["high"].find(exp.Literal)
        if c and c["physical_type"].upper().startswith("TIMESTAMP") and high and len(high.name) == 10:
            out.append(f"BETWEEN on '{c['name']}' stops at the start of the last day, so most of that day is left out.")
    for n in tree.find_all(exp.Sum):
        c = cols.get(n.this.name.lower()) if isinstance(n.this, exp.Column) else None
        if c and c.get("additive", "additive") != "additive":
            out.append(f"It adds up '{c['name']}', which is a price, rate, balance or ID, so the total means nothing.")
    if any(s.args.get("joins") and s.find(exp.Sum, exp.Count, exp.Avg) for s in tree.find_all(exp.Select)):
        out.append("It joins rows and then adds them up: a row with more than one match is counted more than once.")
    return list(dict.fromkeys(out))
