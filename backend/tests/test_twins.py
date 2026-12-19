"""X6c: the same file twice is asked about, never added in silence. Clients that do not ask keep the old behaviour."""

import pytest
from fastapi.testclient import TestClient

from ciara.main import app

ROWS = "order_no,city,amount_inr\n" + "".join(f"O{i},{['Pune', 'Agra'][i % 2]},{100 + i}\n" for i in range(40))


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def send(c, name, text, **params):
    return c.post("/api/datasets", params=params, files={"file": (name, text.encode(), "text/csv")})


def test_same_contents_then_same_name(client):
    first = send(client, "twins.csv", ROWS, check=True)
    assert first.status_code == 200
    count = len(client.get("/api/datasets").json())
    again = send(client, "another name.csv", ROWS, check=True)
    d = again.json()["twin"]
    assert again.status_code == 200 and "id" not in again.json() and d["code"] == "SAME_FILE" and d["existing"]["id"] == first.json()["id"] and not d["can_update"]
    assert len(client.get("/api/datasets").json()) == count  # nothing was added

    both = client.post("/api/datasets/keep", json={"upload_sha256": d["upload_sha256"], "filename": d["filename"]})
    assert both.status_code == 200 and both.json()["filename"] == "another name.csv" and both.json()["id"] != first.json()["id"]

    newer = send(client, "twins.csv", ROWS + "O99,Goa,5\n", check=True).json()["twin"]
    assert newer["code"] == "SAME_NAME" and newer["can_update"]
    done = client.post(f"/api/datasets/{first.json()['id']}/new-data", json={"upload_sha256": newer["upload_sha256"], "mode": "replace"})
    assert done.status_code == 200 and done.json()["profile"]["row_count"] == 41


def test_without_check_a_second_copy_is_added(client):
    assert send(client, "twins.csv", ROWS).status_code == 200
    assert client.post("/api/datasets/keep", json={"upload_sha256": "0" * 64, "filename": "x.csv"}).status_code == 404
