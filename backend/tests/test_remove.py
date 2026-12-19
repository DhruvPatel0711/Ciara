"""X6d: deleting a file takes Ciara's copies and everything tied to it, and nothing another file still needs."""

import pytest
from fastapi.testclient import TestClient

from ciara.config import settings
from ciara.main import app

ROWS = "order_no,order_date,customer_id,city,amount_inr\n" + "".join(f"O{i:04d},2026-0{i % 6 + 1}-1{i % 9},C{i % 30:03d},{['Pune', 'Agra', 'Goa'][i % 3]},{100 + i}\n" for i in range(90))


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def up(c, name, text):
    return c.post("/api/datasets", files={"file": (name, text.encode(), "text/csv")}).json()["id"]


def names(c):
    return [d["filename"] for d in c.get("/api/datasets").json()]


def raw():
    return {p.name for p in (settings.storage_dir / "raw").glob("*")}  # no folder before the first upload


def test_a_shared_copy_stays_until_its_last_file_goes(c):
    before = raw()
    a, b = up(c, "del_a.csv", ROWS), up(c, "del_b.csv", ROWS)
    mine = raw() - before
    assert len(mine) == 1 and [d["duplicate"] for d in c.get("/api/datasets").json() if d["filename"].startswith("del_")] == [True, True]
    assert c.delete(f"/api/datasets/{a}").status_code == 200
    assert mine <= raw() and c.get(f"/api/datasets/{b}/overview").status_code == 200  # b still answers
    c.delete(f"/api/datasets/{b}")
    assert not mine & raw() and not {"del_a.csv", "del_b.csv"} & set(names(c))
    assert c.delete(f"/api/datasets/{b}").status_code == 404


def test_everything_tied_to_the_file_goes_and_other_files_stay(c, tmp_path):
    before = raw()
    i, keep = up(c, "tied.csv", ROWS.replace("O0", "P0")), up(c, "people.csv", "customer_id,segment\n" + "".join(f"C{k:03d},{'AB'[k % 2]}\n" for k in range(30)))
    run = c.post("/api/analyses", json={"dataset_id": i, "question": "rows by city"}).json()
    c.post("/api/dashboard/tiles", json={"run_id": run["run_id"]})
    c.put(f"/api/chats/{i}", json={"messages": [{"id": "1"}]})
    c.put(f"/api/datasets/{i}/watch", json={"path": str(tmp_path), "mode": "append"})
    assert any(i in (r["left_dataset_id"], r["right_dataset_id"]) for r in c.post("/api/relationships/infer").json())
    more = c.post(f"/api/datasets/{i}/new-data/preview", files={"file": ("m.csv", (ROWS.splitlines()[0] + "\nX1,2026-06-30,C001,Goa,5\n").encode(), "text/csv")}, data={"mode": "append"}).json()
    assert c.post(f"/api/datasets/{i}/new-data", json={"upload_sha256": more["upload_sha256"], "mode": "append"}).status_code == 200  # a second version
    assert c.delete(f"/api/datasets/{i}").status_code == 200
    assert not any(t["dataset_id"] == i for t in c.get("/api/dashboard").json()["tiles"])
    assert not any(i in (r["left_dataset_id"], r["right_dataset_id"]) for r in c.get("/api/relationships").json())
    assert c.get(f"/api/chats/{i}").json() == {"messages": []} and c.get(f"/api/datasets/{i}/watch").status_code == 404
    assert len(raw() - before) == 1  # only people.csv: the first upload, the added rows and the combined version are gone
    assert c.get(f"/api/datasets/{keep}/overview").status_code == 200 and c.get("/api/work").status_code == 200
    assert tmp_path.exists()
