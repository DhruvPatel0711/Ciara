"""P2: relationship discovery and the safe-join gate on related sample files."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ciara.engine.semantics import additivity
from ciara.main import app

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "sample"


@pytest.fixture(scope="module")
def rels():
    with TestClient(app) as c:
        for f in ("india_sales.csv", "customers.csv", "promotions.csv"):
            assert c.post("/api/datasets", files={"file": (f, (SAMPLES / f).read_bytes(), "text/csv")}).status_code == 200
        found = c.post("/api/relationships/infer").json()
        yield c, {(r["left_filename"], r["right_filename"], r["left_column"]): r for r in found}


def test_customers_many_to_one_with_unmatched(rels):
    c, found = rels
    r = found[("india_sales.csv", "customers.csv", "customer_id")]
    assert r["cardinality"] == "many_to_one" and r["confidence"] >= 0.85
    assert r["evidence"]["overlap"] == 840 and len(r["evidence"]["unmatched_left_examples"]) == 5
    pv = c.post(f"/api/relationships/{r['id']}/preview").json()
    assert pv["rows_before"] == pv["rows_after"] == 3000 and pv["unmatched_left_rows"] == 79 and pv["guards"] == []
    assert all(t["before"] == t["after"] for t in pv["totals"])
    assert c.post(f"/api/relationships/{r['id']}/approve", json={}).json()["approved"] is True


def test_promotions_join_is_blocked_until_overridden(rels):
    c, found = rels
    r = found[("india_sales.csv", "promotions.csv", "invoice_no")]
    assert r["cardinality"] == "one_to_many"
    pv = c.post(f"/api/relationships/{r['id']}/preview").json()
    assert pv["rows_after"] > pv["rows_before"] and pv["guards"][0]["code"] == "JOIN_MULTIPLIES_MEASURE"
    gross = next(t for t in pv["totals"] if t["measure"] == "gross_amount_inr")
    assert gross["after"] > gross["before"]
    blocked = c.post(f"/api/relationships/{r['id']}/approve", json={})
    assert blocked.status_code == 422 and blocked.json()["detail"]["code"] == "JOIN_MULTIPLIES_MEASURE"
    ok = c.post(f"/api/relationships/{r['id']}/approve", json={"overrides": ["JOIN_MULTIPLIES_MEASURE"]})
    assert ok.json()["approved"] is True


def test_reinfer_keeps_approved(rels):
    c, _ = rels
    again = c.post("/api/relationships/infer").json()  # other test files share this DB, so more candidates may exist
    kept = {(r["left_filename"], r["right_filename"]) for r in again if r["approved"]}
    assert kept == {("india_sales.csv", "customers.csv"), ("india_sales.csv", "promotions.csv")}


def test_prices_are_not_additive():
    assert additivity("currency", "unit_price_inr") == "non_additive"
    assert additivity("currency", "gross_amount_inr") == "additive"


def test_shared_dimension_is_not_a_relationship(rels):
    c, found = rels
    up = c.post("/api/datasets", files={"file": ("other_sales.csv", (SAMPLES / "india_sales.csv").read_bytes()[:20000], "text/csv")})
    assert up.status_code == 200
    again = c.post("/api/relationships/infer").json()
    pairs = {(r["left_filename"], r["right_filename"], r["left_column"]) for r in again}
    assert not any(col == "region" for *_, col in pairs)


def test_question_by_related_column_uses_safe_join(rels):
    c, found = rels
    sales_id = found[("india_sales.csv", "customers.csv", "customer_id")]["left_dataset_id"]
    q = {"dataset_id": sales_id, "question": "net sales by segment", "as_of": "2026-12-10"}
    r = c.post("/api/analyses", json=q)
    assert r.status_code == 200, r.text
    body = r.json()
    groups = {row["segment"]: row["net_sales"] for row in body["result"]["rows"]}
    assert set(groups) == {"Retail", "Wholesale", "Corporate", "(not matched)"}
    assert body["result"]["metadata"]["reconciled"] and all(body["checks"].values())
    assert any("customers.csv" in a for a in body["assumptions"]) and any("79 row(s)" in a for a in body["assumptions"])
    # the joined total equals the unjoined total: nothing was double-counted
    whole = c.post("/api/analyses", json={**q, "question": "net sales by region"}).json()
    assert body["result"]["metadata"]["total"] == pytest.approx(whole["result"]["metadata"]["total"])


def test_question_by_one_to_many_column_is_refused(rels):
    c, found = rels
    sales_id = found[("india_sales.csv", "promotions.csv", "invoice_no")]["left_dataset_id"]
    r = c.post("/api/analyses", json={"dataset_id": sales_id, "question": "net sales by promo_code", "as_of": "2026-12-10"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "JOIN_MULTIPLIES_MEASURE"


def test_compare_by_related_column(rels):
    c, found = rels
    sales_id = found[("india_sales.csv", "customers.csv", "customer_id")]["left_dataset_id"]
    r = c.post("/api/analyses/compare", json={"dataset_id": sales_id, "outcome": "net_sales", "group": "segment"}).json()
    assert r["method"] in ("kruskal_wallis", "welch_anova") and r["errors"] == []
