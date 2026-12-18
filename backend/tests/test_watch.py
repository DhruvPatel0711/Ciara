import pytest
from fastapi.testclient import TestClient

from ciara.config import settings
from ciara.main import app
from test_newdata import csv, upload


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_watch_path_is_checked(client, tmp_path):
    ds = upload(client, "w0.csv", csv(10))
    put = lambda p: client.put(f"/api/datasets/{ds['id']}/watch", json={"path": p, "mode": "append"})
    assert put("relative/folder").json()["detail"]["code"] == "WATCH_PATH_INVALID"
    assert put(str(tmp_path / "nope")).json()["detail"]["code"] == "WATCH_PATH_NOT_FOUND"
    assert put(str(settings.storage_dir)).json()["detail"]["code"] == "WATCH_PATH_INVALID"
    (tmp_path / "book.xlsx").write_bytes(b"PK")
    assert put(str(tmp_path / "book.xlsx")).json()["detail"]["code"] == "WATCH_PATH_INVALID"
    assert client.get(f"/api/datasets/{ds['id']}/watch").json() is None


def test_folder_watch_skips_old_files_waits_for_settle_and_appends(client, tmp_path):
    ds = upload(client, "w1.csv", csv(40))
    (tmp_path / "old.csv").write_bytes(csv(30, 100))  # already there: never taken
    w = client.put(f"/api/datasets/{ds['id']}/watch", json={"path": str(tmp_path), "mode": "append"}).json()
    assert w["kind"] == "folder" and w["status"] == "watching"
    check = lambda: client.post(f"/api/datasets/{ds['id']}/watch/check").json()
    assert check()["status"] == "watching"
    (tmp_path / "dec.csv").write_bytes(csv(10, 35))  # 5 rows overlap the current data
    assert check()["status"] == "watching"  # first sight: waits until the file holds still
    assert client.get(f"/api/datasets/{ds['id']}/profile").json()["row_count"] == 40
    w = check()
    assert w["status"] == "updated" and "45 rows" in w["message"], w
    assert client.get(f"/api/datasets/{ds['id']}/profile").json()["row_count"] == 45
    assert check()["status"] == "updated" and client.get(f"/api/datasets/{ds['id']}/profile").json()["row_count"] == 45  # taken once
    (tmp_path / "bad.csv").write_bytes(b"x,y\n1,2\n")
    check()
    w = check()
    assert w["status"] == "error" and "bad.csv" in w["message"] and "same columns" in w["message"], w
    assert client.delete(f"/api/datasets/{ds['id']}/watch").json() == {"stopped": True}


def test_file_watch_replaces_when_the_file_changes(client, tmp_path):
    f = tmp_path / "export.csv"
    f.write_bytes(csv(20))
    ds = upload(client, "w2.csv", csv(20))
    client.put(f"/api/datasets/{ds['id']}/watch", json={"path": str(f), "mode": "replace"})
    check = lambda: client.post(f"/api/datasets/{ds['id']}/watch/check").json()
    assert check()["status"] == "watching"  # unchanged file: nothing to do
    f.rename(tmp_path / "away.csv")
    assert check()["status"] == "error"
    (tmp_path / "away.csv").rename(f)
    assert check()["status"] == "watching"  # back, same content: nothing to do
    f.write_bytes(csv(25, 200))
    check()
    w = check()
    assert w["status"] == "updated" and client.get(f"/api/datasets/{ds['id']}/profile").json()["row_count"] == 25, w


def test_a_check_that_waited_for_the_watcher_starts_from_what_the_watcher_saved(client, tmp_path, monkeypatch):
    """The background poll took the new file while 'check now' waited its turn: the file is not taken again from the old state."""
    import ciara.api.watch as watch
    from ciara.db import SessionLocal, Watch

    ds = upload(client, "w3.csv", csv(40))
    client.put(f"/api/datasets/{ds['id']}/watch", json={"path": str(tmp_path), "mode": "append"})
    (tmp_path / "dec.csv").write_bytes(csv(10, 60))

    class WatcherFirst:
        def __enter__(self):
            with SessionLocal() as s:
                for _ in range(2):  # first sight, then settled and taken
                    watch.poll_watch(s, s.get(Watch, ds["id"]))

        def __exit__(self, *a):
            return False
    real = watch.LOCK
    monkeypatch.setattr(watch, "LOCK", WatcherFirst())
    check = lambda: client.post(f"/api/datasets/{ds['id']}/watch/check").json()
    assert check()["status"] == "updated"
    monkeypatch.setattr(watch, "LOCK", real)
    assert check()["status"] == "updated"  # was 'unchanged: same as the current data'
    assert client.get(f"/api/datasets/{ds['id']}/profile").json()["row_count"] == 50
