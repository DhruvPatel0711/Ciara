from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from ciara.engine.dashboard import changes, tile_values
from ciara.main import app

CSV = ("invoice_no,invoice_date,region,channel,gross_amount_inr,discount_inr\n"
       + "".join(f"I{i},2026-0{1 + i % 6}-1{i % 9},{['North', 'South'][i % 2]},{['Store', 'Online'][i % 3 == 0]},{100 + i * 7},{i % 5}\n" for i in range(60))).encode()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_changes_none_safe_and_exact():
    rows = changes({"a": 1.5, "b": 2.0, "gone": 3.0}, {"a": 1.5, "b": 2.25, "new": 4.0})
    by = {r["key"]: r for r in rows}
    assert by["a"] == {"key": "a", "old": 1.5, "new": 1.5, "delta": 0.0, "changed": False}
    assert by["b"]["delta"] == 0.25 and by["b"]["changed"]
    assert by["new"]["old"] is None and by["new"]["delta"] is None and by["gone"]["new"] is None


def test_tile_values_coerces_engine_types():
    out = {"kind": "aggregate", "result": {"columns": ["region"], "metadata": {"metric_id": "net_sales"},
                                           "rows": [{"region": "North", "net_sales": Decimal("10.5"), "row_count": 3}]}}
    v = tile_values(out)
    assert v == {"North · net_sales": 10.5, "North · row_count": 3.0} and all(type(x) is float for x in v.values())
    sql = {"kind": "sql", "result": {"columns": ["city", "label", "n"], "rows": [{"city": "Pune", "label": "x", "n": 2}]}}
    assert tile_values(sql) == {"Pune · label": None, "Pune · n": 2.0}  # text cells are not tracked


def test_pin_refresh_unpin(client):
    ds = client.post("/api/datasets", files={"file": ("dash.csv", CSV, "text/csv")}).json()
    run = client.post("/api/analyses", json={"dataset_id": ds["id"], "question": "net sales by region", "as_of": "2026-12-10"}).json()
    tile = client.post("/api/dashboard/tiles", json={"run_id": run["run_id"]}).json()
    assert tile["kind"] == "aggregate" and tile["last"]["status"] == "complete" and tile["runs"] == 1
    d = client.post("/api/dashboard/refresh").json()
    t = next(x for x in d["tiles"] if x["id"] == tile["id"])
    assert t["runs"] == 2 and t["last"]["run_id"] != run["run_id"] and all(c["delta"] == 0 for c in t["last"]["changes"])
    assert t["last"]["chart"]["figure"]["data"] and t["last"]["chart"]["spec"]["alt_text"]  # the engine's chart rides on the tile
    events = client.get(f"/api/runs/{d['last_refresh_run_id']}/events").text
    assert '"state": "complete"' in events and "Re-running" in events
    assert client.delete(f"/api/dashboard/tiles/{tile['id']}").status_code == 200
    assert tile["id"] not in {x["id"] for x in client.get("/api/dashboard").json()["tiles"]}


def test_pin_refuses_runs_without_replay(client):
    r = client.post("/api/dashboard/tiles", json={"run_id": "00000000-0000-0000-0000-000000000000"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "RUN_NOT_PINNABLE"


def test_failed_tile_is_recorded_and_others_still_run(client):
    ds = client.post("/api/datasets", files={"file": ("dash2.csv", CSV, "text/csv")}).json()
    runs = [client.post("/api/analyses", json={"dataset_id": ds["id"], "question": q, "as_of": "2026-12-10"}).json() for q in
            ("net sales by region", "net sales by channel")]
    tiles = [client.post("/api/dashboard/tiles", json={"run_id": r["run_id"]}).json() for r in runs]
    r = client.post(f"/api/datasets/{ds['id']}/transforms", json={"operation": "rename", "args": {"mapping": {"region": "zone"}}})
    assert r.status_code == 200, r.text
    d = {t["id"]: t for t in client.post("/api/dashboard/refresh").json()["tiles"]}
    broken, fine = d[tiles[0]["id"]]["last"], d[tiles[1]["id"]]["last"]
    assert broken["status"] == "failed" and broken["error"]["code"] and broken["changes"] is None
    assert fine["status"] == "complete" and fine["changes"]


def test_sql_tile_tracks_one_column_and_numeric_keys():
    one = {"kind": "sql", "result": {"columns": ["n"], "rows": [{"n": 41}]}}
    assert tile_values(one) == {"row 1 · n": 41.0}  # a lone count is still tracked, so a change is never shown as "no change"
    numeric_key = {"kind": "sql", "result": {"columns": ["year", "total"], "rows": [{"year": 2026, "total": 5}]}}
    assert tile_values(numeric_key) == {"row 1 · year": 2026.0, "row 1 · total": 5.0}


PV = ("invoice_date,item,qty,gross_amount_inr\n" + "".join(f"2026-0{1 + i % 6}-10,{['tea', 'rice', 'oil'][i % 3]},{1 + i % 4},{(1 + i % 4) * (50 + i % 3 * 10 + (i % 6 >= 3) * 5)}\n"
                                                         for i in range(90))).encode()


def test_price_volume_tile_replays(client):
    ds = client.post("/api/datasets", files={"file": ("pv.csv", PV, "text/csv")}).json()
    run = client.post("/api/analyses/decompose", json={"dataset_id": ds["id"], "item": "item", "qty": "qty", "revenue": "gross_amount_inr",
                                                       "base": ["2026-01-01", "2026-04-01"], "current": ["2026-04-01", "2026-07-01"]})
    assert run.status_code == 200, run.text
    tile = client.post("/api/dashboard/tiles", json={"run_id": run.json()["run_id"]}).json()
    assert tile["kind"] == "decomposition" and tile["last"]["values"]["change"] == run.json()["result"]["totals"]["change"]
    t = next(x for x in client.post("/api/dashboard/refresh").json()["tiles"] if x["id"] == tile["id"])
    assert t["last"]["status"] == "complete" and all(c["delta"] == 0 for c in t["last"]["changes"])


def test_unpin_can_be_undone_with_its_history_and_place(client):
    ds = client.post("/api/datasets", files={"file": ("undo.csv", CSV, "text/csv")}).json()["id"]
    for q in ("net sales by region", "net sales by channel"):
        run = client.post("/api/analyses", json={"dataset_id": ds, "question": q}).json()
        assert client.post("/api/dashboard/tiles", json={"run_id": run["run_id"]}).status_code == 200
    client.post("/api/dashboard/refresh")
    before = client.get("/api/dashboard").json()["tiles"]
    first = next(t for t in before if t["dataset_id"] == ds)
    client.delete(f"/api/dashboard/tiles/{first['id']}")
    assert first["id"] not in [t["id"] for t in client.get("/api/dashboard").json()["tiles"]]
    assert client.post(f"/api/dashboard/tiles/{first['id']}/restore").status_code == 200
    assert client.get("/api/dashboard").json()["tiles"] == before and first["runs"] == 2
    assert client.post(f"/api/dashboard/tiles/{first['id']}/restore").status_code == 404  # only once
