"""Period-over-period change (gold 35), checked against the same period last year (gold 7) and made like-for-like when
the current period is not complete (gold 23). The engine computes every value and percent; the sentence only binds them."""

import re
from datetime import date, timedelta
from statistics import mean, stdev

import duckdb

from .analysis import AnalysisError, find_metric, metric_contract, refuse_forecast, sql_expr
from .periods import CHANGE_RE, PeriodError, kind_of, parse_period, shift, window

USUAL_MOST, USUAL_FEWEST = 8, 4  # periods before this one that say what is normal


def is_change(question: str) -> bool:
    return bool(CHANGE_RE.search(question.lower()))


def build_change(question: str, card: dict, as_of: date) -> dict:
    refuse_forecast(question, card)
    q = question.lower()
    metric_id = find_metric(q, card.get("candidate_metrics", []))
    if not metric_id:
        raise AnalysisError("METRIC_UNDEFINED", "Which metric should I compare across periods (for example net sales)?")
    if re.search(r"\bby\s+\w", q):
        raise AnalysisError("NEEDS_CLARIFICATION", "Period change is shown for the total for now; ask without 'by …', "
                            "or ask '<metric> by <column> last month' for a breakdown.")
    try:
        period = parse_period(q, as_of)
    except PeriodError as e:
        raise AnalysisError(e.code, e.message)
    if period is None or period == "unsupported":
        raise AnalysisError("NEEDS_CLARIFICATION", "Which period should I compare? For example 'last month' or 'this quarter'.")
    metric = metric_contract(metric_id, card)
    if not metric["time_column"]:
        raise AnalysisError("COLUMN_NOT_FOUND", "There is no date column to compare periods.")
    months = {"month": 1, "quarter": 3, "year": 12}[kind_of(period)]
    return {"metric": metric, "current": period, "previous": shift(period, -months), "last_year": shift(period, -12), "as_of": as_of}


def compute_change(spec: dict, columns: set[str], open_view) -> dict:
    metric, cur, prev, ly = spec["metric"], spec["current"], spec["previous"], spec["last_year"]
    time_col = '"' + metric["time_column"].replace('"', '""') + '"'
    value = sql_expr(metric["formula_ast"], columns)
    con = duckdb.connect()
    try:
        open_view(con)
        lo, hi = con.execute(f"SELECT min({time_col})::DATE, max({time_col})::DATE FROM t").fetchone()
        if lo is None:
            raise AnalysisError("NO_ROWS_IN_PERIOD", "The date column is empty.")
        cur_start, cur_end = date.fromisoformat(cur.start), date.fromisoformat(cur.end)
        effective_end = min(cur_end, hi + timedelta(days=1), spec["as_of"] + timedelta(days=1))
        warnings, days = [], None
        if effective_end <= cur_start:
            raise AnalysisError("NO_ROWS_IN_PERIOD", f"No rows fall in {cur.label}; the data ends on {hi}.")
        if effective_end < cur_end:  # gold 23: a partial period is compared with the same first days of the others
            days = (effective_end - cur_start).days
            warnings.append({"code": "PERIOD_INCOMPLETE", "message": f"{cur.label} is not complete (data to {effective_end - timedelta(days=1)}); "
                             f"every period is compared on its first {days} days only."})
        windows = {"current": window(cur, days), "previous": window(prev, days), "last_year": window(ly, days)}
        if lo > date.fromisoformat(ly.start):  # gold 7: no same-period baseline means the change may be seasonal
            del windows["last_year"]
            warnings.append({"code": "NO_SEASONAL_BASELINE", "message": f"There is no data for {ly.label}, so the change against "
                             f"{prev.label} may be seasonal."})
        if lo > date.fromisoformat(prev.start):
            raise AnalysisError("NO_ROWS_IN_PERIOD", f"The data starts on {lo}, after {prev.label} began, so there is nothing to compare with.")
        sql = f"SELECT {value} AS value, count(*) AS row_count FROM t WHERE {time_col} >= ?::DATE AND {time_col} < ?::DATE"
        rows = []
        for key, w in windows.items():
            v, n = con.execute(sql, [w.start, w.end]).fetchone()
            rows.append({"period": w.label, "key": key, "start": w.start, "end": w.end, metric["id"]: None if v is None else float(v), "row_count": int(n)})
        months, past = {"month": 1, "quarter": 3, "year": 12}[kind_of(cur)], []
        for k in range(1, USUAL_MOST + 1):  # the same number of days of each, like the periods above
            w = window(shift(cur, -k * months), days)
            if date.fromisoformat(w.start) < lo:
                break
            past.append(con.execute(sql, [w.start, w.end]).fetchone()[0])
    finally:
        con.close()
    by = {r["key"]: r[metric["id"]] for r in rows}
    if by["current"] is None:
        raise AnalysisError("NO_ROWS_IN_PERIOD", f"No rows fall in {cur.label}.")
    pct = {k: (by["current"] - by[k]) / abs(by[k]) if by.get(k) else None for k in ("previous", "last_year")}
    return {
        "kind": "result_table", "columns": ["period", metric["id"], "row_count"], "rows": rows, "warnings": warnings,
        "metadata": {"metric": metric["name"], "metric_id": metric["id"], "definition": metric["definition"], "unit": metric["unit"],
                     "format": metric["format"], "kind": metric["kind"], "additive": False, "period": windows["current"].model_dump(),
                     "pct_change": pct, "usual": usual_range([float(v) for v in past if v is not None], by["current"]), "sql": sql, "data_range": [str(lo), str(hi)], "reconciled": None,
                     "rows_in_scope": sum(r["row_count"] for r in rows), "total": by["current"]},
    }


def usual_range(past: list[float], current: float) -> dict | None:
    """Mean of the periods before, plus and minus 2 standard deviations. None with too few of them, or when they never vary."""
    if len(past) < USUAL_FEWEST or not (sd := stdev(past)):
        return None
    low, high = mean(past) - 2 * sd, mean(past) + 2 * sd
    if min(past) >= 0:
        low = max(low, 0.0)
    return {"low": low, "high": high, "n": len(past), "margin": min(current - low, high - current)}


def change_claim(result: dict) -> tuple[dict, dict]:
    """Same period last year leads when it exists, so a seasonal swing is not called a change (gold 7)."""
    meta, rows = result["metadata"], {r["key"]: r for r in result["rows"]}
    mid, style = meta["metric_id"], meta["format"]
    d = {"metric": meta["metric"], "cur_label": rows["current"]["period"], "cur": rows["current"][mid]}
    binds = [{"token": t, "pointer": f"/derived/{t}", "format": f} for t, f in (("metric", "text"), ("cur_label", "text"), ("cur", style))]
    text, asserts = "{{metric}} in {{cur_label}} was {{cur}}", []
    leads = {"last_year": ", {{dir_last_year}} {{pct_last_year}} on {{last_year_label}} ({{last_year}}), the same period last year.",
             "previous": " Against {{previous_label}} ({{previous}}) it was {{dir_previous}} {{pct_previous}}."}
    have = [k for k in ("last_year", "previous") if k in rows and meta["pct_change"].get(k) is not None]
    if not have:
        raise AnalysisError("NO_ROWS_IN_PERIOD", "There is no earlier period with a value to compare with.")
    if "last_year" not in have:
        text += "."
    for key in have:
        p = meta["pct_change"][key]
        d.update({f"{key}_label": rows[key]["period"], key: rows[key][mid], f"pct_{key}": abs(p), f"pct_{key}_signed": p,
                  f"dir_{key}": "up" if p > 0 else "down" if p < 0 else "unchanged at"})
        binds += [{"token": f"{key}_label", "pointer": f"/derived/{key}_label", "format": "text"},
                  {"token": key, "pointer": f"/derived/{key}", "format": style},
                  {"token": f"pct_{key}", "pointer": f"/derived/pct_{key}", "format": "pct"},
                  {"token": f"dir_{key}", "pointer": f"/derived/dir_{key}", "format": "text"}]
        if p:  # 'up' / 'down' are comparatives: the validator re-checks the sign
            asserts.append({"op": "gt" if p > 0 else "lt", "a": f"/derived/pct_{key}_signed", "b": 0})
        text += leads[key]
    if "last_year" not in have:
        text += " There is no same period last year to check for seasonality."
    if usual := meta.get("usual"):
        inside = usual["margin"] >= 0
        d.update(usual_low=usual["low"], usual_high=usual["high"], usual_n=usual["n"], usual_margin=usual["margin"])
        text += (" That is inside" if inside else " That is outside") + " its usual range of {{usual_low}} to {{usual_high}}, read from the {{usual_n}} periods before it."
        binds += [{"token": t, "pointer": f"/derived/{t}", "format": f} for t, f in (("usual_low", style), ("usual_high", style), ("usual_n", "num"))]
        asserts.append({"op": "gt", "a": "/derived/usual_margin", "b": -1e-9} if inside else {"op": "lt", "a": "/derived/usual_margin", "b": 0})
    return {"text_template": text, "bindings": binds, "assertions": asserts, "allowed_interpretation": "descriptive"}, d
