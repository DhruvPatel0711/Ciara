"""M4: cohort and price/volume runs export HTML, PDF and XLSX reports; the item column cannot be a personal one."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ciara.main import app

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample" / "india_sales.csv"


@pytest.fixture(scope="module")
def ds():
    with TestClient(app) as c:
        up = c.post("/api/datasets", files={"file": ("india_sales.csv", SAMPLE.read_bytes(), "text/csv")})
        yield c, up.json()["id"]


def exports(c, url):
    base = url.removesuffix(".html")
    html = c.get(url)
    assert html.status_code == 200 and "<table>" in html.text
    for ext in ("pdf", "xlsx"):
        r = c.get(f"{base}.{ext}")
        assert r.status_code == 200 and len(r.content) > 500
    return html.text


def test_cohort_report(ds):
    c, i = ds
    r = c.post("/api/analyses/cohort", json={"dataset_id": i}).json()
    assert r["kind"] == "cohort" and r["result"]["rows"]
    assert "Pooled retention" in exports(c, r["report_url"])


def test_decompose_report(ds):
    c, i = ds
    r = c.post("/api/analyses/decompose", json={"dataset_id": i, "item": "category", "qty": "qty", "revenue": "net_sales",
                                                "base": ["2026-01-01", "2026-04-01"], "current": ["2026-04-01", "2026-07-01"]})
    assert r.status_code == 200, r.text
    r = r.json()
    t = r["result"]["totals"]
    assert abs(t["volume"] + t["price"] + t["new"] + t["lost"] - t["change"]) < 0.01
    assert "Bridge from base to current" in exports(c, r["report_url"])


def test_decompose_refuses_personal_item(ds):
    c, _ = ds
    rows = "\n".join(f"2026-0{1 + n % 6}-1{n % 9},{n}@example.com,{1 + n % 3},{100 + n}" for n in range(60))
    up = c.post("/api/datasets", files={"file": ("emails.csv", f"order_date,email,qty,amount_inr\n{rows}\n".encode(), "text/csv")}).json()
    r = c.post("/api/analyses/decompose", json={"dataset_id": up["id"], "item": "email", "qty": "qty", "revenue": "amount_inr",
                                                "base": ["2026-01-01", "2026-04-01"], "current": ["2026-04-01", "2026-07-01"]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "PII_GROUP_BLOCKED"


def test_decompose_refuses_unit_price_as_revenue(ds):
    c, i = ds
    r = c.post("/api/analyses/decompose", json={"dataset_id": i, "item": "category", "qty": "qty", "revenue": "unit_price_inr",
                                                "base": ["2026-01-01", "2026-04-01"], "current": ["2026-04-01", "2026-07-01"]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "METRIC_NOT_ADDITIVE"
