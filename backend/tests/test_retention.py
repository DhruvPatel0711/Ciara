"""M6: retention removes old runs and unused derived files, never raw uploads or derived files a dataset still reads."""

import os
from pathlib import Path

from fastapi.testclient import TestClient

from ciara.config import settings
from ciara.main import app

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample" / "india_sales.csv"
OLD = 1_000_000_000  # 2001


def test_retention_keeps_live_files():
    with TestClient(app) as c:
        a = c.post("/api/datasets", files={"file": ("a.csv", SAMPLE.read_bytes(), "text/csv")}).json()["id"]
        b = c.post("/api/datasets", files={"file": ("b.csv", SAMPLE.read_bytes(), "text/csv")}).json()["id"]
        union = c.post("/api/datasets/union", json={"dataset_ids": [a, b], "confirmed": {}})
        assert union.status_code == 200, union.text
        run = c.post("/api/analyses/cohort", json={"dataset_id": a}).json()
        storage = settings.storage_dir
        stale = storage / "derived" / "stale.utf8.csv"
        stale.write_text("x\n1\n")
        aged = [stale, storage / "runs" / run["run_id"], *(storage / "derived").glob("union-*.parquet"), *(storage / "raw").rglob("*")]
        for p in aged:
            os.utime(p, (OLD, OLD))

        pv = c.get("/api/retention?days=30").json()
        assert pv["derived_files"] == 1 and pv["runs"] >= 1
        done = c.post("/api/retention", json={"days": 30}).json()
        assert done["derived_files"] == 1
        assert not stale.exists() and not (storage / "runs" / run["run_id"]).exists()
        assert all(p.exists() for p in aged[2:])  # union parquet and raw uploads stay
        assert c.get(f"/api/datasets/{union.json()['id']}/profile").status_code == 200
        assert c.get("/api/retention?days=30").json()["runs"] == 0
