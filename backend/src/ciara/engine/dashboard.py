"""Dashboard tiles: the numbers a tile tracks, and the change between two runs. Pure functions; the engine's own results
go in, so every value shown on a tile is a cell the engine computed."""

from numbers import Number


def num(v) -> float | None:
    if v is None or isinstance(v, bool) or not isinstance(v, Number):  # text cells (e.g. a SQL label column) are not tracked
        return None
    return float(v)  # Decimal / numpy -> JSON-safe


def cells(rows: list[dict], key: str, cols: list[str]) -> dict[str, float | None]:
    return {f"{r.get(key)} · {c}": num(r.get(c)) for r in rows for c in cols if c in r}


def tile_values(out: dict) -> dict[str, float | None]:
    """{label: value} for one finished run, keyed by (row key, column)."""
    kind, res = out["kind"], out["result"]
    if kind == "aggregate":  # a period change keys rows by role (current, previous, last_year), so they survive a period move
        key = "key" if res["rows"] and "key" in res["rows"][0] else res["columns"][0]
        return cells(res["rows"], key, [res["metadata"]["metric_id"], "row_count"])
    if kind == "compare":
        rows = res.get("describe") or []
        key = next((k for k in (rows[0] if rows else {}) if k not in ("n", "mean", "sd", "median", "q1", "q3")), "")  # the group column
        return cells(rows, key, ["n", "mean", "median"]) | {"effect": num(res["effect"].get("value")), "p-value": num(res["test"]["p"])}
    if kind == "sql":  # a text first column labels the rows; otherwise rows are keyed by position, so every column is tracked
        cols, rows = res["columns"], res["rows"]
        if cols and rows and isinstance(rows[0].get(cols[0]), str):
            return cells(rows, cols[0], cols[1:])
        return cells([{"_row": f"row {i + 1}", **r} for i, r in enumerate(rows)], "_row", cols)
    if kind == "cohort":
        return cells(res["pooled"], "month", ["retention", "at_risk", "active"])
    if kind == "decomposition":
        return {k: num(v) for k, v in res["totals"].items()}
    if kind == "report":  # the tools that answer in tables: every number in them, named by its row
        return {f"{r.get(t['columns'][0]['key'])} · {c['label'] or c['key']}": num(r.get(c["key"])) for t in out["report"]["tables"] for r in t["rows"]
                for c in t["columns"][1:] if num(r.get(c["key"])) is not None}
    raise ValueError(f"no tile values for run kind {kind}")


def tile_period(out: dict) -> str | None:
    """Label of the period a run covered ("Q3 FY…", "Nov 2026"), or None for whole-file and non-period runs."""
    meta = (out.get("result") or {}).get("metadata") or {}
    p = meta.get("period") if isinstance(meta, dict) else None
    return p.get("label") if isinstance(p, dict) else None


def changes(old: dict[str, float | None], new: dict[str, float | None]) -> list[dict]:
    """Old, new and delta per tracked value (delta = new − old, None when either side is missing)."""
    keys = list(new) + [k for k in old if k not in new]
    out = []
    for k in keys:
        a, b = old.get(k), new.get(k)
        out.append({"key": k, "old": a, "new": b, "delta": None if a is None or b is None else b - a, "changed": a != b})
    return out
