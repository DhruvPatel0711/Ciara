"""Slice S0: question -> fixed plan -> DuckDB result. Deterministic; no LLM in this path."""

import re
from dataclasses import dataclass
from datetime import date
import duckdb

from ..tools.schemas import AggregateMetricArgs, AnalysisPlan, Period, PlanStep
from .periods import FORECAST_RE, PeriodError, months_between, parse_period
from .semantics import is_numeric_type

SYNONYMS = {"net_sales": ["net sales", "net revenue", "sales", "revenue"]}
QUARTER_MONTHS = {1: "Jan–Mar", 2: "Apr–Jun", 3: "Jul–Sep", 4: "Oct–Dec"}


class AnalysisError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class Intent:
    metric: str
    group_by: str
    period: Period | None


def last_completed_quarter(as_of: date) -> Period:
    q = (as_of.month - 1) // 3  # current quarter index 0..3; the previous one is completed
    year = as_of.year if q else as_of.year - 1
    q = q or 4
    start = date(year, 3 * (q - 1) + 1, 1)
    end = date(year + (q == 4), (3 * q) % 12 + 1, 1)
    fy_start = year if q > 1 else year - 1  # India FY runs Apr–Mar
    fy_q = (q - 2) % 4 + 1
    label = f"Q{q} {year} ({QUARTER_MONTHS[q]} {year}; FY{fy_start}-{str(fy_start + 1)[2:]} Q{fy_q})"
    return Period(start=start.isoformat(), end=end.isoformat(), label=label)


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def card_metric(q: str, metrics: list[dict]) -> str | None:
    """The card metric whose phrase appears in the question; the longest phrase wins ('average order value' over 'orders')."""
    hits = [(len(p), m["id"]) for m in metrics for p in m.get("say") or SYNONYMS.get(m["id"], [])
            if re.search(rf"\b{re.escape(p)}\b", q)]
    return max(hits)[1] if hits else None


def find_metric(q: str, metrics: list[dict]) -> str | None:
    """The card's own phrases first; only when none matches, the metric-words skill tries everyday words."""
    if found := card_metric(q, metrics):
        return found
    read = skill_metric(q, metrics)
    return read[0] if read else None


# Skill S1.1: everyday words for the card's metrics, matched by metric type because ids differ per file.
# Left out on purpose: 'gmv'/'gross' (gross, not net, in Indian e-commerce), 'basket size' (often units), a bare 'bill'.
METRIC_WORDS = {
    "money": ["money", "spend", "spending", "amount spent", "takings", "turnover", "billing", "billed amount", "bill amount", "sales value"],
    "orders": ["bills", "number of bills", "transactions", "number of transactions", "invoice count", "number of invoices"],
    "customers": ["shoppers", "clients", "number of buyers", "unique buyers", "number of shoppers"],
    "aov": ["ticket size", "average ticket", "average ticket size", "basket value", "average basket value", "average bill value",
            "average invoice value"],
}
# A word that changes the aggregation: the skill abstains rather than return a plain total (precision over recall).
# Change words (change, growth, vs) are not here: the change path sends its whole question through find_metric.
AGG_WORDS = re.compile(r"\b(median|mean|average|avg|max|maximum|min|minimum|highest|lowest|per|share|percent|percentage)\b|%")
# The same idea for the card's own phrases; 'per' is left out there ('net sales per region' reads as 'by region').
RESHAPE_WORDS = re.compile(r"\b(median|mean|average|avg|max|maximum|min|minimum|highest|lowest|share|percent|percentage)\b|%")
COUNT_WORDS = re.compile(r"\b(how many|number of|count)\b")


def metric_type(m: dict) -> str | None:
    if m["id"] in ("order_count", "customers", "aov"):
        return {"order_count": "orders"}.get(m["id"], m["id"])
    return "money" if m.get("kind") == "sum" and m.get("unit") == "INR" else None


def skill_metric(q: str, metrics: list[dict]) -> tuple[str, str] | None:
    """(metric id, the word read) when exactly one card metric fits an everyday word and nothing else in the question
    changes the aggregation; otherwise None, so the question goes to the planner."""
    hits = [(len(p), p, t) for t, words in METRIC_WORDS.items() for p in words if re.search(rf"\b{re.escape(p)}\b", q)]
    if not hits:
        return None
    _, word, kind = max(hits)
    fits = [m for m in metrics if metric_type(m) == kind]
    if len(fits) != 1:
        return None
    rest = re.sub(rf"\b{re.escape(word)}\b", " ", q)
    if AGG_WORDS.search(rest) or (kind in ("money", "aov") and COUNT_WORDS.search(rest)):
        return None
    if any(t != kind for _, p, t in hits if p not in word):  # two different metrics named ('spend' and 'bills')
        return None
    return fits[0]["id"], word


# Skill S1.2: compare wording sent to the existing compare action. Causal words ('affect', 'cause', 'drive') are not here.
COMPARE_RE = re.compile(r"\b(differ|differs|different|difference|differences|vary|varies|variation|linked to|link between|related to|"
                        r"relationship between|associated with|association between|correlated?|correlation|depends? on)\b")


def numeric_col(c: dict) -> bool:
    return (is_numeric_type(c["physical_type"]) and c["semantic_type"] not in ("identifier", "category", "boolean", "date", "datetime"))


def compare_intent(question: str, card: dict) -> tuple[str, str] | None:
    """(outcome, group) when the question asks whether one thing differs by, or goes with, another, and names exactly two
    things the engine knows: a column or a per-row (sum) metric, plus a column. Otherwise None (rules go on, then the planner)."""
    q = norm(question)
    if not COMPARE_RE.search(q):
        return None
    metrics, cols = card.get("candidate_metrics", []), {c["name"]: c for c in card["columns"]}
    words = [(norm(c), c) for c in cols]  # a column first: 'gross amount inr' is the column, not the metric summing it
    words += [(p, m["id"]) for m in metrics for p in [*(m.get("say") or []), *METRIC_WORDS.get(metric_type(m) or "", [])]]
    found = {}
    for p, thing in words:
        for h in re.finditer(rf"\b{re.escape(norm(p))}s?\b", q):
            found.setdefault(h.span(), thing)
    spans = [(a, b, t) for (a, b), t in found.items() if not any(a2 <= a and b <= b2 and b2 - a2 > b - a for a2, b2 in found)]
    things = list(dict.fromkeys(t for _, _, t in sorted(spans)))  # in the order the question names them
    if len(things) != 2 or AGG_WORDS.search(q):
        return None
    metric_ids = {m["id"]: m for m in metrics}
    if any(t in metric_ids and metric_ids[t].get("kind", "sum") != "sum" for t in things):
        return None  # a ratio or distinct count has no per-row value to test
    if any(t in metric_ids for t in things):
        outcome, group = sorted(things, key=lambda t: t not in metric_ids)
        if group in metric_ids:
            return None
    else:
        num = [t for t in things if numeric_col(cols[t])]
        if not num:
            return None  # two categories: which one is the outcome is not clear
        # two numbers: the first named is the outcome ('is Y linked to X', 'does Y depend on X')
        outcome, group = things if len(num) == 2 else (num[0], next(t for t in things if t != num[0]))
    g = cols.get(group)
    if not g or g["semantic_type"] in ("identifier", "date", "datetime") or g["role"] == "timestamp":
        return None
    return outcome, group


def parse_intent(question: str, columns: set[str], metrics: list[dict] | None = None, as_of: date | None = None) -> Intent:
    """shortcut: keyword rules for the question shape '<metric> by <column> [last quarter]'; the LLM planner replaces this."""
    q = question.lower().strip()
    metric = find_metric(q, metrics) if metrics is not None else next((k for k, syn in SYNONYMS.items() if any(s in q for s in syn)), None)
    if not metric:
        known = ", ".join(m["name"].lower() for m in metrics or []) or "net sales"
        raise AnalysisError("METRIC_UNDEFINED", "I can't find a defined metric in the question." + (f" Known: {known}." if metrics != [] else ""))
    rest = q
    for p in sorted(next((m.get("say") or [] for m in metrics or [] if m["id"] == metric), SYNONYMS.get(metric, [])), key=len, reverse=True):
        rest = re.sub(rf"\b{re.escape(p)}\b", " ", rest)
    if w := RESHAPE_WORDS.search(rest):  # 'median net sales by region' is not the total: never answer it as one
        raise AnalysisError("NEEDS_CLARIFICATION", f"'{w.group(0)}' asks for something other than the total, which these rules add up. "
                            "Ask for the total by a column, or rephrase.")
    by =re.search(r"\bby\s+(.+?)(?:\s+(?:in|for|during|over|last|this|previous|calendar|q[1-4]|fy\s?\d*)\b|$)", q)
    if not by:
        raise AnalysisError("NEEDS_CLARIFICATION", "Which column should I group by (for example region)?")
    wanted = norm(by.group(1))
    group_by = next((c for c in columns if norm(c) == wanted), None)
    if not group_by:
        raise AnalysisError("COLUMN_NOT_FOUND", f"There is no column called '{by.group(1).strip()}' in this file.")
    q = q[: by.start()] + q[by.end(1):]  # the grouping column's own name ('by month') is not a period
    try:
        period = parse_period(q, as_of or date.today())
    except PeriodError as e:
        raise AnalysisError(e.code, e.message)
    if period == "unsupported":
        raise AnalysisError("NEEDS_CLARIFICATION", "Which period? Supported now: last/this month, last/this quarter, "
                            "'calendar Q1 2026', 'Q1 FY2026-27', last calendar/financial year, or the whole file.")
    return Intent(metric, group_by, period)


def metric_contract(metric_id: str, card: dict) -> dict:
    """Working definition built from the data card's candidate metric (research 15-Phase/03). Not certified."""
    cand = next((m for m in card.get("candidate_metrics", []) if m["id"] == metric_id), None)
    if not cand:
        raise AnalysisError("METRIC_UNDEFINED", "This file has no gross-sales column to build net sales from." if metric_id == "net_sales"
                            else f"'{metric_id}' is not a metric of this file.")
    cols = {c["name"]: c for c in card["columns"]}
    text_cols = [c for c in cand["columns"] if not is_numeric_type(cols[c]["physical_type"])
                 and cand.get("kind", "sum") != "count_distinct" and c not in id_columns(cand)]
    if text_cols:
        raise AnalysisError("COLUMN_NEEDS_PARSING", f"{', '.join(text_cols)} hold numbers as text (e.g. 'Rs. 1,00,000'); confirm how to read them first.")
    time_col = next((c["name"] for c in card["columns"] if c["role"] == "timestamp"), None)
    ast = cand.get("formula_ast") or {"agg": "sum", "expr": {"op": "sub", "args": [{"col": c} for c in cand["columns"]]}}  # cards from before P6
    kind = cand.get("kind", "sum")
    return {
        "id": metric_id, "name": cand["name"], "status": "working", "kind": kind, "additive": kind == "sum",
        "unit": cand.get("unit", "INR"), "format": cand.get("format", "inr"), "time_column": time_col,
        "formula_ast": ast, "definition": cand["formula"], "note": cand.get("note"),
    }


def id_columns(cand: dict) -> list[str]:
    """Columns a metric only counts (distinct), so they need not be numeric."""
    found = []

    def walk(n):
        if isinstance(n, dict):
            if n.get("agg") == "count_distinct":
                found.append(n["expr"]["col"])
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(cand.get("formula_ast"))
    return found


def refuse_forecast(question: str, card: dict, min_months: int | None = None) -> None:
    """Gold 32: no made-up number. With `min_months` (the forecast path), refuse only history too short to test a model on;
    without it (aggregate and change paths), any forecast wording is sent back to the forecast question."""
    if not FORECAST_RE.search(question.lower()):
        return
    t = next((c for c in card["columns"] if c["role"] == "timestamp" and c.get("min") and c.get("max")), None)
    n = None
    if t:
        try:
            n = months_between(date.fromisoformat(str(t["min"])[:10]), date.fromisoformat(str(t["max"])[:10]))
        except ValueError:
            pass
    need = min_months or 36
    if n is not None and n >= need:
        if min_months:
            return
        raise AnalysisError("FORECAST_NOT_SUPPORTED", "Forecasts are for one metric's monthly total; ask e.g. 'forecast net sales for the next 3 months'.")
    span = f" This file covers {n} month{'s' if n != 1 else ''}." if n is not None else " This file has no date column."
    raise AnalysisError("FORECAST_NOT_SUPPORTED", f"A forecast needs at least {need} months of history (24 to fit a seasonal model, 12 to test it "
                        "against the same month last year)." + span + ("" if n is None else " Ask for the history instead, e.g. 'net sales by month' or 'net sales change last month'."
                                                                                        if any(m["id"] == "net_sales" for m in card.get("candidate_metrics", [])) else " Ask for the history instead."))


def build_plan(question: str, card: dict, as_of: date) -> tuple[AnalysisPlan, dict, list[str]]:
    refuse_forecast(question, card)
    columns = {c["name"] for c in card["columns"]}
    intent = parse_intent(question, columns, card.get("candidate_metrics", []), as_of)
    metric = metric_contract(intent.metric, card)
    assumptions = [f"{metric['name']} = {metric['definition']} (working definition, not certified).", *([metric["note"]] if metric.get("note") else [])]
    if not card_metric(question.lower(), card.get("candidate_metrics", [])):
        read = skill_metric(question.lower(), card.get("candidate_metrics", []))
        assumptions.insert(0, f"'{read[1]}' read as {metric['name']}.")
    period = intent.period
    if period:
        if not metric["time_column"]:
            raise AnalysisError("COLUMN_NOT_FOUND", "There is no date column to filter a period.")
        assumptions.append(f"Period: {period.label}, from {period.start} up to (not including) {period.end}.")
    args = AggregateMetricArgs(table_id=card.get("table_id", "t"), metric=intent.metric, group_by=[intent.group_by], period=period)
    plan = AnalysisPlan(
        question=question, needs_clarification=False, clarifying_question=None, risk="low",
        steps=[
            PlanStep(id="s1", tool="aggregate_metric", purpose=f"{metric['name']} by {intent.group_by}", args=args.model_dump()),
            PlanStep(id="s2", tool="create_chart", purpose="Bar chart of the s1 table", args={"from": "s1"}, depends_on=["s1"]),
            PlanStep(id="s3", tool="render_report", purpose="HTML report with bound sentence", args={"from": ["s1", "s2"]}, depends_on=["s2"]),
        ],
    )
    return plan, metric, assumptions


def sql_expr(node: dict, columns: set[str]) -> str:
    if "col" in node:
        if node["col"] not in columns:
            raise AnalysisError("COLUMN_NOT_FOUND", f"Unknown column {node['col']}")
        return '"' + node["col"].replace('"', '""') + '"'
    if node.get("op") == "sub":
        parts = [sql_expr(a, columns) for a in node["args"]]
        return "(" + " - ".join(f"coalesce({p}, 0)" if i else p for i, p in enumerate(parts)) + ")"
    if node.get("op") == "mul":
        return "(" + " * ".join(sql_expr(a, columns) for a in node["args"]) + ")"
    if node.get("agg") == "sum":
        inner = sql_expr(node["expr"], columns)
        if node.get("where_not_null"):  # a weighted mean's denominator counts only rows that have a value
            inner = f"CASE WHEN {sql_expr({'col': node['where_not_null']}, columns)} IS NOT NULL THEN {inner} END"
        return f"sum({inner})"
    if node.get("agg") == "count":
        return "count(*)"
    if node.get("agg") in ("avg", "median", "min", "max"):
        return f"{node['agg']}({sql_expr(node['expr'], columns)})"
    if node.get("agg") == "count_distinct":
        return f"count(DISTINCT {sql_expr(node['expr'], columns)})"
    if node.get("agg") == "div":
        num, den = (sql_expr(a, columns) for a in node["args"])
        return f"({num})::DOUBLE / nullif({den}, 0)"
    raise AnalysisError("METRIC_UNDEFINED", f"Unsupported formula node {node}")


def aggregate_metric(args: AggregateMetricArgs, metric: dict, columns: set[str], open_view) -> dict:
    for g in args.group_by:
        if g not in columns:
            raise AnalysisError("COLUMN_NOT_FOUND", f"Unknown column {g}")
    value = sql_expr(metric["formula_ast"], columns)
    groups = ", ".join('"' + g + '"' for g in args.group_by)
    where, params = "", []
    if args.period:
        where = f'WHERE "{metric["time_column"]}" >= ?::DATE AND "{metric["time_column"]}" < ?::DATE'
        params = [args.period.start, args.period.end]
    order = {"value_desc": "value DESC", "value_asc": "value ASC", "natural": groups}[args.sort]
    sql = f"SELECT {groups}, {value} AS value, count(*) AS row_count FROM t {where} GROUP BY {groups} ORDER BY {order}"
    total_sql = f"SELECT {value} AS value, count(*) FROM t {where}"
    con = duckdb.connect()
    try:
        join = open_view(con)
        rows = con.execute(sql, params).fetchall()
        total, total_rows = con.execute(total_sql, params).fetchone()
    finally:
        con.close()
    if not rows or total is None:
        raise AnalysisError("NO_ROWS_IN_PERIOD", "No rows fall in the selected period.")
    result_rows = [{**dict(zip(args.group_by, r[: len(args.group_by)])), args.metric: None if r[-2] is None else float(r[-2]), "row_count": int(r[-1])}
                   for r in rows]
    group_sum = sum(r[args.metric] or 0 for r in result_rows)
    if metric["additive"]:
        # Independent recompute: grand total without GROUP BY must equal the sum of the groups.
        reconciled = abs(group_sum - float(total)) <= max(1e-9 * abs(float(total)), 0.005)
        if not reconciled:
            raise AnalysisError("RECONCILIATION_FAILED", f"Group total {group_sum} ≠ independent total {total}.")
    else:
        reconciled = None  # distinct counts and ratios do not add up: the overall value is computed over all rows at once
    values = [r[args.metric] or 0 for r in result_rows]
    has_shares = metric["additive"] and float(total) > 0 and min(values) >= 0  # parts of a whole need a whole and no negative part
    return {
        "kind": "result_table",
        "join": join if isinstance(join, dict) and "unmatched" in join else None,
        "columns": [*args.group_by, args.metric, "row_count"],
        "rows": result_rows,
        "metadata": {
            "metric": metric["name"], "metric_id": args.metric, "definition": metric["definition"],
            "unit": metric["unit"], "format": metric["format"], "kind": metric["kind"], "additive": metric["additive"],
            "sum_of_groups": group_sum, "period": args.period.model_dump() if args.period else None,
            "rows_in_scope": int(total_rows), "total": float(total), "reconciled": reconciled, "sql": sql,
            "shares": {str(r[args.group_by[0]]): v / float(total) for r, v in zip(result_rows, values)} if has_shares else None,
            "params": params,
        },
    }
