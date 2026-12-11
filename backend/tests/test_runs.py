import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ciara.main import app

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample" / "india_sales.csv"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def states(client, run_id: str) -> list[dict]:
    with client.stream("GET", f"/api/runs/{run_id}/events") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        return [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]


def test_upload_then_plan_events_in_order(client, monkeypatch):
    from ciara.api import datasets
    monkeypatch.setattr(datasets, "PREVIEW_MB", 0)  # big-file path: preview now, full card in the background with progress
    up = client.post("/api/datasets", files={"file": ("india_sales.csv", SAMPLE.read_bytes(), "text/csv")}).json()
    ev = states(client, up["run_id"])
    assert [e["state"] for e in ev][:2] == ["queued", "profiling"] and ev[-1]["state"] == "complete"
    pct = [e["pct"] for e in ev if e["state"] == "profiling"]
    assert pct == sorted(pct) and pct[-1] == 100

    plan = client.post("/api/analyses/plan", json={"dataset_id": up["id"], "question": "net sales by region"}).json()
    edited = client.post(f"/api/analyses/plans/{plan['plan_id']}/edit", json={"question": "net sales by channel"}).json()
    assert edited["replaces"] == plan["plan_id"] and "channel" in edited["steps"][0]
    assert [e["state"] for e in states(client, plan["plan_id"])] == ["queued", "waiting_for_user", "cancelled"]
    assert client.post(f"/api/analyses/plans/{plan['plan_id']}/approve").status_code == 409  # the edited plan is closed

    run = client.post(f"/api/analyses/plans/{edited['plan_id']}/approve").json()
    ev = states(client, edited["plan_id"])
    assert [e["state"] for e in ev] == ["queued", "waiting_for_user", "running", "validating", "complete"]
    assert ev[-1]["message"] == run["run_id"]


def test_edit_rejects_sql_for_a_rules_plan_and_unknown_run_is_404(client):
    up = client.post("/api/datasets", files={"file": ("india_sales.csv", SAMPLE.read_bytes(), "text/csv")}).json()
    plan = client.post("/api/analyses/plan", json={"dataset_id": up["id"], "question": "net sales by region"}).json()
    r = client.post(f"/api/analyses/plans/{plan['plan_id']}/edit", json={"sql": "SELECT 1"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "PLAN_EDIT_INVALID"
    assert client.get("/api/runs/nope/events").status_code == 404
