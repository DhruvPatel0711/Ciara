"""Slice S0: question -> fixed plan -> DuckDB result. Deterministic; no LLM in this path."""

import re
from dataclasses import dataclass
from datetime import date
import duckdb

from ..tools.schemas import AggregateMetricArgs, AnalysisPlan, Period, PlanStep

SYNONYMS = {"net_sales": ["net sales", "net revenue", "sales", "revenue"]}
NUMERIC = ("INT", "DOUBLE", "FLOAT", "DECIMAL", "REAL", "NUMERIC")
QUARTER_MONTHS = {1: "Jan–Mar", 2: "Apr–Jun", 3: "Jul–Sep", 4: "Oct–Dec"}


class AnalysisError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class Intent:
    metric: str
    group_by: str
    period_phrase: str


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


def parse_intent(question: str, columns: set[str]) -> Intent:
    """shortcut: keyword rules for the question shape '<metric> by <column> [last quarter]'; the LLM planner replaces this."""
    q = question.lower().strip()
    metric = next((k for k, syn in SYNONYMS.items() if any(s in q for s in syn)), None)
    if not metric:
        raise AnalysisError("METRIC_UNDEFINED", "I can't find a defined metric in the question. Known: net sales.")
    by = re.search(r"\bby\s+(.+?)(?:\s+(?:in|for|during|over|last|this|previous)\b|$)", q)
    if not by:
        raise AnalysisError("NEEDS_CLARIFICATION", "Which column should I group by (for example region)?")
    wanted = norm(by.group(1))
    group_by = next((c for c in columns if norm(c) == wanted), None)
    if not group_by:
        raise AnalysisError("COLUMN_NOT_FOUND", f"There is no column called '{by.group(1).strip()}' in this file.")
    if "last quarter" in q or "previous quarter" in q:
        period = "last_quarter"
    elif not re.search(r"\b(quarter|month|year|week|day|today|yesterday|since|between|ytd|mtd|q[1-4]|fy\d*|\d{4}|"
                       r"jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|"
                       r"july|august|september|october|november|december)\b", q):
        period = "all"
    else:
        raise AnalysisError("NEEDS_CLARIFICATION", "Which period? Supported now: last quarter, or the whole file.")
    return Intent(metric, group_by, period)


def metric_contract(metric_id: str, card: dict) -> dict:
    """Working definition built from the data card's candidate metric (research 15-Phase/03). Not certified."""
    cand = next((m for m in card.get("candidate_metrics", []) if m["id"] == metric_id), None)
    if cand and metric_id != "net_sales" and not metric_id.startswith("sum_"):
        raise AnalysisError("METRIC_UNDEFINED", f"'{cand['name']}' is a ratio or count across rows, not a per-row value; ask for it as a table (e.g. '{cand['name'].lower()} by channel').")
    if not cand:
        raise AnalysisError("METRIC_UNDEFINED", "This file has no gross-sales column to build net sales from.")
    cols = {c["name"]: c for c in card["columns"]}
    text_cols = [c for c in cand["columns"] if not any(t in cols[c]["physical_type"].upper() for t in NUMERIC)]
    if text_cols:
        raise AnalysisError("COLUMN_NEEDS_PARSING", f"{', '.join(text_cols)} hold numbers as text (e.g. 'Rs. 1,00,000'); confirm how to read them first.")
    time_col = next((c["name"] for c in card["columns"] if c["role"] == "timestamp"), None)
    gross, *less = cand["columns"]
    return {
        "id": metric_id, "name": cand["name"], "status": "working", "unit": "INR", "time_column": time_col,
        "formula_ast": {"agg": "sum", "expr": {"op": "sub", "args": [{"col": c} for c in cand["columns"]]}},
        "definition": f"sum({' − '.join([gross, *less])})",
    }


def build_plan(question: str, card: dict, as_of: date) -> tuple[AnalysisPlan, dict, list[str]]:
    columns = {c["name"] for c in card["columns"]}
    intent = parse_intent(question, columns)
    metric = metric_contract(intent.metric, card)
    assumptions = [f"{metric['name']} = {metric['definition']} (working definition, not certified)."]
    period = None
    if intent.period_phrase == "last_quarter":
        if not metric["time_column"]:
            raise AnalysisError("COLUMN_NOT_FOUND", "There is no date column to find last quarter.")
        period = last_completed_quarter(as_of)
        assumptions.append(f"'Last quarter' = last completed calendar quarter before {as_of.isoformat()}: {period.label}.")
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
    if node.get("agg") == "sum":
        return f"sum({sql_expr(node['expr'], columns)})"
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
    if not rows:
        raise AnalysisError("NO_ROWS_IN_PERIOD", "No rows fall in the selected period.")
    result_rows = [{**dict(zip(args.group_by, r[: len(args.group_by)])), args.metric: float(r[-2]), "row_count": int(r[-1])} for r in rows]
    group_sum = sum(r[args.metric] for r in result_rows)
    # Independent recompute: grand total without GROUP BY must equal the sum of the groups.
    reconciled = abs(group_sum - float(total)) <= max(1e-9 * abs(float(total)), 0.005)
    if not reconciled:
        raise AnalysisError("RECONCILIATION_FAILED", f"Group total {group_sum} ≠ independent total {total}.")
    return {
        "kind": "result_table",
        "join": join if isinstance(join, dict) and "unmatched" in join else None,
        "columns": [*args.group_by, args.metric, "row_count"],
        "rows": result_rows,
        "metadata": {
            "metric": metric["name"], "metric_id": args.metric, "definition": metric["definition"],
            "unit": metric["unit"], "period": args.period.model_dump() if args.period else None,
            "rows_in_scope": int(total_rows), "total": float(total), "reconciled": reconciled, "sql": sql,
            "params": params,
        },
    }
