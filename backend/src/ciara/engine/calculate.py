"""X4a: one checked calculation for any file. Count, add up, average, rank or split by a column, or follow time, with filters.
The arguments are typed (CalculateArgs); this module checks them against the data card and writes the SQL itself.
The result has the same shape as aggregate_metric's, so charts, tiles and reports read it unchanged."""

from datetime import date, timedelta
from math import isfinite

import duckdb

from ..tools.schemas import CalcFilter, CalculateArgs, Period
from .analysis import AnalysisError, metric_contract, numeric_col, sql_expr
from .evidence import indian_group
from .periods import PeriodError, add_months, parse_period
from .pii import is_personal
from .profile import qi
from .semantics import ends_in_id, is_code, is_numeric_type, pct_style

NAMES = {"sum": "Total", "avg": "Average", "median": "Median", "min": "Lowest", "max": "Highest", "count_distinct": "Distinct"}
COMPARE = {"gt": (">", "over"), "ge": (">=", "at least"), "lt": ("<", "under"), "le": ("<=", "at most")}
GRAIN_DAYS = {"day": 1, "week": 7, "month": 30, "quarter": 91, "year": 365}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MAX_BUCKETS = 400
EMPTY = "(empty)"


def label_of(name: str) -> str:
    return name.replace("_", " ")


def no_personal(col: dict | None, name: str, use: str) -> None:
    if col and is_personal(col):
        raise AnalysisError("PII_GROUP_BLOCKED", f"'{name}' holds personal data, so it is not {use}. Counting how many there are is fine.")


def measure_of(args: CalculateArgs, card: dict) -> dict:
    """The card's own metric, or a plain measure over one column, as a contract with its formula AST."""
    if args.metric:
        return metric_contract(args.metric, card)
    how = args.how
    if how == "count":
        return {"id": "rows", "name": "Rows", "kind": "count", "additive": True, "unit": None, "format": "num",
                "formula_ast": {"agg": "count"}, "definition": "count of rows"}
    c = next((c for c in card["columns"] if c["name"] == args.column), None)
    if not c:
        raise AnalysisError("COLUMN_NOT_FOUND", f"There is no column called '{args.column}' in this file.")
    out = {"id": f"{how}_{args.column}", "name": f"{NAMES[how]} {label_of(args.column)}", "kind": how, "additive": how == "sum",
           "unit": None, "format": "num", "formula_ast": {"agg": how, "expr": {"col": args.column}},
           "definition": f"{'count(distinct ' if how == 'count_distinct' else how + '('}{args.column})"}
    if how == "count_distinct":
        return out
    no_personal(c, args.column, "calculated with")
    text_number = (c.get("parse") or {}).get("kind") == "number"
    code = (is_code(args.column) or ends_in_id(args.column)) and c["semantic_type"] != "currency"  # checked by name too: an older card may call an id a quantity
    if code or not (numeric_col(c) or text_number):
        raise AnalysisError("NOT_A_QUANTITY", f"'{args.column}' is not an amount, so it has no {NAMES[how].lower()}. Count it or group by it instead.")
    if text_number:
        raise AnalysisError("COLUMN_NEEDS_PARSING", f"'{args.column}' holds numbers as text; convert it first.")
    if how == "sum" and c.get("additive", "additive") != "additive":
        raise AnalysisError("SUM_NOT_MEANINGFUL", f"Adding up '{args.column}' does not give a meaningful total (a price, rate or balance). Ask for its average.")
    style = pct_style(c) if c["semantic_type"] == "percentage" else "inr" if c.get("unit") == "INR" else "num"
    return {**out, "unit": c.get("unit"), "format": style}


def time_column_of(args: CalculateArgs, card: dict) -> str:
    times = [c for c in card["columns"] if c["role"] == "timestamp" and args.time_column in (None, c["name"])]
    if not times:
        raise AnalysisError("COLUMN_NOT_FOUND", f"'{args.time_column}' is not a date column of this file." if args.time_column
                            else "This file has no date column, so it cannot be followed over time.")
    ready_date(times[0])
    return times[0]["name"]


def ready_date(c: dict) -> None:
    if any(w["code"] == "DATE_AMBIGUOUS" for w in c.get("warnings", [])):
        raise AnalysisError("DATE_AMBIGUOUS", f"'{c['name']}' could be dd/mm or mm/dd; confirm the format first.")
    if not c["physical_type"].upper().startswith(("DATE", "TIMESTAMP")):
        raise AnalysisError("COLUMN_NEEDS_PARSING", f"'{c['name']}' holds dates as text; convert it first.")


def filter_sql(f: CalcFilter, card: dict, columns: set[str]) -> tuple[str, list, str]:
    """(condition, parameters, the condition in words). Values are always bound parameters, never part of the SQL."""
    if f.column not in columns:
        raise AnalysisError("COLUMN_NOT_FOUND", f"There is no column called '{f.column}' in this file.")
    c = next((c for c in card["columns"] if c["name"] == f.column), None)  # None: a column joined from a related file, always text
    no_personal(c, f.column, "used to pick rows")
    q, name = qi(f.column), label_of(f.column)
    if f.op in ("empty", "not_empty"):
        cond = f"({q} IS NULL OR trim({q}::VARCHAR) = '')"
        return (cond, [], f"{name} is empty") if f.op == "empty" else (f"NOT {cond}", [], f"{name} is filled in")
    kind = "text"
    if c and is_numeric_type(c["physical_type"]):
        kind = "number"
    elif c and c["semantic_type"] in ("date", "datetime"):
        ready_date(c)
        kind = "date"
    try:
        values = [float(v) if kind == "number" else date.fromisoformat(str(v)).isoformat() if kind == "date" else str(v) for v in f.values]
    except ValueError:
        raise AnalysisError("FILTER_INVALID", f"'{f.column}' holds {kind}s; '{f.values[0]}' is not one" + (" (use YYYY-MM-DD)." if kind == "date" else "."))
    left, mark = {"number": (q, "?"), "date": (f"{q}::DATE", "?::DATE"), "text": (f"lower(trim({q}::VARCHAR))", "lower(trim(?))")}[kind]
    if f.op in COMPARE:
        if kind == "text":
            raise AnalysisError("FILTER_INVALID", f"'{f.column}' holds text, so it has no {COMPARE[f.op][1]}. Pick its values instead.")
        return f"{left} {COMPARE[f.op][0]} {mark}", values, f"{name} is {COMPARE[f.op][1]} {f.values[0]}"
    cond = f"coalesce({left} IN ({', '.join([mark] * len(values))}), false)"  # an empty cell is 'not SP', so is_not keeps it
    words = " or ".join(str(v) for v in f.values[:3]) + (f" or {len(values) - 3} more" if len(values) > 3 else "")
    return (cond, values, f"{name} is {words}") if f.op == "is" else (f"NOT {cond}", values, f"{name} is not {words}")


def next_bucket(d: date, grain: str) -> date:
    return d + timedelta(days=GRAIN_DAYS[grain]) if grain in ("day", "week") else add_months(d, {"month": 1, "quarter": 3, "year": 12}[grain])


def bucket_label(d: date, grain: str) -> str:
    if grain == "year":
        return str(d.year)
    if grain == "quarter":  # months, not 'Q1': that could also be a financial-year quarter
        return f"{d:%b}–{add_months(d, 2):%b} {d.year}"
    return f"{d:%b %Y}" if grain == "month" else d.isoformat()


def unused(label: str, fallback: str, taken: set) -> str:
    return fallback if label in taken else label


def calculate(args: CalculateArgs, card: dict, columns: set[str], open_view, as_of: date) -> dict:
    """`columns` are the file's own plus the one a related file adds; `open_view(con)` creates view t."""
    cards = {c["name"]: c for c in card["columns"]}
    m = measure_of(args, card)
    value = sql_expr(m["formula_ast"], set(cards))
    notes, conds, params, words = [m["note"]] if m.get("note") else [], [], [], []
    tcol = time_column_of(args, card) if args.grain or args.period else None
    if tcol and not args.time_column and sum(c["role"] == "timestamp" for c in card["columns"]) > 1:
        notes.append(f"This file has more than one date column; '{tcol}' is used.")
    period: Period | None = None
    if args.period:
        try:
            period = parse_period(args.period.lower(), as_of)
        except PeriodError as e:
            raise AnalysisError(e.code, e.message)
        if not isinstance(period, Period):
            raise AnalysisError("NEEDS_CLARIFICATION", f"'{args.period}' is not a period Ciara can read yet. Use last/this month or quarter, or filter the date column.")
        conds.append(f"{qi(tcol)} >= ?::DATE AND {qi(tcol)} < ?::DATE")
        params += [period.start, period.end]
    for f in args.filters:
        cond, vals, text = filter_sql(f, card, columns)
        conds.append(f"({cond})")
        params += vals
        words.append(text)
    if args.group_by and args.group_by not in columns:
        raise AnalysisError("COLUMN_NOT_FOUND", f"There is no column called '{args.group_by}' in this file.")
    no_personal(cards.get(args.group_by), args.group_by or "", "used to split results (each group would name a person)")

    con = duckdb.connect()
    try:
        join = open_view(con)
        scope = f"WHERE {' AND '.join(conds)}" if conds else ""
        if args.grain:
            undated = con.execute(f"SELECT count(*) FROM t {scope}{' AND' if conds else 'WHERE'} {qi(tcol)} IS NULL", params).fetchone()[0]
            if undated:
                notes.append(f"{indian_group(undated)} row(s) have no {label_of(tcol)} and are left out.")
            conds.append(f"{qi(tcol)} IS NOT NULL")
            scope = f"WHERE {' AND '.join(conds)}"
        filled = f"count({qi(args.column)})" if args.how in ("sum", "avg", "median", "min", "max") else "count(*)"
        total, total_rows, with_value = con.execute(f"SELECT {value}, count(*), {filled} FROM t {scope}", params).fetchone()
        if not total_rows:
            raise AnalysisError("NO_ROWS_IN_PERIOD", "No rows match" + (f" {period.label}" if period else "") + (f" where {' and '.join(words)}" if words else "") + ".")
        if total is None or not isfinite(total):  # a file may hold the word NaN in a number column
            raise AnalysisError("NO_VALUES", f"{m['name']} cannot be worked out: the rows in scope have no value for it.")
        if with_value < total_rows:
            notes.append(f"{indian_group(total_rows - with_value)} row(s) have no {label_of(args.column)} and do not count towards it.")
        extra = {"other": None, "empty": None, "partial": [], "groups": None, "grain": None}
        if args.grain:
            key, rows, sql, sql_params = over_time(con, args.grain, tcol, value, scope, params, notes, extra)
        elif args.group_by:
            key, rows, sql, sql_params = by_group(con, args, value, conds, params, extra)
        else:
            key, sql, sql_params = "scope", f"SELECT {value} AS value, count(*) AS row_count FROM t {scope}", params
            rows = [("Matching rows" if conds else "All rows", total, total_rows)]
    finally:
        con.close()

    # Independent check: every row lands in exactly one group, and what adds up adds up to the total worked out without groups.
    group_sum = sum(float(v or 0) for _, v, _ in rows)
    total = float(total)
    if sum(n for *_, n in rows) != total_rows or (m["additive"] and abs(group_sum - total) > max(1e-9 * abs(total), 0.005)):
        raise AnalysisError("RECONCILIATION_FAILED", f"The groups do not add up to the independent total {total}.")
    if args.rest == "drop":  # 'top 3' means three rows; the sentence and the notes say what was left out
        rows, left = [r for r in rows if r[0] not in ((extra["other"] or {}).get("label"), extra["empty"])], [r for r in rows if r[0] == extra["empty"]]
        notes += [f"{indian_group(n)} row(s) have no {label_of(key)} and are left out." for _, _, n in left]
        extra["empty"] = None
    mid = m["id"]
    while mid in (key, "row_count"):  # a file may have a column with the measure's own name
        mid += "_"
    if key == "row_count":
        key = "group"
    # different people add up to the total only when nobody is in two groups: checked, not assumed
    adds_up = m["additive"] or (m["kind"] == "count_distinct" and group_sum == total and args.rest != "drop")
    shares = adds_up and total > 0 and all((v or 0) >= 0 for _, v, _ in rows) and args.grain is None and args.group_by is not None
    return {
        "kind": "result_table", "join": join if isinstance(join, dict) and "unmatched" in join else None,
        "columns": [key, mid, "row_count"],
        "rows": [{key: g, mid: None if v is None else float(v), "row_count": int(n)} for g, v, n in rows],
        "metadata": {
            "metric": m["name"], "metric_id": mid, "definition": m["definition"], "unit": m["unit"], "format": m["format"],
            "kind": m["kind"], "additive": m["additive"], "sum_of_groups": group_sum, "total": total, "rows_in_scope": int(total_rows),
            "period": period.model_dump() if period else None, "reconciled": True if m["additive"] else None, "sql": sql, "params": sql_params,
            "scope": (period.label if period else "the whole file") + (f", where {' and '.join(words)}" if words else ""),
            "shares": {g: float(v or 0) / total for g, v, _ in rows} if shares else None, "sort": args.sort, "time_column": tcol, **extra,
        },
        "notes": notes,
    }


def by_group(con, args: CalculateArgs, value: str, conds: list[str], params: list, extra: dict):
    """The top groups, then the rest and the empty cells as one row each. The rest is worked out from its own rows, because
    an average or a distinct count cannot be had by subtracting or adding up the groups."""
    q = qi(args.group_by)
    g = f"CASE WHEN trim({q}::VARCHAR) <> '' THEN {q}::VARCHAR END"
    sql = (f"SELECT {g} AS {q}, {value} AS value, count(*) AS row_count, count(*) OVER () AS all_groups FROM t "
           f"WHERE {' AND '.join([*conds, f'{g} IS NOT NULL'])} GROUP BY 1 ORDER BY 2 {args.sort.upper()} NULLS LAST, 1 LIMIT {args.top + 1}")
    got = con.execute(sql, params).fetchall()
    extra["groups"] = groups = got[0][3] if got else 0
    if args.rest == "drop" or groups > args.top + 1:  # a single group left over is shown by name, not as 'Other'
        got = got[: args.top]
    names = [r[0] for r in got]
    left = f"AND {g} NOT IN ({', '.join('?' * len(names))})" if names else ""
    rest = con.execute(f"SELECT {g} IS NULL AS empty, {value}, count(*), count(DISTINCT {g}) FROM t "
                       f"WHERE {' AND '.join([*conds, f'({g} IS NULL OR ({g} IS NOT NULL {left}))'])} GROUP BY 1 ORDER BY 1", [*params, *names]).fetchall()
    rows = [r[:3] for r in got]
    for empty, v, n, k in rest:
        if empty:
            extra["empty"] = label = unused(EMPTY, "(no value)", set(names))
        else:
            label = unused("Other", "All other groups", set(names))
            extra["other"] = {"label": label, "groups": k}
        rows.append((label, v, n))
    return args.group_by, rows, sql, params


def over_time(con, grain: str, tcol: str, value: str, scope: str, params: list, notes: list[str], extra: dict):
    t = qi(tcol)
    if grain == "weekday":
        sql = f"SELECT isodow({t}) AS weekday, {value} AS value, count(*) AS row_count FROM t {scope} GROUP BY 1 ORDER BY 1"
        extra["grain"] = grain
        return grain, [(WEEKDAYS[d - 1], v, n) for d, v, n in con.execute(sql, params).fetchall()], sql, params
    lo, hi, days = con.execute(f"SELECT min({t})::DATE, max({t})::DATE, count(DISTINCT {t}::DATE) FROM t {scope}", params).fetchone()
    asked, steps = grain, list(GRAIN_DAYS)
    while (hi - lo).days / GRAIN_DAYS[grain] > MAX_BUCKETS and grain != "year":
        grain = steps[steps.index(grain) + 1]
    if grain != asked:
        notes.append(f"By {asked} would be too many points to read, so this is by {grain}.")
    sql = f"SELECT date_trunc('{grain}', {t})::DATE AS {grain}, {value} AS value, count(*) AS row_count FROM t {scope} GROUP BY 1 ORDER BY 1"
    got = con.execute(sql, params).fetchall()
    expected, d = 0, got[0][0]
    while d <= got[-1][0]:
        expected, d = expected + 1, next_bucket(d, grain)
    if expected > len(got):
        notes.append(f"{indian_group(expected - len(got))} {grain}(s) in between have no rows and are not shown.")
    if grain != "day" and days >= 2 * len(got):  # a date that falls once a month says nothing about a month being cut short
        slack = timedelta(days=max(1, GRAIN_DAYS[grain] // 10))  # a shop closed on the 1st has not lost the month
        first, last = got[0][0], got[-1][0]
        if lo - first > slack:
            extra["partial"].append(bucket_label(first, grain))
        if next_bucket(last, grain) - timedelta(days=1) - hi > slack:
            extra["partial"].append(bucket_label(last, grain))
    extra["partial"] = list(dict.fromkeys(extra["partial"]))
    if extra["partial"]:
        notes.append(f"The data does not cover all of {' and '.join(extra['partial'])}, so highest and lowest leave it out.")
    extra["grain"] = grain
    return grain, [(bucket_label(d, grain), v, n) for d, v, n in got], sql, params


def calculate_claim(result: dict) -> tuple[dict, dict]:
    """The sentence for a calculation: (claim, derived). 'Other', empty cells and cut-short periods never lead."""
    meta, (key, mid, _) = result["metadata"], result["columns"]
    skip = {meta["empty"], *(meta["partial"]), *([meta["other"]["label"]] if meta["other"] else [])}
    named = [r for r in result["rows"] if r[key] not in skip and r[mid] is not None]
    d: dict = {"total": meta["total"], "named": named}
    text = "{{metric}} in {{scope}}: {{total}}."
    styles = {"total": meta["format"], "top_value": meta["format"], "low_value": meta["format"], "top_share": "pct", "ties": "num", "shown": "num", "groups": "num"}
    asserts = []
    if meta["grain"] or key != "scope":
        if meta["kind"] not in ("sum", "count"):
            text += (" Each is counted once overall, so the groups can add up to more." if meta["kind"] == "count_distinct"
                     else " This is worked out over all rows, not averaged across the groups.")
    if len(named) > 1:
        op = "min" if meta["sort"] == "asc" and not meta["grain"] else "max"
        best = (min if op == "min" else max)(named, key=lambda r: r[mid])
        d.update(top=best[key], top_value=best[mid], ties=sum(r[mid] == best[mid] for r in named))
        word = "lowest" if op == "min" else "highest"
        if d["ties"] == len(named):
            text += " Every group shown has {{top_value}}."
        elif d["ties"] > 1:
            text += f" {{{{ties}}}} groups share the {word}, {{{{top_value}}}}."
        else:
            asserts.append({"op": op, "group_pointer": "/derived/top", "over": "/derived/named", "value_key": mid})
            text += f" {{{{top}}}} is {word} with {{{{top_value}}}}"
            if meta["shares"]:
                d["top_share"] = meta["shares"][best[key]]
                text += ", {{top_share}} of the total"
            text += "."
        if meta["grain"] and d["ties"] < len(named):
            low = min(named, key=lambda r: r[mid])
            d.update(low=low[key], low_value=low[mid])
            if sum(r[mid] == low[mid] for r in named) == 1:
                asserts.append({"op": "min", "group_pointer": "/derived/low", "over": "/derived/named", "value_key": mid})
                text += " {{low}} is lowest with {{low_value}}."
    if meta["other"]:
        kept = any(r[key] == meta["other"]["label"] for r in result["rows"])
        d.update(shown=len([r for r in result["rows"] if r[key] not in skip]), groups=meta["groups"])
        text += " {{shown}} of {{groups}} groups are named; the rest are " + ("together in {{other}}." if kept else "left out.")
        d["other"] = meta["other"]["label"]
    used = [("metric", "/metadata/metric"), ("scope", "/metadata/scope"), *((k, f"/derived/{k}") for k in d)]
    return {"text_template": text, "allowed_interpretation": "descriptive", "assertions": asserts,
            "bindings": [{"token": k, "pointer": p, "format": styles.get(k, "text")} for k, p in used if "{{" + k + "}}" in text]}, d
