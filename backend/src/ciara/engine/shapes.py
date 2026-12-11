"""Skill S1.3: common question shapes filled into fixed read-only SQL templates. The rules pick the template and its columns;
the SQL gate still checks the result. Each template answers only when every slot matches one known column or metric,
otherwise None and the question goes to the planner (precision over recall)."""

import re

from .analysis import METRIC_WORDS, find_metric, metric_contract, norm, numeric_col, sql_expr
from .pii import is_personal

LEAD = r"^(?:show(?: me)?|list|give me)?\s*(?:the\s+)?"
GROUP_BY = r"\s+(?:by|per|for each|in each|across)\s+"
TOP = re.compile(LEAD + r"(top|bottom|best|worst)\s+(\d{1,3})\s+(.+?)\s+by\s+(.+)$")
TREND = re.compile(LEAD + r"(.+?)\s+(?:by|per|each|every)\s+(month|week|day)$")
TREND_ADJ = re.compile(LEAD + r"(monthly|weekly|daily)\s+(.+)$")
MEDIAN = re.compile(LEAD + r"median\s+(.+?)" + GROUP_BY + r"(.+)$")
UNITS = re.compile(LEAD + r"(?:total\s+)?(?:units|quantity|qty|items|pieces)\s+sold" + GROUP_BY + r"(.+)$")
SHARE = re.compile(LEAD + r"(?:share|percentage|percent)\s+of\s+(.+?)" + GROUP_BY + r"(.+)$")
GRAIN = {"monthly": "month", "weekly": "week", "daily": "day"}


def q_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def column(phrase: str, cols: dict) -> str | None:
    """The one column whose name is the phrase, allowing a plural ('regions')."""
    p = norm(phrase)
    hits = [c for c in cols if norm(c) in (p, p[:-1] if p.endswith("s") else p, p[:-2] if p.endswith("es") else p)]
    return hits[0] if len(hits) == 1 else None


def metric(phrase: str, card: dict) -> dict | None:
    """A card metric named by the whole phrase (its own words or an everyday word), never a guess from part of it."""
    p = norm(phrase)
    metrics = card.get("candidate_metrics", [])
    m = find_metric(p, metrics)
    if not m:
        return None
    words = [w for x in metrics if x["id"] == m for w in [*(x.get("say") or []), x["name"].lower()]] + [w for ws in METRIC_WORDS.values() for w in ws]
    return metric_contract(m, card) if p in {norm(w) for w in words} else None


def shape_sql(question: str, card: dict) -> dict | None:
    """{name, sql, group, purpose} for the one template the question fits, or None. `card` is the file's own card:
    the SQL path reads table t only, so a related file's column never fills a slot."""
    q = norm(question)
    names = {c["name"] for c in card["columns"]}
    cols = {c["name"]: c for c in card["columns"] if not is_personal(c)}  # a personal column fills no slot
    if m := TOP.match(q):
        word, n, g, what = m.groups()
        group, met = column(g, cols), metric(what, card)
        if not group or not met or not 1 <= int(n) <= 100:
            return None
        e = sql_expr(met["formula_ast"], names)
        order = "DESC" if word in ("top", "best") else "ASC"
        return {"name": "top_n", "group": group, "purpose": f"{word.capitalize()} {n} {group} by {met['name']}",
                "sql": f"SELECT {q_ident(group)}, {e} AS {q_ident(met['id'])} FROM t GROUP BY 1 ORDER BY 2 {order} NULLS LAST, 1 LIMIT {int(n)}"}
    trend = TREND.match(q) or TREND_ADJ.match(q)
    if trend:
        what, grain = trend.groups() if trend.re is TREND else trend.groups()[::-1]
        grain = GRAIN.get(grain, grain)
        met = metric(what, card)
        times = [c for c in card["columns"] if c["role"] == "timestamp"]
        if not met or len(times) != 1:
            return None
        e = sql_expr(met["formula_ast"], names)
        t = q_ident(times[0]["name"])
        return {"name": "trend", "group": times[0]["name"], "purpose": f"{met['name']} by {grain}",
                "sql": f"SELECT date_trunc('{grain}', {t}) AS {grain}, {e} AS {q_ident(met['id'])} FROM t WHERE {t} IS NOT NULL GROUP BY 1 ORDER BY 1"}
    if m := MEDIAN.match(q):
        value, group = column(m.group(1), cols), column(m.group(2), cols)
        if not value or not group or not numeric_col(cols[value]) or value == group:
            return None
        v = q_ident(value)
        return {"name": "median", "group": group, "purpose": f"Median {value} by {group}",
                "sql": f"SELECT {q_ident(group)}, median({v}) AS {q_ident('median_' + value)}, count({v}) AS rows_with_value "
                       f"FROM t GROUP BY 1 ORDER BY 1"}
    if m := UNITS.match(q):
        group = column(m.group(1), cols)
        units = [c for c in card["columns"] if c["semantic_type"] in ("count", "quantity") and c["role"] == "measure"
                 and c.get("additive", "additive") == "additive"]
        if not group or len(units) != 1:
            return None
        u = q_ident(units[0]["name"])
        return {"name": "units", "group": group, "purpose": f"Units sold ({units[0]['name']}) by {group}",
                "sql": f"SELECT {q_ident(group)}, sum({u}) AS units_sold FROM t GROUP BY 1 ORDER BY 2 DESC NULLS LAST, 1"}
    if m := SHARE.match(q):
        met, group = metric(m.group(1), card), column(m.group(2), cols)
        if not met or not group or met["kind"] != "sum":  # only a sum splits into shares that add up to 100%
            return None
        e = sql_expr(met["formula_ast"], names)
        return {"name": "share", "group": group, "purpose": f"Share of {met['name']} by {group}",
                "sql": f"SELECT {q_ident(group)}, {e} AS {q_ident(met['id'])}, 100.0 * {e} / sum({e}) OVER () AS share_pct "
                       f"FROM t GROUP BY 1 ORDER BY 2 DESC NULLS LAST, 1"}
    return None
