import pytest
from fastapi.testclient import TestClient

from ciara.api.newdata import tile_columns
from ciara.main import app

HEAD = "invoice_no,invoice_date,region,channel,gross_amount_inr\n"


def csv(n: int, start: int = 0, head: str = HEAD, extra: str = "") -> bytes:
    return (head + "".join(f"I{i},2026-01-{1 + i % 28:02d},{['North', 'South'][i % 2]},{['Store', 'Online'][i % 3 == 0]},{100 + i}{extra}\n"
                           for i in range(start, start + n))).encode()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def upload(client, name: str, data: bytes) -> dict:
    r = client.post("/api/datasets", files={"file": (name, data, "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


def preview(client, ds_id: str, data: bytes, mode: str, name: str = "more.csv"):
    return client.post(f"/api/datasets/{ds_id}/new-data/preview", files={"file": (name, data, "text/csv")}, data={"mode": mode})


def test_tile_columns_reads_metric_and_words():
    card = {"columns": [{"name": c, "role": "timestamp" if c == "invoice_date" else "dimension"} for c in ("region", "channel", "invoice_date", "gross_amount_inr")],
            "candidate_metrics": [{"id": "net_sales", "say": ["net sales"], "columns": ["gross_amount_inr"]}]}
    used = tile_columns({"action": {"action": "aggregate", "question": "net sales by region"}}, card)
    assert used == {"region", "gross_amount_inr", "invoice_date"}  # not channel


def test_same_file_and_append_with_other_columns_are_refused(client):
    ds = upload(client, "nd1.csv", csv(40))
    assert preview(client, ds["id"], csv(40), "append").json()["detail"]["code"] == "NO_NEW_DATA"
    r = preview(client, ds["id"], csv(20, 40, head=HEAD.replace(",channel", "")).replace(b",Store", b"").replace(b",Online", b""), "append")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "SIGNATURE_MISMATCH" and "channel" in r.json()["detail"]["message"]


def test_failing_cleaning_step_blocks_and_changes_nothing(client):
    ds = upload(client, "nd2.csv", csv(40))
    step = client.post(f"/api/datasets/{ds['id']}/transforms", json={"operation": "trim_case", "args": {"columns": ["channel"], "case": "upper"}})
    assert step.status_code == 200, step.text
    no_channel = (HEAD.replace(",channel", "") + "".join(f"J{i},2026-02-01,North,{50 + i}\n" for i in range(40))).encode()
    pv = preview(client, ds["id"], no_channel, "replace").json()
    assert pv["blocked"] and pv["pauses"][0]["code"] == "REPLAY_FAILED", pv
    before = client.get(f"/api/datasets/{ds['id']}/profile").json()
    r = client.post(f"/api/datasets/{ds['id']}/new-data", json={"upload_sha256": pv["upload_sha256"], "mode": "replace"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "REPLAY_FAILED"
    assert client.get(f"/api/datasets/{ds['id']}/profile").json() == before
    assert [s["status"] for s in client.get(f"/api/datasets/{ds['id']}/transforms").json()] == ["applied"]


def test_row_jump_and_new_personal_column_pause(client):
    ds = upload(client, "nd3.csv", csv(40))
    pv = preview(client, ds["id"], csv(100, 40), "append").json()
    assert [p["code"] for p in pv["pauses"]] == ["ROW_COUNT_JUMP"] and pv["rows"]["after"] == 140
    personal = csv(40, 40, head=HEAD.replace("\n", ",email\n"), extra=",someone@mail.com")
    codes = [p["code"] for p in preview(client, ds["id"], personal, "replace").json()["pauses"]]
    assert "NEW_PERSONAL_COLUMN" in codes


def test_apply_refreshes_tiles_and_streams_events(client):
    ds = upload(client, "nd4.csv", csv(40))
    run = client.post("/api/analyses", json={"dataset_id": ds["id"], "question": "net sales by region", "as_of": "2026-12-10"}).json()
    tile = client.post("/api/dashboard/tiles", json={"run_id": run["run_id"]}).json()
    pv = preview(client, ds["id"], csv(10, 35), "append").json()  # 5 overlap rows
    assert pv["rows"]["duplicates"] == 5 and pv["rows"]["added"] == 5 and not pv["pauses"], pv
    r = client.post(f"/api/datasets/{ds['id']}/new-data", json={"upload_sha256": pv["upload_sha256"], "mode": "append"}).json()
    assert r["profile"]["row_count"] == 45 and r["refresh_run_id"]
    assert client.get("/api/dashboard").json()["last_refresh_run_id"] == r["refresh_run_id"]
    events = client.get(f"/api/runs/{r['refresh_run_id']}/events").text
    assert "New data for nd4.csv" in events and '"state": "complete"' in events
    t = next(x for x in client.get("/api/dashboard").json()["tiles"] if x["id"] == tile["id"])
    assert t["runs"] == 2 and t["last"]["status"] == "complete" and any(c["changed"] for c in t["last"]["changes"])
