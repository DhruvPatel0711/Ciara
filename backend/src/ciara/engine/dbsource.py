"""Read-only database source (plan D4): Postgres for now; MySQL waits for a server to test on (user decision 2026-12-11).

A source is a connection saved in the app (connections.py) or one in `.env` as DB_SOURCES={"name": "postgresql://..."}; watches and
snapshots only ever hold its name. The user picks a table (no free SQL): the name is checked against information_schema, the SELECT is built
here from quoted identifiers and passes the sqlglot gate. The session is read-only with a statement timeout, and the
pull streams through COPY with the upload byte cap. Each pull is a Parquet snapshot with column types taken from the
database, so analysis never runs on the live DB and types do not drift between polls."""

import hashlib
import re
from pathlib import Path

import duckdb
import psycopg
import sqlglot
from psycopg import sql
from sqlglot import exp

from ..config import settings
from .profile import sql_str
from .sqlgate import DENIED_NODES

STATEMENT_TIMEOUT_MS = 120_000
SYSTEM_SCHEMAS = ("pg_catalog", "information_schema", "pg_toast")
SIMPLE = {"smallint": "SMALLINT", "integer": "INTEGER", "bigint": "BIGINT", "real": "FLOAT", "double precision": "DOUBLE",
          "boolean": "BOOLEAN", "date": "DATE", "timestamp without time zone": "TIMESTAMP", "timestamp with time zone": "TIMESTAMPTZ"}


class SourceError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def url(source: str) -> str:
    """Trust boundary: only a name from settings.db_sources is accepted. The URL never leaves this module."""
    if source not in settings.db_sources:
        raise SourceError("SOURCE_NOT_FOUND", f"No database connection named '{source}'. Add it under Connect a database.")
    return settings.db_sources[source].replace("postgresql+psycopg://", "postgresql://", 1)


def login_of(source: str) -> dict:
    from ..connections import saved

    return (None if source in settings.db_sources else saved(source)) or {"conninfo": url(source)}


# what the server said, in fixed words: its own text can name the host, the user and the database
REASONS = [(r"password authentication failed|no password supplied", "the user or the password was not accepted"), (r'database ".*" does not exist', "there is no database with that name"),
           (r"does not support SSL|SSL was required|server does not support", "the server does not offer an encrypted connection"),
           (r"timeout|timed out", "the server did not answer in time"), (r"resolve|getaddrinfo|Name or service", "no server with that name was found"),
           (r"refused", "nothing is listening at that server and port"), (r"no pg_hba\.conf entry", "the server does not allow this computer to connect")]


def reason(e: psycopg.Error) -> str:
    return next((said for rx, said in REASONS if re.search(rx, str(e), re.I)), e.__class__.__name__)


def connect(source: str, login: dict | None = None) -> psycopg.Connection:
    """Read-only for the whole session. `login` is a connection being tried before it is saved."""
    try:
        con = psycopg.connect(**(login or login_of(source)), connect_timeout=10, options=f"-c default_transaction_read_only=on -c statement_timeout={STATEMENT_TIMEOUT_MS} -c TimeZone=UTC -c DateStyle=ISO")
    except psycopg.Error as e:
        raise SourceError("SOURCE_UNREACHABLE", f"Cannot connect to '{source}': {reason(e)}.") from None
    con.read_only = True
    return con


def tables(source: str, login: dict | None = None) -> list[str]:
    with connect(source, login) as con:
        rows = con.execute("SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema <> ALL(%s) "
                           "AND table_type IN ('BASE TABLE', 'VIEW') ORDER BY 1, 2 LIMIT 500", [list(SYSTEM_SCHEMAS)]).fetchall()
    return [f"{s}.{t}" for s, t in rows]


def duck_type(data_type: str, precision: int | None, scale: int | None) -> str | None:
    """DuckDB type for a Postgres column; None means it is read as text."""
    if data_type == "numeric":
        return f"DECIMAL({precision},{scale or 0})" if precision and precision <= 38 else "DOUBLE"
    return SIMPLE.get(data_type)


def split(table: str) -> tuple[str, str]:
    schema, _, name = table.rpartition(".")
    return schema or "public", name


def gate(query: str) -> None:
    """Second layer on the SELECT built here: one plain SELECT, nothing from the sqlgate deny list."""
    tree = sqlglot.parse_one(query, read="postgres")
    if not isinstance(tree, exp.Select) or any(type(n).__name__ in DENIED_NODES for n in tree.walk()):
        raise SourceError("SQL_POLICY_DENIED", "The snapshot query failed the read-only check.")


def snapshot(source: str, table: str, work: Path) -> dict:
    """Pull the whole table into work/<source>.<schema>.<table>.parquet. Returns its path and the SHA-256 of the pulled rows
    (ordered by every column, so an unchanged table gives the same hash)."""
    schema, name = split(table)
    with connect(source) as con:
        cols = con.execute("SELECT column_name, data_type, numeric_precision, numeric_scale FROM information_schema.columns "
                           "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position", [schema, name]).fetchall()
        if not cols:
            raise SourceError("TABLE_NOT_FOUND", f"No table {schema}.{name} in '{source}', or no right to read it.")
        types = {c: duck_type(t, p, s) for c, t, p, s in cols}
        picks = [sql.Identifier(c) if types[c] else sql.SQL("{}::text AS {}").format(sql.Identifier(c), sql.Identifier(c)) for c in types]
        select = sql.SQL("SELECT {} FROM {}.{} ORDER BY {}").format(sql.SQL(", ").join(picks), sql.Identifier(schema), sql.Identifier(name),
                                                                   sql.SQL(", ").join(sql.SQL(str(i)) for i in range(1, len(types) + 1)))
        gate(select.as_string(con))
        csv, h, size, cap = work / "pull.csv", hashlib.sha256(), 0, settings.max_upload_mb * 2**20
        try:
            with con.cursor() as cur, cur.copy(sql.SQL("COPY ({}) TO STDOUT WITH (FORMAT csv, HEADER)").format(select)) as cp, csv.open("wb") as f:
                for chunk in cp:
                    size += len(chunk)
                    if size > cap:
                        raise SourceError("UPLOAD_TOO_LARGE", f"{schema}.{name} is over {settings.max_upload_mb} MB.")
                    h.update(chunk)
                    f.write(chunk)
        except psycopg.errors.QueryCanceled:
            raise SourceError("SQL_BUDGET_EXCEEDED", f"Reading {schema}.{name} took longer than {STATEMENT_TIMEOUT_MS // 1000} s.")
        except psycopg.Error as e:
            raise SourceError("SOURCE_ERROR", f"Reading {schema}.{name} failed ({e.__class__.__name__}).")
    out = work / f"{source}.{schema}.{name}.parquet"
    spec = "{" + ", ".join(f"{sql_str(c)}: {sql_str(t or 'VARCHAR')}" for c, t in types.items()) + "}"
    with duckdb.connect() as d:  # explicit types: no inference, so an empty or all-NULL pull keeps the same schema
        d.execute(f"COPY (SELECT * FROM read_csv({sql_str(csv)}, header = true, auto_detect = false, allow_quoted_nulls = false, columns = {spec})) "
                  f"TO {sql_str(out)} (FORMAT parquet)")
    csv.unlink()
    return {"path": out, "sha256": h.hexdigest(), "table": f"{schema}.{name}"}
