import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from ciara.config import settings
from ciara.engine import dbsource
from ciara.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_only_named_sources_and_no_url_in_answers(client, monkeypatch):
    monkeypatch.setattr(settings, "db_sources", {"shop": "postgresql://u:secret@127.0.0.1:1/x"})
    assert client.get("/api/sources").json() == ["shop"]
    r = client.get("/api/sources/GROQ_API_KEY/tables")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "SOURCE_NOT_FOUND"
    r = client.get("/api/sources/shop/tables")  # nothing listens on port 1
    assert r.json()["detail"]["code"] == "SOURCE_UNREACHABLE" and "secret" not in r.text and "127.0.0.1" not in r.text


def test_type_map():
    assert dbsource.duck_type("numeric", 12, 2) == "DECIMAL(12,2)"
    assert dbsource.duck_type("numeric", None, None) == "DOUBLE" and dbsource.duck_type("numeric", 60, 4) == "DOUBLE"
    assert dbsource.duck_type("jsonb", None, None) is None and dbsource.duck_type("bigint", 64, 0) == "BIGINT"


@pytest.fixture
def pg():
    if "test" not in settings.db_sources:
        pytest.skip("no 'test' source in DB_SOURCES (.env)")
    try:
        con = psycopg.connect(dbsource.url("test"), connect_timeout=5, autocommit=True)
    except psycopg.Error as e:
        pytest.skip(f"the 'test' source is unreachable ({e.__class__.__name__})")
    schema = f"ciara_test_{uuid.uuid4().hex[:8]}"
    con.execute(f"CREATE SCHEMA {schema}")
    yield con, schema
    con.execute(f"DROP SCHEMA {schema} CASCADE")
    con.close()


def test_session_is_read_only_and_types_hold_on_an_empty_table(pg, tmp_path):
    con, schema = pg
    con.execute(f"CREATE TABLE {schema}.t (id integer, amount numeric(10,2), ok boolean, note text, extra jsonb)")
    with dbsource.connect("test") as ro, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        ro.execute(f"INSERT INTO {schema}.t (id) VALUES (1)")
    import duckdb
    types = lambda p: duckdb.sql(f"DESCRIBE SELECT * FROM '{p.as_posix()}'").fetchall()
    empty = dbsource.snapshot("test", f"{schema}.t", tmp_path)
    con.execute(f"INSERT INTO {schema}.t VALUES (1, 2.50, true, '', '{{\"a\": 1}}'), (2, NULL, NULL, NULL, NULL)")
    (tmp_path / "2").mkdir()
    full = dbsource.snapshot("test", f"{schema}.t", tmp_path / "2")
    assert [c[:2] for c in types(empty["path"])] == [c[:2] for c in types(full["path"])] == [
        ("id", "INTEGER"), ("amount", "DECIMAL(10,2)"), ("ok", "BOOLEAN"), ("note", "VARCHAR"), ("extra", "VARCHAR")]
    assert empty["sha256"] != full["sha256"]
    assert duckdb.sql(f"SELECT note FROM '{full['path'].as_posix()}' ORDER BY id").fetchall() == [("",), (None,)]  # '' and NULL stay apart
    with pytest.raises(dbsource.SourceError) as e:
        dbsource.snapshot("test", f"{schema}.nope", tmp_path)
    assert e.value.code == "TABLE_NOT_FOUND"


def test_replace_watch_follows_the_table(pg, client):
    con, schema = pg
    con.execute(f"CREATE TABLE {schema}.s AS SELECT g AS id, g * 10 AS amount FROM generate_series(1, 20) g")
    r = client.post("/api/sources/test/import", json={"table": f"{schema}.s", "mode": "replace"}).json()
    assert r["row_count"] == 20 and r["watch"]["kind"] == "postgres" and r["watch"]["path"] == f"test:{schema}.s"
    check = lambda: client.post(f"/api/datasets/{r['id']}/watch/check").json()
    assert check()["status"] == "watching"
    con.execute(f"DELETE FROM {schema}.s WHERE id > 15")
    w = check()
    assert w["status"] == "updated" and client.get(f"/api/datasets/{r['id']}/profile").json()["row_count"] == 15, w
    con.execute(f"DROP TABLE {schema}.s")
    w = check()
    assert w["status"] == "error" and "No table" in w["message"], w
