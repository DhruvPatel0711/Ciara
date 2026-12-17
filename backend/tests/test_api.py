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


def test_big_csv_preview_then_full_card(client, monkeypatch):
    from ciara.api import datasets
    monkeypatch.setattr(datasets, "PREVIEW_MB", 0)  # treat any CSV as big
    rows = "".join(f"A{i},{'North' if i % 2 else 'South'},{i},user{i}@mail.com\n" for i in range(2000))
    r = client.post("/api/datasets", files={"file": ("big.csv", ("invoice_no,region,amount,email\n" + rows).encode(), "text/csv")})
    first = r.json()["profile"]
    assert first["stage"] == "preview" and first["row_count_estimated"] and abs(first["row_count"] - 2000) <= 100
    assert len(first["preview"]) == 5 and "@mail.com" not in str(first["preview"])  # personal column masked in stage 1 too
    full = client.get(f"/api/datasets/{r.json()['id']}/profile").json()  # TestClient runs the background task before returning
    assert "stage" not in full and full["row_count"] == 2000


@pytest.mark.parametrize("name", ["messy_workbook.xlsx", "rows.json"])
def test_slow_format_preview_then_full_card(client, monkeypatch, name):
    # W0: a 44 MB workbook held the upload request for 5 minutes; slow formats now answer with the first rows at once
    import json
    from pathlib import Path

    from ciara.api import datasets
    monkeypatch.setattr(datasets, "SLOW_MB", 0)  # treat any workbook or JSON as slow
    body = ((Path(__file__).parents[2] / "data" / "sample" / name).read_bytes() if name.endswith(".xlsx")
            else json.dumps([{"id": i, "region": "North" if i % 2 else "South", "email": f"user{i}@mail.com"} for i in range(50)]).encode())
    r = client.post("/api/datasets", files={"file": (name, body, "application/octet-stream")})
    assert r.status_code == 200, r.text
    first = r.json()["profile"]
    assert first["stage"] == "preview" and first["columns"] and "@mail.com" not in str(first["preview"])
    full = client.get(f"/api/datasets/{r.json()['id']}/profile").json()  # TestClient runs the background task before returning
    assert "stage" not in full and full["row_count"] > 0


def test_zip_of_csv_parts_loads_as_one_file(client):
    # W0 finding 7 (Citi Bike): a month ships as a zip of CSV parts with one header. Parts stack into one dataset;
    # parts with different columns are refused, and so are members that are not data files.
    import io
    import zipfile

    def zipped(members: dict[str, str]) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, text in members.items():
                z.writestr(name, text)
        return buf.getvalue()

    head = "ride_id,member_casual,minutes\n"
    parts = {f"trips_{p}.csv": head + "".join(f"R{p}{i},{'member' if i % 3 else 'casual'},{i}\n" for i in range(20)) for p in (1, 2)}
    r = client.post("/api/datasets", files={"file": ("trips.zip", zipped({**parts, "__MACOSX/._x": "junk"}), "application/zip")})
    assert r.status_code == 200, r.text
    assert r.json()["row_count"] == 40 and [c["name"] for c in r.json()["profile"]["columns"]] == ["ride_id", "member_casual", "minutes"]
    bad = client.post("/api/datasets", files={"file": ("mix.zip", zipped({"a.csv": head + "x,member,1\n", "b.csv": "other\n1\n"}), "application/zip")})
    assert bad.status_code == 415 and bad.json()["detail"]["code"] == "ZIP_MEMBERS_DIFFER"
    exe = client.post("/api/datasets", files={"file": ("x.zip", zipped({"run.exe": "MZ"}), "application/zip")})
    assert exe.status_code == 415 and exe.json()["detail"]["code"] == "UPLOAD_TYPE_REJECTED"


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
