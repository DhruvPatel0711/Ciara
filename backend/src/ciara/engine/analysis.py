"""Slice S0: question -> fixed plan -> DuckDB result. Deterministic; no LLM in this path."""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb

from .profile import open_table
from ..tools.schemas import AggregateMetricArgs, AnalysisPlan, Period, PlanStep

# Working metric contracts (research 15-Phase/03: local, user-editable, not certified).
METRICS = {
    "net_sales": {
        "name": "Net sales",
        "synonyms": ["net sales", "net revenue", "sales", "revenue"],
        "formula_ast": {"agg": "sum", "expr": {"op": "sub", "args": [
            {"col": "gross_amount_inr"}, {"col": "discount_inr"}, {"col": "return_amount_inr"}]}},
        "definition": "sum(gross_amount_inr − discount_inr − return_amount_inr)",
        "time_column": "invoice_date",
        "unit": "INR",
        "status": "working",
    }
}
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


def parse_intent(question: str, columns: set[str]) -> Intent:
    """shortcut: keyword rules for the S0 question shape '<metric> by <column> [last quarter]'; the LLM planner replaces this."""
    q = question.lower().strip()
    metric = next((k for k, m in METRICS.items() if any(s in q for s in m["synonyms"])), None)
    if not metric:
        raise AnalysisError("METRIC_UNDEFINED", "I can't find a defined metric in the question. Known: net sales.")
    by = re.search(r"\bby\s+([a-z_ ]+?)(?:\s+(?:in|for|during|over|last|this|previous)\b|$)", q)
    if not by:
        raise AnalysisError("NEEDS_CLARIFICATION", "Which column should I group by (for example region)?")
    group_by = by.group(1).strip().replace(" ", "_")
    if group_by not in columns:
        raise AnalysisError("COLUMN_NOT_FOUND", f"There is no column called '{group_by}' in this file.")
    if "last quarter" in q or "previous quarter" in q:
        period = "last_quarter"
    elif not re.search(r"\b(quarter|month|year|week|day|today|yesterday|since|between|ytd|mtd|q[1-4]|fy\d*|\d{4}|"
                       r"jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|"
                       r"july|august|september|october|november|december)\b", q):
        period = "all"
    else:
        raise AnalysisError("NEEDS_CLARIFICATION", "Which period? Supported now: last quarter, or the whole file.")
    return Intent(metric, group_by, period)


def build_plan(question: str, table_id: str, columns: set[str], as_of: date) -> tuple[AnalysisPlan, list[str]]:
    intent = parse_intent(question, columns)
    metric = METRICS[intent.metric]
    missing = [c["col"] for c in metric["formula_ast"]["expr"]["args"] if c["col"] not in columns]
    if metric["time_column"] not in columns:
        missing.append(metric["time_column"])
    if missing:
        raise AnalysisError("COLUMN_NOT_FOUND", f"Net sales needs columns that this file lacks: {', '.join(missing)}.")
    assumptions = [f"{metric['name']} = {metric['definition']} (working definition, not certified)."]
    period = None
    if intent.period_phrase == "last_quarter":
        period = last_completed_quarter(as_of)
        assumptions.append(f"'Last quarter' = last completed calendar quarter before {as_of.isoformat()}: {period.label}.")
    args = AggregateMetricArgs(table_id=table_id, metric=intent.metric, group_by=[intent.group_by], period=period)
    plan = AnalysisPlan(
        question=question, needs_clarification=False, clarifying_question=None, risk="low",
        steps=[
            PlanStep(id="s1", tool="aggregate_metric", purpose=f"{metric['name']} by {intent.group_by}", args=args.model_dump()),
            PlanStep(id="s2", tool="create_chart", purpose="Bar chart of the s1 table", args={"from": "s1"}, depends_on=["s1"]),
            PlanStep(id="s3", tool="render_report", purpose="HTML report with bound sentence", args={"from": ["s1", "s2"]}, depends_on=["s2"]),
        ],
    )
    return plan, assumptions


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


def aggregate_metric(args: AggregateMetricArgs, raw_path: Path, columns: set[str], derived_dir: Path) -> dict:
    metric = METRICS[args.metric]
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
        open_table(con, raw_path, "csv", derived_dir, check_rows=False)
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
        "columns": [*args.group_by, args.metric, "row_count"],
        "rows": result_rows,
        "metadata": {
            "metric": metric["name"], "metric_id": args.metric, "definition": metric["definition"],
            "unit": metric["unit"], "period": args.period.model_dump() if args.period else None,
            "rows_in_scope": int(total_rows), "total": float(total), "reconciled": reconciled, "sql": sql,
            "params": params,
        },
    }
