"""Deterministic profiler: one DuckDB SUMMARIZE per table, no LLM."""

from pathlib import Path

import duckdb
import pandas as pd

PREVIEW_ROWS = 5


def load(con: duckdb.DuckDBPyConnection, path: Path, kind: str) -> None:
    p = str(path)
    if kind == "csv":
        con.read_csv(p, sample_size=20480).create_view("t")
    elif kind == "parquet":
        con.read_parquet(p).create_view("t")
    elif kind == "json":
        con.read_json(p).create_view("t")
    else:
        # shortcut: first sheet only, loaded into memory; multi-table sheet discovery comes in P1 ingestion work.
        df = pd.read_excel(p, sheet_name=0, engine="openpyxl")
        con.register("t", df)


def profile_file(path: Path, kind: str) -> dict:
    con = duckdb.connect()
    try:
        load(con, path, kind)
        rows = con.execute("SELECT count(*) FROM t").fetchone()[0]
        summary = con.execute("SUMMARIZE t").df()
        cur = con.execute(f"SELECT * FROM t LIMIT {PREVIEW_ROWS}")
        names = [d[0] for d in cur.description]
        preview = [{n: None if v is None else str(v) for n, v in zip(names, row)} for row in cur.fetchall()]
    finally:
        con.close()
    columns = [
        {
            "name": r.column_name,
            "physical_type": r.column_type,
            "null_pct": float(r.null_percentage),
            "approx_distinct": int(r.approx_unique),
            "min": none_if_nan(r.min),
            "max": none_if_nan(r.max),
            "mean": none_if_nan(r.avg),
            "q50": none_if_nan(r.q50),
        }
        for r in summary.itertuples()
    ]
    return {
        "row_count": int(rows),
        "columns": columns,
        # shortcut: preview is unmasked; PII masking arrives with the Presidio step.
        "preview": preview,
    }


def none_if_nan(v):
    if v is None or (isinstance(v, float) and v != v):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)  # dates and text stay as DuckDB prints them
    return str(int(f)) if f.is_integer() else f"{f:.2f}"
