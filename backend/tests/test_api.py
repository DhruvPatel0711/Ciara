import os
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["STORAGE_DIR"] = str(TMP / "storage")

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ciara.agent.graph import build_graph
from ciara.main import app
from ciara.tools.schemas import PlanStep, validate_step

CSV = b"invoice_no,region,amount\nA1,North,100.5\nA2,South,\nA3,North,250\n"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    assert client.get("/api/health").json()["db"] == "ok"


def test_upload_profiles_csv(client):
    r = client.post("/api/datasets", files={"file": ("sales.csv", CSV, "text/csv")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["row_count"] == 3
    cols = {c["name"]: c for c in body["profile"]["columns"]}
    assert set(cols) == {"invoice_no", "region", "amount"}
    assert cols["amount"]["null_pct"] == pytest.approx(33.33, abs=0.01)
    assert client.get(f"/api/datasets/{body['id']}/profile").json()["row_count"] == 3


def test_upload_rejects_bad_type_and_fake_xlsx(client):
    assert client.post("/api/datasets", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).json()["detail"]["code"] == "UPLOAD_TYPE_REJECTED"
    assert client.post("/api/datasets", files={"file": ("x.xlsx", b"not a zip", "application/octet-stream")}).json()["detail"]["code"] == "UPLOAD_TYPE_REJECTED"


def test_upload_filename_is_not_a_path(client):
    r = client.post("/api/datasets", files={"file": ("../../evil.csv", CSV, "text/csv")})
    assert r.json()["filename"] == "evil.csv"


def test_tool_args_reject_unknown_fields():
    with pytest.raises(ValidationError):
        validate_step(PlanStep(id="s1", tool="run_stats", purpose="x", args={"method": "welch_t", "table_id": "t", "rm": "-rf"}))


def test_graph_compiles():
    assert {"plan", "execute", "validate", "render"} <= set(build_graph().get_graph().nodes)
