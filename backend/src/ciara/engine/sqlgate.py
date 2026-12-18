"""Read-only SQL for model-drafted queries (research 15-Phase/13). Two independent layers:
1. sqlglot AST gate: one SELECT, only table t / its CTEs, known columns, allow-listed functions.
2. DuckDB sandbox: only the snapshot file(s) are readable, external access off, settings locked; timeout + row cap."""

import threading
from pathlib import Path

import duckdb
import sqlglot
from sqlglot import exp

from .profile import open_table

DENIED_NODES = {"Insert", "Update", "Delete", "Create", "Drop", "Alter", "Command", "Copy", "Pragma", "Set", "Use",
                "Attach", "Detach", "Merge", "Transaction", "Commit", "Rollback", "LoadData", "Describe", "Show"}
SAFE_ANONYMOUS = {"date_trunc", "strftime", "strptime", "try_strptime", "quantile_cont", "quantile_disc", "median",
                  "mode", "dayname", "monthname", "round", "nullif", "greatest", "least", "date_part", "epoch"}


class SqlDenied(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def check_sql(sql: str, columns: set[str]) -> str:
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise SqlDenied("SQL_PARSE_ERROR", str(e).splitlines()[0][:200])
    if len(statements) != 1:
        raise SqlDenied("SQL_POLICY_DENIED", "Exactly one statement is allowed.")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise SqlDenied("SQL_POLICY_DENIED", f"Only SELECT is allowed, not {type(tree).__name__}.")
    for node in tree.walk():
        name = type(node).__name__
        if name in DENIED_NODES:
            raise SqlDenied("SQL_POLICY_DENIED", f"{name} is not allowed.")
        if isinstance(node, exp.Anonymous) and node.name.lower() not in SAFE_ANONYMOUS:
            raise SqlDenied("SQL_POLICY_DENIED", f"Function {node.name} is not allowed.")
        if name.startswith("Read") or name in ("Glob",):
            raise SqlDenied("SQL_POLICY_DENIED", "Reading files from SQL is not allowed.")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        if not t.name or t.name.lower() not in ({"t"} | ctes) or t.args.get("db") or t.args.get("catalog"):
            raise SqlDenied("SQL_POLICY_DENIED", f"Only table t may be queried (got '{t.sql()}').")
    known = {c.lower() for c in columns} | {a.alias.lower() for a in tree.find_all(exp.Alias)} | {
        c.lower() for cte in tree.find_all(exp.CTE) for c in cte.this.named_selects}
    for col in tree.find_all(exp.Column):
        if col.name.lower() not in known and col.name != "*":
            raise SqlDenied("COLUMN_NOT_FOUND", f"Unknown column {col.name}.")
    return tree.sql(dialect="duckdb")


def sandbox(paths: list[Path]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    allowed = ", ".join("'" + str(p.resolve()).replace("\\", "/").replace("'", "''") + "'" for p in paths)
    con.execute(f"SET allowed_paths = [{allowed}]")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def execute_readonly_sql(sql: str, card: dict, derived: Path, row_limit: int = 1000, timeout_s: int = 15) -> dict:
    columns = {c["name"] for c in card["columns"]}
    clean = check_sql(sql, columns)
    reader = card["reader"]
    path = Path(reader["read_path"])
    con = sandbox([path])
    timer = threading.Timer(timeout_s, con.interrupt)
    try:
        open_table(con, path, reader["kind"], derived, check_rows=False, whole_rows=bool(reader.get("rejected_rows")))
        timer.start()
        cur = con.execute(f"SELECT * FROM ({clean}) AS q LIMIT {row_limit + 1}")
        names = [d[0] for d in cur.description]
        rows = cur.fetchall()
    except duckdb.InterruptException:
        raise SqlDenied("SQL_BUDGET_EXCEEDED", f"Query ran longer than {timeout_s} s.")
    except duckdb.Error as e:
        raise SqlDenied("SQL_ERROR", str(e).splitlines()[0][:200])
    finally:
        timer.cancel()
        con.close()
    truncated = len(rows) > row_limit
    rows = rows[:row_limit]
    return {"kind": "sql_result", "sql": clean, "columns": names, "truncated": truncated,
            "rows": [{n: (v if isinstance(v, (int, float, str)) or v is None else str(v)) for n, v in zip(names, r)} for r in rows]}
