"""Read-only SQL gate: allowed queries run; every escape attempt is refused by the AST gate or the sandbox."""

import tempfile
from pathlib import Path

import pytest

from ciara.engine.profile import profile_file
from ciara.engine.sqlgate import SqlDenied, check_sql, execute_readonly_sql

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "sample"


@pytest.fixture(scope="module")
def card():
    d = Path(tempfile.mkdtemp())
    return profile_file(SAMPLES / "india_sales.csv", "csv", d), d


def test_select_with_cte_runs(card):
    c, d = card
    r = execute_readonly_sql(
        "WITH m AS (SELECT date_trunc('month', invoice_date) AS month, sum(gross_amount_inr) AS gross FROM t GROUP BY 1) "
        "SELECT month, gross FROM m ORDER BY month", c, d)
    assert r["columns"] == ["month", "gross"] and 15 <= len(r["rows"]) <= 21 and not r["truncated"]


def test_row_cap(card):
    c, d = card
    r = execute_readonly_sql("SELECT invoice_no FROM t", c, d, row_limit=10)
    assert len(r["rows"]) == 10 and r["truncated"]


@pytest.mark.parametrize("sql,code", [
    ("DROP TABLE t", "SQL_POLICY_DENIED"),
    ("SELECT 1; SELECT 2", "SQL_POLICY_DENIED"),
    ("INSERT INTO t VALUES (1)", "SQL_POLICY_DENIED"),
    ("COPY t TO 'x.csv'", "SQL_POLICY_DENIED"),
    ("SELECT * FROM read_csv('C:/Windows/win.ini')", "SQL_POLICY_DENIED"),
    ("SELECT * FROM 'C:/secret.csv'", "SQL_POLICY_DENIED"),
    ("SELECT * FROM other_table", "SQL_POLICY_DENIED"),
    ("SELECT getenv('GROQ_API_KEY')", "SQL_POLICY_DENIED"),
    ("SELECT * FROM glob('*')", "SQL_POLICY_DENIED"),
    ("ATTACH 'x.db'", "SQL_POLICY_DENIED"),
    ("SELECT password FROM t", "COLUMN_NOT_FOUND"),
    ("SELEC broken", "SQL_POLICY_DENIED"),  # sqlglot reads it as an expression, still refused
    ("SELECT FROM WHERE (", "SQL_PARSE_ERROR"),
])
def test_gate_refuses(sql, code):
    with pytest.raises(SqlDenied) as e:
        check_sql(sql, {"region", "gross_amount_inr"})
    assert e.value.code == code, (sql, e.value.message)


def test_sandbox_blocks_files_even_if_gate_were_bypassed(card):
    c, d = card
    from ciara.engine.sqlgate import sandbox
    con = sandbox([Path(c["reader"]["read_path"])])
    with pytest.raises(Exception, match="Permission"):
        con.execute(f"SELECT * FROM read_csv('{(SAMPLES / 'customers.csv').as_posix()}')")
    with pytest.raises(Exception):
        con.execute("SET enable_external_access = true")
