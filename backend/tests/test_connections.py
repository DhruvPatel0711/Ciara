"""X6d: a database connected in the app. The password goes one way: in."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from ciara import connections
from ciara.config import settings
from ciara.db import engine
from ciara.main import app

SECRET = "not-a-real-pass-7731"
ONLINE = {"name": "shop", "host": "db.example.invalid", "port": 5432, "database": "shop", "user": "reader", "password": SECRET}


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def test_the_password_never_comes_back_and_never_reaches_the_database(c, capfd):
    r = c.put("/api/sources/saved/shop", json=ONLINE)
    assert r.status_code == 200 and SECRET not in r.text and r.json()["encrypted"] is True
    listed = c.get("/api/sources/saved")
    assert "password" not in listed.text and "shop" in c.get("/api/sources").json()
    with engine.connect() as con:
        assert SECRET not in str(con.execute(text("SELECT * FROM connections")).fetchall())
    for bad in ({**ONLINE, "port": "x"}, {"password": SECRET}, {**ONLINE, "host": "a,b"}, {**ONLINE, "name": "../x"}, {**ONLINE, "name": "a:b"}):
        r = c.post("/api/sources/test", json=bad)
        assert r.status_code == 422 and SECRET not in r.text, bad
    r = c.post("/api/sources/test", json=ONLINE)
    assert r.json()["detail"]["code"] == "SOURCE_UNREACHABLE" and SECRET not in r.text and "example.invalid" not in r.text
    out = capfd.readouterr()
    assert SECRET not in out.out + out.err


def test_an_edit_cannot_send_the_saved_password_to_another_server(c):
    c.put("/api/sources/saved/shop", json=ONLINE)
    same = {**ONLINE, "password": "", "database": "shop2"}
    assert c.put("/api/sources/saved/shop", json=same).json()["database"] == "shop2" and connections.saved("shop")["password"] == SECRET
    for change in ({"host": "evil.example.invalid"}, {"user": "other"}, {"encrypted": False}):
        r = c.post("/api/sources/test", json={**same, **change})
        assert r.json()["detail"]["code"] == "PASSWORD_NEEDED", change
    assert c.delete("/api/sources/saved/shop").json()["stopped"] == 0


def test_online_is_encrypted_unless_turned_off():
    mode = lambda host, enc: connections.login(host, 5432, "d", "u", "p", enc)["sslmode"]  # noqa: E731
    assert (mode("db.example.com", True), mode("db.example.com", False), mode("localhost", True)) == ("require", "prefer", "prefer")


def test_outside_a_throwaway_workspace_the_password_goes_to_the_credential_store(monkeypatch):
    """A fake store stands in for Windows Credential Manager, so the tests never touch the real one."""
    import keyring
    import keyring.errors

    store: dict = {}

    def gone(service, name):
        if (service, name) not in store:
            raise keyring.errors.PasswordDeleteError()
        del store[service, name]

    monkeypatch.setattr(settings, "throwaway_db", None)
    monkeypatch.setattr(keyring, "set_password", lambda s, n, p: store.__setitem__((s, n), p))
    monkeypatch.setattr(keyring, "get_password", lambda s, n: store.get((s, n)))
    monkeypatch.setattr(keyring, "delete_password", gone)
    connections.set_password("shop", SECRET)
    assert store == {("Ciara database", "shop"): SECRET} and connections.get_password("shop") == SECRET
    connections.drop_password("shop")
    connections.drop_password("shop")  # twice is fine
    assert not store and connections.get_password("shop") is None

    def locked(*_):
        raise keyring.errors.KeyringLocked(f"cannot store {SECRET}")
    monkeypatch.setattr(keyring, "set_password", locked)
    with pytest.raises(connections.ConnectionProblem) as e:
        connections.set_password("shop", SECRET)
    assert SECRET not in e.value.message


def test_connect_import_follow_and_remove(c):
    """Against the Postgres server the tests already use."""
    u = make_url(settings.metadata_url)
    me = {"name": "here", "host": u.host, "port": u.port or 5432, "database": u.database, "user": u.username, "password": u.password or ""}
    table = f"x6d_{uuid.uuid4().hex[:8]}"
    with engine.begin() as con:
        con.execute(text(f"CREATE TABLE {table} AS SELECT g AS id, g * 10 AS amount FROM generate_series(1, 20) g"))
    assert c.post("/api/sources/test", json=me).json()["tables"] > 0
    wrong = c.post("/api/sources/test", json={**me, "database": "no_such_database_x6d"})
    assert "no database with that name" in wrong.json()["detail"]["message"]
    assert c.put("/api/sources/saved/here", json=me).status_code == 200
    assert f"public.{table}" in c.get("/api/sources/here/tables").json()
    got = c.post("/api/sources/here/import", json={"table": f"public.{table}", "mode": "replace"}).json()
    assert got["row_count"] == 20 and got["watch"]["path"] == f"here:public.{table}"
    assert c.delete("/api/sources/saved/here").json() == {"removed": "here", "stopped": 1}
    assert connections.get_password("here") is None and c.get("/api/sources/here/tables").status_code == 404
    with engine.begin() as con:
        con.execute(text(f"DROP TABLE {table}"))  # other tests compare this database with the models
    assert c.get(f"/api/datasets/{got['id']}/watch").json() is None and c.get(f"/api/datasets/{got['id']}/profile").status_code == 200
