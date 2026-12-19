"""Where a change between two periods sits: the factors behind it and the groups that moved. Every split adds up to the change exactly,
or it is not shown. It says where a figure moved, never why: no cause is implied.
Midpoint splits as in nimrodfisher/data-analytics-skills (metric-movement-explainer, MIT), written again for DuckDB and the data card."""

import duckdb

from .analysis import AnalysisError, metric_contract, sql_expr
from .calculate import EMPTY, label_of, unused
from .pii import is_personal
from .profile import qi

SHOWN = 8  # groups named; the rest are one row
STANDS_OUT = 0.3  # below this share of the change, no group is singled out


def base_of(result: dict) -> str:
    """The earlier period the change sentence leads with."""
    return "last_year" if any(r["key"] == "last_year" for r in result["rows"]) else "previous"


def split_columns(card: dict) -> list[str]:
    cols = [c for c in card["columns"] if c["role"] == "dimension" and c["semantic_type"] == "category" and not is_personal(c) and 2 <= (c.get("distinct") or 0) <= 50]
    return [c["name"] for c in sorted(cols, key=lambda c: c["distinct"])[:3]]


def same(a: float, b: float) -> bool:
    return abs(a - b) <= max(1e-9 * max(abs(a), abs(b)), 1e-9)


def measured(con, exprs: list[str], time_col: str, w: dict, group: str | None = None) -> dict:
    """{group: [values..., rows]} inside one period; {None: ...} without a group."""
    g = f"CASE WHEN trim({qi(group)}::VARCHAR) <> '' THEN {qi(group)}::VARCHAR END" if group else "NULL"
    t = qi(time_col)
    got = con.execute(f"SELECT {g}, {', '.join(exprs)}, count(*) FROM t WHERE {t} >= ?::DATE AND {t} < ?::DATE GROUP BY 1", [w["start"], w["end"]]).fetchall()
    return {r[0]: [float(v or 0) for v in r[1:-1]] + [int(r[-1])] for r in got}


def midpoint(n0: float, v0: float, n1: float, v1: float) -> tuple[float, float]:
    """(from the count, from the value of each); the two add up to n1*v1 - n0*v0."""
    return (n1 - n0) * (v0 + v1) / 2, (v1 - v0) * (n0 + n1) / 2


def factors(con, metric: dict, card: dict, columns: set[str], w0: dict, w1: dict) -> dict | None:
    """A money total = how many orders (or rows) x the value of each."""
    if metric["kind"] != "sum":
        return None
    many, each = "Number of rows", "Average of each row"
    count = "count(*)"
    if any(m["id"] == "order_count" for m in card.get("candidate_metrics", [])):
        orders = metric_contract("order_count", card)
        count = sql_expr(orders["formula_ast"], columns)
        many, each = f"Number of {orders['name'].lower()}", f"Average per one of the {orders['name'].lower()}"
        if orders["name"] == "Orders":
            each = "Average order value"
    exprs = [sql_expr(metric["formula_ast"], columns), count]
    (s0, n0, r0), (s1, n1, r1) = (measured(con, exprs, metric["time_column"], w)[None] for w in (w0, w1))
    if not n0 or not n1:
        return None
    a, b = midpoint(n0, s0 / n0, n1, s1 / n1)
    return {"key": "part", "rows": [(many, a, r0 + r1), (each, b, r0 + r1)], "rows_in_scope": r0 + r1,
            "method": f"{many} is measured at the average value of the two periods; {each.lower()} at the average count. The two add up to the change."}


def by_group(con, metric: dict, columns: set[str], w0: dict, w1: dict, group: str) -> dict | None:
    """What each group adds to the change. For a ratio: its own rate, plus the shift of weight towards or away from it."""
    ast, t = metric["formula_ast"], metric["time_column"]
    ratio = ast.get("agg") == "div"
    exprs = [sql_expr(a, columns) for a in ast["args"]] if ratio else [sql_expr(ast, columns)]
    whole0, whole1 = (measured(con, exprs, t, w)[None] for w in (w0, w1))
    g0, g1 = (measured(con, exprs, t, w, group) for w in (w0, w1))
    for whole, parts in ((whole0, g0), (whole1, g1)):
        if any(not same(sum(p[i] for p in parts.values()), whole[i]) for i in range(len(exprs))):
            return None  # an order in two groups, say: the parts would not add up
    names, none = sorted({*g0, *g1} - {None}), [0.0] * len(exprs) + [0]
    names += [None] * (None in g0 or None in g1)
    out, rates, mix = [], 0.0, 0.0
    if ratio and not (whole0[1] and whole1[1]):
        return None
    for n in names:
        a, b = g0.get(n, none), g1.get(n, none)
        if ratio:
            ra, rb = a[0] / a[1] if a[1] else None, b[0] / b[1] if b[1] else None
            ra, rb = (rb if ra is None else ra) or 0.0, (ra if rb is None else rb) or 0.0
            wa, wb = a[1] / whole0[1], b[1] / whole1[1]
            rate = (rb - ra) * (wa + wb) / 2
            shift = (wb - wa) * ((ra + rb) / 2 - (whole0[0] / whole0[1] + whole1[0] / whole1[1]) / 2)
            rates, mix, change = rates + rate, mix + shift, rate + shift
        else:
            change = b[0] - a[0]
        out.append((n, change, a[-1] + b[-1]))
    method = (f"Each {label_of(group)} adds its own change in the rate (at its average weight) plus its change in weight (at its distance from the overall rate)."
              if ratio else f"Each {label_of(group)}: its figure in the later period minus the earlier one.")
    return {"key": group, "rows": out, "rows_in_scope": whole0[-1] + whole1[-1], "method": method, "rates": rates if ratio else None, "mix": mix if ratio else None}


def concentration(rows: list[tuple]) -> float:
    """0 when every group moved alike, 1 when one group is the whole movement: comparable between columns with few and many groups."""
    moved = sum(abs(c) for _, c, _ in rows)
    return (max(abs(c) for _, c, _ in rows) / moved - 1 / len(rows)) / (1 - 1 / len(rows)) if moved and len(rows) > 1 else 0.0


def splits(spec: dict, result: dict, card: dict, columns: set[str], open_view, group: str | None = None) -> dict[str, dict]:
    """{'factors': ..., 'groups': ...}, each a result table in the aggregate shape; a split that cannot be exact is left out.
    `result` is compute_change's, so a period that is not complete is cut the same way here. `group` pins the column on a re-run."""
    metric = spec["metric"]
    by = {r["key"]: r for r in result["rows"]}
    w1, w0 = by["current"], by[base_of(result)]
    v1, v0 = w1[metric["id"]], w0[metric["id"]]
    if v0 is None or same(v0, v1):
        return {}
    con = duckdb.connect()
    try:
        open_view(con)
        out = {"factors": factors(con, metric, card, columns, w0, w1)}
        tried = [s for c in ([group] if group else split_columns(card)) if (s := by_group(con, metric, columns, w0, w1, c))]
    finally:
        con.close()
    if best := max(tried, key=lambda s: concentration(s["rows"]), default=None):
        out["groups"] = best
        if best["rates"] is not None:
            name = label_of(best["key"])
            out["factors"] = {"key": "part", "rows_in_scope": best["rows_in_scope"], "method": best["method"], "group": best["key"],
                              "rows": [(f"Rates inside each {name}", best["rates"], best["rows_in_scope"]), (f"Mix of {name}", best["mix"], best["rows_in_scope"])]}
    for s in filter(None, out.values()):
        if not same(sum(c for _, c, _ in s["rows"]), v1 - v0):
            raise AnalysisError("RECONCILIATION_FAILED", f"The parts of the change do not add up to {v1 - v0}.")
    return {k: as_result(s, metric, w0, w1, v1 - v0) for k, s in out.items() if s}


def as_result(s: dict, metric: dict, w0: dict, w1: dict, change: float) -> dict:
    key, names = s["key"], {n for n, _, _ in s["rows"]}
    empty = unused(EMPTY, "(no value)", names)
    rows = sorted(((empty if n is None else n, c, k) for n, c, k in s["rows"]), key=lambda r: -abs(r[1]))
    other = None
    if len(rows) > SHOWN + 1:
        other, rest = unused("Other", "All other groups", names), rows[SHOWN:]
        rows = [*rows[:SHOWN], (other, sum(c for _, c, _ in rest), sum(k for *_, k in rest))]
    return {
        "kind": "result_table", "columns": [key, "change", "row_count"],
        "rows": [{key: n, "change": c, "row_count": k} for n, c, k in rows],
        "metadata": {"metric": f"Change in {metric['name']}", "metric_id": "change", "unit": metric["unit"], "format": metric["format"], "kind": "sum", "additive": True,
                     "definition": f"{metric['definition']}, {w1['period']} minus {w0['period']}", "period": None, "reconciled": True, "total": change,
                     "rows_in_scope": s["rows_in_scope"], "shares": None, "grain": None, "other": other, "empty": empty, "method": s["method"],
                     "split": s.get("group") or key, "from": w0["period"], "to": w1["period"], "name": metric["name"]},
    }


def split_claim(result: dict) -> tuple[dict, dict]:
    meta, key = result["metadata"], result["columns"][0]
    change, style = meta["total"], meta["format"]
    named = [r for r in result["rows"] if r[key] != meta["other"]]
    top = max(named, key=lambda r: abs(r["change"]))
    d = {"name": meta["name"], "from": meta["from"], "to": meta["to"], "size": abs(change), "change": change, "split": label_of(key),
         "top": top[key], "top_size": abs(top["change"]), "top_change": top["change"], "share": top["change"] / change,
         "sizes": [{key: r[key], "size": abs(r["change"])} for r in named]}
    word = lambda v: "rose" if v > 0 else "fell"  # noqa: E731
    sign = lambda v, p: {"op": "gt" if v > 0 else "lt", "a": p, "b": 0}  # noqa: E731
    text = "{{name}} " + word(change) + " by {{size}} from {{from}} to {{to}}. "
    asserts = [sign(change, "/derived/change")]
    if key == "part":  # two parts: both are said, with their direction
        for i, r in enumerate(named):
            d |= {f"part{i}": r[key], f"part{i}_size": abs(r["change"]), f"part{i}_change": r["change"]}
            asserts.append(sign(r["change"], f"/derived/part{i}_change")) if r["change"] else None
            text += f"{{{{part{i}}}}}: {{{{part{i}_size}}}} " + ("up. " if r["change"] > 0 else "down. " if r["change"] < 0 else "either way. ")
    else:
        text += "By {{split}}, {{top}} moved most: it " + word(top["change"]) + " by {{top_size}}"
        asserts += [{"op": "max", "group_pointer": "/derived/top", "over": "/derived/sizes", "value_key": "size"}, sign(top["change"], "/derived/top_change")]
        if STANDS_OUT <= d["share"] <= 1:
            text += ", {{share}} of the change."
        elif 0 < d["share"] < STANDS_OUT:
            text += ", {{share}} of the change, so no single group stands out."
        else:  # against the total, or more than all of it
            text += ", and other groups moved the other way."
    used = ["name", "from", "to", "size", "split", "top", "top_size", "share", *(f"part{i}{x}" for i in range(len(named)) for x in ("", "_size"))]
    money = {"size", "top_size"}
    return {"text_template": text.strip(), "allowed_interpretation": "descriptive", "assertions": asserts,
            "bindings": [{"token": k, "pointer": f"/derived/{k}", "format": style if k in money or k.endswith("_size") else "pct" if k == "share" else "text"}
                         for k in used if "{{" + k + "}}" in text]}, d
