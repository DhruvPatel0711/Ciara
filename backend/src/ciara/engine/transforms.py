"""Replayable, user-approved cleaning (research 15-Phase/06, gap_research §8).

Each operation is SQL built from typed arguments over view `t` (the current snapshot). Preview never writes;
apply writes a new Parquet snapshot. Raw input is never touched. Guard codes must be overridden explicitly."""

import shutil
from pathlib import Path
from typing import Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field

from .parse import COMMA_DECIMAL_SQL, DATE_FORMATS, parse_number
from .pii import is_personal, mask
from .profile import open_table, profile_file, qi, sql_lit, sql_str
from .workbook import discover, to_frame
from .semantics import is_numeric_type

EXAMPLES = 5


class TransformError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CastDate(Strict):
    column: str
    format: Literal[tuple(DATE_FORMATS)]  # type: ignore[valid-type]


class ExcelSerialDate(Strict):
    column: str
    epoch: Literal["1900", "1904"]


class ParseNumber(Strict):
    column: str
    scale_words: Literal["apply", "reject"]  # 'apply': '2.5 lakh' -> 250000 (user confirmed); 'reject': -> NULL


class Rename(Strict):
    mapping: dict[str, str] = Field(min_length=1)


class TrimCase(Strict):
    columns: list[str] = Field(min_length=1)
    case: Literal["none", "lower", "upper", "title"] = "none"


class ReplaceValues(Strict):
    column: str
    mapping: dict[str, str] = Field(min_length=1)


class FillMissing(Strict):
    column: str
    value: str | float


class Deduplicate(Strict):
    keys: list[str] = Field(min_length=1)
    keep: Literal["first", "last"] = "first"
    order_by: str | None = None


class RemoveRows(Strict):
    column: str
    op: Literal["eq", "ne", "lt", "le", "gt", "ge", "is_null", "not_null", "in"]
    value: str | float | list[str] | None = None


class SelectTable(Strict):
    table_id: str


class CombineTables(Strict):
    table_ids: list[str] = Field(min_length=2)


class SetHeaderRows(Strict):
    table_id: str
    rows: int = Field(ge=1, le=5)


OPS: dict[str, type[Strict]] = {
    "cast_date": CastDate, "excel_serial_date": ExcelSerialDate, "parse_number": ParseNumber, "rename": Rename,
    "trim_case": TrimCase, "replace_values": ReplaceValues, "fill_missing": FillMissing,
    "deduplicate": Deduplicate, "remove_rows": RemoveRows, "select_table": SelectTable, "set_header_rows": SetHeaderRows,
    "combine_tables": CombineTables,
}
WORKBOOK_OPS = {"select_table", "set_header_rows", "combine_tables"}
CMP = {"eq": "=", "ne": "<>", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}


def validate(operation: str, args: dict) -> Strict:
    if operation not in OPS:
        raise TransformError("UNKNOWN_OPERATION", f"Unknown operation {operation}")
    return OPS[operation].model_validate(args)


def col_types(card: dict) -> dict[str, str]:
    return {c["name"]: c["physical_type"].upper() for c in card["columns"]}


def need(cols: dict, *names: str) -> None:
    missing = [n for n in names if n not in cols]
    if missing:
        raise TransformError("COLUMN_NOT_FOUND", f"No column {', '.join(missing)}")


def literal(v, numeric: bool) -> str:
    return repr(float(v)) if numeric else sql_lit(str(v))


def build_sql(operation: str, a: Strict, card: dict) -> tuple[str, str | None]:
    """SELECT over t (and r = raw text when the input is a CSV). Returns sql and the column it changes."""
    cols = col_types(card)
    raw_csv = card["reader"]["kind"] == "csv"
    src = "r" if raw_csv else "t"  # raw text view: values exactly as written, before DuckDB typed them
    frm = "t POSITIONAL JOIN t_raw AS r" if raw_csv else "t"
    if operation == "cast_date":
        need(cols, a.column)
        expr = f"try_strptime({src}.{qi(a.column)}::VARCHAR, {sql_lit(DATE_FORMATS[a.format])})::DATE"
        return f"SELECT t.* REPLACE ({expr} AS {qi(a.column)}) FROM {frm}", a.column
    if operation == "excel_serial_date":
        need(cols, a.column)
        base = "1899-12-30" if a.epoch == "1900" else "1904-01-01"
        expr = f"(DATE '{base}' + CAST(t.{qi(a.column)} AS INTEGER))"
        return f"SELECT t.* REPLACE ({expr} AS {qi(a.column)}) FROM t", a.column
    if operation == "parse_number":
        need(cols, a.column)
        v = f"{src}.{qi(a.column)}::VARCHAR"
        dec = f"coalesce(bool_and(regexp_full_match(trim({v}), {sql_lit(COMMA_DECIMAL_SQL)})) FILTER (WHERE {v} LIKE '%,%') OVER (), false)"
        expr = f"ciara_num({v}, {'true' if a.scale_words == 'apply' else 'false'}, {dec})"
        return f"SELECT t.* REPLACE ({expr} AS {qi(a.column)}) FROM {frm}", a.column
    if operation == "rename":
        need(cols, *a.mapping)
        clash = set(a.mapping.values()) & (set(cols) - set(a.mapping))
        if clash:
            raise TransformError("COLUMN_EXISTS", f"Column already exists: {', '.join(clash)}")
        return "SELECT * RENAME (" + ", ".join(f"{qi(k)} AS {qi(v)}" for k, v in a.mapping.items()) + ") FROM t", None
    if operation == "trim_case":
        need(cols, *a.columns)
        fn = {"none": "{}", "lower": "lower({})", "upper": "upper({})", "title": "initcap({})"}[a.case]
        reps = ", ".join(f"{fn.format(f'trim({qi(c)}::VARCHAR)')} AS {qi(c)}" for c in a.columns)
        return f"SELECT * REPLACE ({reps}) FROM t", a.columns[0] if len(a.columns) == 1 else None
    if operation == "replace_values":
        need(cols, a.column)
        whens = " ".join(f"WHEN {sql_lit(k)} THEN {sql_lit(v)}" for k, v in a.mapping.items())
        return f"SELECT * REPLACE ((CASE {qi(a.column)}::VARCHAR {whens} ELSE {qi(a.column)}::VARCHAR END) AS {qi(a.column)}) FROM t", a.column
    if operation == "fill_missing":
        need(cols, a.column)
        numeric = is_numeric_type(cols[a.column])
        return f"SELECT * REPLACE (coalesce({qi(a.column)}, {literal(a.value, numeric)}) AS {qi(a.column)}) FROM t", a.column
    if operation == "deduplicate":
        need(cols, *a.keys, *([a.order_by] if a.order_by else []))
        order = f"{qi(a.order_by)} {'DESC' if a.keep == 'last' else 'ASC'}" if a.order_by else f"__pos {'DESC' if a.keep == 'last' else 'ASC'}"
        keys = ", ".join(qi(k) for k in a.keys)
        return (f"SELECT * EXCLUDE (__pos, __rn) FROM (SELECT *, row_number() OVER (PARTITION BY {keys} ORDER BY {order}) AS __rn "
                f"FROM (SELECT *, row_number() OVER () AS __pos FROM t)) WHERE __rn = 1 ORDER BY __pos"), None
    if operation == "remove_rows":
        need(cols, a.column)
        c, numeric = qi(a.column), is_numeric_type(cols[a.column])
        if a.op == "is_null":
            pred = f"{c} IS NULL"
        elif a.op == "not_null":
            pred = f"{c} IS NOT NULL"
        elif a.op == "in":
            pred = f"{c}::VARCHAR IN ({', '.join(sql_lit(str(v)) for v in (a.value or []))})"
        else:
            pred = f"{c} {CMP[a.op]} {literal(a.value, numeric)}"
        return f"SELECT * FROM t WHERE NOT coalesce({pred}, false)", None
    raise TransformError("UNKNOWN_OPERATION", operation)


def num_udf(raw: str | None, apply_scale: bool, decimal_comma: bool = False) -> float | None:
    p = parse_number(raw, bool(decimal_comma)) if raw is not None else None
    if p is None or (p["needs_unit_confirmation"] and not apply_scale):
        return None
    return p["value"]


def connect(card: dict, derived: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.create_function("ciara_num", num_udf, ["VARCHAR", "BOOLEAN", "BOOLEAN"], "DOUBLE", null_handling="special")
    reader = card["reader"]
    open_table(con, Path(reader["read_path"]), reader["kind"], derived, check_rows=False)
    return con


def content_hash(con: duckdb.DuckDBPyConnection, view: str) -> str:
    n, h = con.execute(f"SELECT count(*), coalesce(sum(hash({view})), 0) FROM {view}").fetchone()
    return f"{n}:{h}"


def preview(operation: str, args: dict, card: dict, derived: Path) -> dict:
    a = validate(operation, args)
    if operation in WORKBOOK_OPS:
        return workbook_preview(operation, a, card)
    sql, target = build_sql(operation, a, card)
    con = connect(card, derived)
    try:
        con.execute(f"CREATE VIEW o AS {sql}")
        rows_in = con.execute("SELECT count(*) FROM t").fetchone()[0]
        rows_out = con.execute("SELECT count(*) FROM o").fetchone()[0]
        out = {"operation": operation, "args": a.model_dump(), "sql": sql, "rows_in": rows_in, "rows_out": rows_out,
               "rows_removed": rows_in - rows_out, "examples": [], "guards": []}
        if target and rows_in == rows_out:
            src = "r" if card["reader"]["kind"] == "csv" else "t"
            q = qi(target)
            joined = f"(SELECT {src}.{q}::VARCHAR AS b, o.{q}::VARCHAR AS a FROM {'t POSITIONAL JOIN t_raw AS r' if src == 'r' else 't'} POSITIONAL JOIN o)"
            changed, lost, non_null = con.execute(
                f"SELECT count(*) FILTER (b IS DISTINCT FROM a), count(*) FILTER (b IS NOT NULL AND a IS NULL), count(b) FROM {joined}").fetchone()
            out.update(rows_changed=changed, values_lost=lost, loss_rate=lost / non_null if non_null else 0.0)
            out["examples"] = [{"before": b, "after": x} for b, x in con.execute(
                f"SELECT DISTINCT b, a FROM {joined} WHERE b IS DISTINCT FROM a LIMIT {EXAMPLES}").fetchall()]
            out["failed_examples"] = [b for (b,) in con.execute(
                f"SELECT DISTINCT b FROM {joined} WHERE b IS NOT NULL AND a IS NULL LIMIT {EXAMPLES}").fetchall()]
            if operation in ("cast_date", "parse_number", "excel_serial_date") and out["loss_rate"] > 0.01:
                out["guards"].append({"code": "PARSE_LOSS_HIGH", "message": f"{lost} value(s) ({out['loss_rate']:.1%}) would become empty."})
            if operation == "fill_missing" and str(a.value) in ("0", "0.0") and column_card(card, target)["semantic_type"] in ("currency", "quantity", "count"):
                out["guards"].append({"code": "MISSING_TO_ZERO", "message": "Filling missing amounts with 0 changes totals; missing is not zero."})
        if out["rows_removed"]:
            removed_sql = "SELECT * FROM t EXCEPT ALL SELECT * FROM o"
            out["removed_examples"] = [dict(zip([d[0] for d in con.execute(removed_sql).description], r))
                                       for r in con.execute(f"{removed_sql} LIMIT {EXAMPLES}").fetchall()]
            out["removed_examples"] = [{k: None if v is None else str(v) for k, v in r.items()} for r in out["removed_examples"]]
            if operation == "remove_rows" and out["rows_removed"] / max(rows_in, 1) > 0.2:
                out["guards"].append({"code": "FILTER_REMOVES_MANY", "message": f"Removes {out['rows_removed']} of {rows_in} rows ({out['rows_removed'] / rows_in:.0%})."})
        if operation == "deduplicate":
            roles = {column_card(card, k)["semantic_type"] for k in a.keys}
            if "identifier" not in roles:
                out["guards"].append({"code": "DEDUPE_KEY_WEAK", "message": "No ID column in the key; rows that only look alike would be merged."})
        return mask_preview(out, card, target)
    finally:
        con.close()


def mask_preview(out: dict, card: dict, target: str | None) -> dict:
    personal = {c["name"] for c in card["columns"] if is_personal(c)}
    if target in personal:
        out["examples"] = [{"before": mask(e["before"]), "after": mask(e["after"])} for e in out["examples"]]
        out["failed_examples"] = [mask(v) for v in out.get("failed_examples", [])]
    if "removed_examples" in out:
        out["removed_examples"] = [{k: mask(v) if k in personal else v for k, v in r.items()} for r in out["removed_examples"]]
    return out


def column_card(card: dict, name: str) -> dict:
    return next(c for c in card["columns"] if c["name"] == name)


def check_overrides(pv: dict, overrides: list[str]) -> None:
    blocking = [g for g in pv["guards"] if g["code"] not in overrides]
    if blocking:
        raise TransformError(blocking[0]["code"], blocking[0]["message"] + " Confirm to apply anyway.")


def apply(operation: str, args: dict, card: dict, derived: Path, out_path: Path, overrides: list[str], has_applied: bool) -> dict:
    """Returns {preview, content_hash, card}. Writes out_path (Parquet)."""
    pv = preview(operation, args, card, derived)
    check_overrides(pv, overrides)
    a = validate(operation, args)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if operation in WORKBOOK_OPS:
        if has_applied:
            raise TransformError("TRANSFORM_ORDER", "Pick the table and header rows before other cleaning steps; undo those first.")
        workbook_write(operation, a, card, out_path)
    else:
        con = connect(card, derived)
        try:
            con.execute(f"COPY ({pv['sql']}) TO {sql_str(out_path)} (FORMAT parquet)")
        finally:
            con.close()
    with duckdb.connect() as con:
        con.read_parquet(str(out_path)).create_view("o")
        h = content_hash(con, "o")
    new_card = profile_file(out_path, "parquet", derived)
    for keep in ("workbook", "table_id"):
        if keep in card:
            new_card[keep] = card[keep]
    if operation in WORKBOOK_OPS:
        new_card["table_id"] = table_key(a)
        if "workbook" in new_card:
            new_card["workbook"] = {**new_card["workbook"], "selected": table_key(a)}
    new_card["reader"] = {"kind": "parquet", "read_path": str(out_path), "source": card["reader"].get("source", card["reader"])}
    return {"preview": pv, "content_hash": h, "card": new_card}


def workbook_table(card: dict, table_id: str) -> dict:
    tables = card.get("workbook", {}).get("tables", [])
    t = next((x for x in tables if x["id"] == table_id), None)
    if not t:
        raise TransformError("TABLE_NOT_FOUND", f"No table {table_id} in this workbook")
    return t


def table_key(a: Strict) -> str:
    return " + ".join(a.table_ids) if isinstance(a, CombineTables) else a.table_id


def same_columns(tables: list[dict]) -> bool:
    return len({frozenset(t["columns"]) for t in tables}) == 1


def workbook_preview(operation: str, a: Strict, card: dict) -> dict:
    out = {"operation": operation, "args": a.model_dump(), "sql": None, "rows_in": card["row_count"], "guards": [], "examples": []}
    if isinstance(a, CombineTables):
        ts = [workbook_table(card, i) for i in a.table_ids]
        if not same_columns(ts):
            raise TransformError("TABLES_DIFFER", "These tables have different columns; combine files with different columns from Links.")
        out.update(rows_out=sum(t["data_rows"] for t in ts), columns=ts[0]["columns"] + ["source_table"], rows_removed=0)
        return out
    t = workbook_table(card, a.table_id)
    if operation == "select_table":
        out.update(rows_out=t["data_rows"], columns=t["columns"])
    else:
        frame = rebuild_frame(card, t, a.rows)
        out.update(rows_out=len(frame), columns=list(frame.columns))
    out["rows_removed"] = 0
    return out


def rebuild_frame(card: dict, t: dict, header_rows: int):
    region = next(x for x in discover(Path(card["workbook"]["path"]))["tables"] if x["id"] == t["id"])
    if header_rows >= len(region["rows"]):
        raise TransformError("HEADER_DEPTH_INVALID", "That many header rows leaves no data")
    return to_frame(region["rows"], header_rows)


def workbook_write(operation: str, a: Strict, card: dict, out_path: Path) -> None:
    if isinstance(a, CombineTables):  # stacked by column name; source_table keeps each row's sheet
        parts = [f"SELECT *, {sql_lit(t['id'])} AS source_table FROM read_parquet({sql_str(Path(t['parquet']))})"
                 for t in (workbook_table(card, i) for i in a.table_ids)]
        with duckdb.connect() as con:
            con.execute(f"COPY ({' UNION ALL BY NAME '.join(parts)}) TO {sql_str(out_path)} (FORMAT parquet)")
        return
    t = workbook_table(card, a.table_id)
    if operation == "select_table":
        shutil.copyfile(t["parquet"], out_path)
        return
    frame = rebuild_frame(card, t, a.rows)
    with duckdb.connect() as con:
        con.register("frame", frame)
        con.execute(f"COPY frame TO {sql_str(out_path)} (FORMAT parquet)")


def replay(raw_card: dict, steps: list[dict], derived: Path, work: Path) -> list[dict]:
    """Re-run applied steps from the raw card into `work`; each output hash must equal the recorded one."""
    card, results = raw_card, []
    for i, s in enumerate(steps):
        res = apply(s["operation"], s["args"], card, derived, work / f"replay_{i}.parquet", s["overrides"], has_applied=i > 0)
        results.append({"id": s["id"], "ok": res["content_hash"] == s["content_hash"], "content_hash": res["content_hash"]})
        card = res["card"]
    return results

