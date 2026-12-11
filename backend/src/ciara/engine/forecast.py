"""A2: monthly forecast of one sum metric. STL shows the seasonal pattern; ETS and seasonal ARIMA are each backtested
on the last 12 months against seasonal-naive (same month last year), and a model is shown only if it beats it.
Otherwise the baseline itself is shown, labelled as untested. Deterministic: no LLM in this path."""

import re
import warnings
from datetime import date, timedelta

import duckdb
import numpy as np

from .analysis import AnalysisError, find_metric, metric_contract, refuse_forecast, sql_expr
from .periods import FORECAST_RE

MIN_MONTHS = 36  # 24 to fit two seasons, 12 held out to test
HOLDOUT = 12
MAX_HORIZON = 12
MODEL_NAMES = {"ets": "exponential smoothing (damped trend, monthly seasonality)", "arima": "seasonal ARIMA (airline model)",
               "seasonal_naive": "same month last year"}


def is_forecast(question: str) -> bool:
    return bool(FORECAST_RE.search(question.lower()))


def horizon_of(question: str) -> int:
    q = question.lower()
    if m := re.search(r"\bnext (\d+) months?\b", q):
        return int(m.group(1))
    return {"month": 1, "quarter": 3, "year": 12}.get(m.group(1), 3) if (m := re.search(r"\bnext (month|quarter|year)\b", q)) else 3


def build_forecast(question: str, card: dict, as_of: date | None) -> dict:
    refuse_forecast(question, card, MIN_MONTHS)  # history length first: gold 32 states it whatever else the question says
    q = question.lower()
    if re.search(r"\bby\s+\w", q):
        raise AnalysisError("FORECAST_NOT_SUPPORTED", "Forecasts are for the monthly total for now; ask without 'by …', "
                            "e.g. 'forecast net sales for the next 3 months'.")
    metric_id = find_metric(q, card.get("candidate_metrics", []))
    if not metric_id:
        raise AnalysisError("METRIC_UNDEFINED", "Which metric should I forecast (for example net sales)?")
    metric = metric_contract(metric_id, card)
    if metric["kind"] != "sum":  # a summed horizon of a ratio or distinct count means nothing
        raise AnalysisError("FORECAST_NOT_SUPPORTED", f"Only metrics that add up over months can be forecast; {metric['name']} does not.")
    if not metric["time_column"]:
        raise AnalysisError("COLUMN_NOT_FOUND", "There is no date column to build a monthly series.")
    h = horizon_of(q)
    if not 1 <= h <= MAX_HORIZON:
        raise AnalysisError("NEEDS_CLARIFICATION", f"Forecasts go up to {MAX_HORIZON} months ahead; ask for fewer months.")
    return {"metric": metric, "horizon": h, "as_of": as_of}


def month_add(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, 1)


def monthly_series(spec: dict, columns: set[str], open_view) -> dict:
    """Complete calendar months only: a partial first or last month would read as a dip. A month with no rows is refused,
    never filled with zero."""
    metric = spec["metric"]
    t = '"' + metric["time_column"].replace('"', '""') + '"'
    sql = (f"SELECT date_trunc('month', {t})::DATE AS month, {sql_expr(metric['formula_ast'], columns)} AS value, count(*) AS row_count "
           f"FROM t WHERE {t} IS NOT NULL GROUP BY 1 ORDER BY 1")
    con = duckdb.connect()
    try:
        open_view(con)
        lo, hi = con.execute(f"SELECT min({t})::DATE, max({t})::DATE FROM t").fetchone()
        rows = con.execute(sql).fetchall()
    finally:
        con.close()
    if lo is None:
        raise AnalysisError("NO_ROWS_IN_PERIOD", "The date column is empty.")
    end = min(hi, spec["as_of"]) if spec.get("as_of") else hi
    cutoff = month_add(end + timedelta(days=1), 0)  # first day of the month that is not complete (or not started) at `end`
    start = lo if lo.day == 1 else month_add(lo, 1)
    kept = [(m, float(v or 0), int(n)) for m, v, n in rows if start <= m < cutoff]
    want = []
    d = start
    while d < cutoff:
        want.append(d)
        d = month_add(d, 1)
    missing = sorted(set(want) - {m for m, _, _ in kept})
    if missing:
        raise AnalysisError("FORECAST_NOT_SUPPORTED", f"{len(missing)} month(s) have no rows (first: {missing[0]:%b %Y}); "
                            "a forecast needs every month in the history.")
    if len(kept) < MIN_MONTHS:
        raise AnalysisError("FORECAST_NOT_SUPPORTED", f"This file has {len(kept)} complete months; a forecast needs at least {MIN_MONTHS} "
                            "(24 to fit, 12 to test against the same month last year).")
    return {"months": [m for m, _, _ in kept], "values": [v for _, v, _ in kept], "row_counts": [n for _, _, n in kept],
            "sql": sql, "data_range": [str(lo), str(hi)]}


def seasonal_naive(y: np.ndarray, h: int) -> np.ndarray:
    return np.array([y[len(y) - 12 + i % 12] for i in range(h)])


def fit_ets(y: np.ndarray, h: int):
    """Holt-Winters (damped additive trend, additive seasonality). Its 95% range comes from 1,000 simulated paths with a
    fixed seed, so a re-run gives the same numbers. (statsmodels' ETSModel fitted these short series much worse.)"""
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    res = ExponentialSmoothing(y, trend="add", damped_trend=True, seasonal="add", seasonal_periods=12, initialization_method="estimated").fit()
    paths = np.asarray(res.simulate(h, repetitions=1000, error="add", random_state=0)).reshape(h, -1)
    return np.asarray(res.forecast(h)), np.percentile(paths, 2.5, axis=1), np.percentile(paths, 97.5, axis=1)


def fit_arima(y: np.ndarray, h: int):
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    res = SARIMAX(y, order=(0, 1, 1), seasonal_order=(0, 1, 1, 12)).fit(disp=False)
    f = res.get_forecast(h)
    ci = np.asarray(f.conf_int(alpha=0.05))
    return np.asarray(f.predicted_mean), ci[:, 0], ci[:, 1]


MODELS = {"ets": fit_ets, "arima": fit_arima}


def select(mae: dict[str, float], mae_naive: float) -> str | None:
    """The model with the smallest backtest error, only if it is strictly below the seasonal-naive error."""
    if not mae:
        return None
    best = min(mae, key=mae.get)
    return best if mae[best] < mae_naive else None


def forecast_series(values: list[float], horizon: int) -> dict:
    from statsmodels.tsa.seasonal import STL
    y = np.asarray(values, dtype=float)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # convergence chatter; a fit that fails is dropped below, and the backtest judges the rest
        stl = STL(y, period=12, robust=True).fit()
        detrended = stl.seasonal + stl.resid
        strength = max(0.0, 1 - float(np.var(stl.resid) / np.var(detrended))) if np.var(detrended) > 0 else 0.0
        train, test = y[:-HOLDOUT], y[-HOLDOUT:]
        mae_naive = float(np.mean(np.abs(seasonal_naive(train, HOLDOUT) - test)))
        mae = {}
        for name, fit in MODELS.items():
            try:
                mean = fit(train, HOLDOUT)[0]
                if np.all(np.isfinite(mean)):
                    mae[name] = float(np.mean(np.abs(mean - test)))
            except Exception:  # a model that cannot be fitted to this series is not a candidate
                continue
        chosen = select(mae, mae_naive)
        if chosen:
            mean, lo, hi = MODELS[chosen](y, horizon)
            fc, lo, hi = [float(v) for v in mean], [float(v) for v in lo], [float(v) for v in hi]
        else:
            fc, lo, hi = [float(v) for v in seasonal_naive(y, horizon)], [None] * horizon, [None] * horizon
    return {"model": chosen or "seasonal_naive", "mae": mae, "mae_naive": mae_naive, "forecast": fc, "lo": lo, "hi": hi,
            "seasonal": [float(v) for v in stl.seasonal], "strength": strength}


def forecast_result(spec: dict, series: dict, fc: dict) -> dict:
    metric, mid = spec["metric"], spec["metric"]["id"]
    rows = [{"month": f"{m:%b %Y}", "kind": "actual", mid: v, "lo": None, "hi": None, "seasonal": s, "row_count": n}
            for m, v, s, n in zip(series["months"], series["values"], fc["seasonal"], series["row_counts"])]
    first = month_add(series["months"][-1], 1)
    rows += [{"month": f"{month_add(first, i):%b %Y}", "kind": "forecast", mid: v, "lo": lo, "hi": hi, "seasonal": None, "row_count": None}
             for i, (v, lo, hi) in enumerate(zip(fc["forecast"], fc["lo"], fc["hi"]))]
    by_month = {}
    for m, s in zip(series["months"], fc["seasonal"]):
        by_month.setdefault(m.month, []).append(s)
    peak = max(by_month, key=lambda k: np.mean(by_month[k]))
    return {
        "kind": "result_table", "columns": ["month", mid, "kind", "lo", "hi", "seasonal", "row_count"], "rows": rows, "warnings": [],
        "metadata": {"metric": metric["name"], "metric_id": mid, "definition": metric["definition"], "unit": metric["unit"],
                     "format": metric["format"], "kind": metric["kind"], "additive": True, "period": None, "sql": series["sql"],
                     "data_range": series["data_range"], "rows_in_scope": sum(series["row_counts"]), "reconciled": None,
                     "total": sum(fc["forecast"]), "model": fc["model"], "model_name": MODEL_NAMES[fc["model"]], "mae": fc["mae"],
                     "mae_naive": fc["mae_naive"], "holdout_months": HOLDOUT, "history_months": len(series["months"]),
                     "seasonal_strength": fc["strength"], "peak_month": date(2000, peak, 1).strftime("%B")},
    }


def forecast_claim(result: dict) -> tuple[dict, dict]:
    meta = result["metadata"]
    fut = [r for r in result["rows"] if r["kind"] == "forecast"]
    shown = meta["model"] != "seasonal_naive"
    best = min(meta["mae"].values()) if meta["mae"] else None
    d = {"metric": meta["metric"], "first": fut[0]["month"], "last": fut[-1]["month"], "total": meta["total"], "model": meta["model_name"],
         "holdout": meta["holdout_months"], "mae": meta["mae"].get(meta["model"], best), "mae_naive": meta["mae_naive"], "conf": 0.95,
         "first_lo": fut[0]["lo"], "first_hi": fut[0]["hi"]}
    d["mae_gap"] = None if d["mae"] is None else d["mae"] - d["mae_naive"]
    style = meta["format"]
    b = lambda t, f: {"token": t, "pointer": f"/derived/{t}", "format": f}  # noqa: E731
    span = "{{first}}" if len(fut) == 1 else "{{first}} to {{last}}"
    binds = [b("metric", "text"), b("first", "text"), b("last", "text"), b("total", style), b("holdout", "text")]
    if shown:
        text = (f"{{{{metric}}}} for {span} is forecast at {{{{total}}}} by {{{{model}}}}. On the last {{{{holdout}}}} months of history it missed "
                "by {{mae}} a month on average, against {{mae_naive}} for the same month last year. "
                "For {{first}} the {{conf}} range is {{first_lo}} to {{first_hi}}.")
        binds += [b("model", "text"), b("mae", style), b("mae_naive", style), b("conf", "pct0"), b("first_lo", style), b("first_hi", style)]
        asserts = [{"op": "lt", "a": "/derived/mae_gap", "b": 0}]
    elif best is not None:
        text = ("No model beat the same month last year on the last {{holdout}} months of history (best average miss {{mae}} a month, "
                f"against {{{{mae_naive}}}}), so this shows that baseline, not a tested forecast: {{{{metric}}}} for {span} would be "
                "{{total}} if each month repeats last year.")
        binds += [b("mae", style), b("mae_naive", style)]
        asserts = [{"op": "gt", "a": "/derived/mae_gap", "b": -1e-9}]
    else:
        text = (f"Neither model could be fitted, so this shows the same month last year, not a tested forecast: {{{{metric}}}} for {span} "
                "would be {{total}} if each month repeats last year.")
        asserts = []
    binds = [x for x in binds if "{{" + x["token"] + "}}" in text]
    return {"text_template": text, "bindings": binds, "assertions": asserts, "allowed_interpretation": "forecast"}, d
