"""P3: compare endpoint on the sample sales file: routing, bound sentence, chart = table, refusals."""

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


def cmp(c, ds_id, outcome, group):
    return c.post("/api/analyses/compare", json={"dataset_id": ds_id, "outcome": outcome, "group": group})


def test_two_groups_skewed_money(ds):
    c, i = ds
    r = cmp(c, i, "net_sales", "channel").json()
    assert r["method"] == "mann_whitney" and r["errors"] == [] and r["unit"] == "INR"
    assert "₹" in r["sentence"] and "not a cause" in r["sentence"] or "no clear difference" in r["sentence"]
    assert r["chart"]["spec"]["mark"] == "boxplot" and r["chart"]["spec"]["alt_text"]


def test_many_groups_with_posthoc(ds):
    c, i = ds
    r = cmp(c, i, "net_sales", "region").json()
    assert r["method"] in ("kruskal_wallis", "welch_anova") and len(r["result"]["posthoc"]) == 6 and r["errors"] == []
    assert "Holm" in r["sentence"]


def test_category_vs_category_and_numeric_pair(ds):
    c, i = ds
    chi = cmp(c, i, "channel", "region").json()
    assert chi["method"] == "chi_square" and chi["chart"] is None and chi["errors"] == [] and chi["unit"] is None
    cor = cmp(c, i, "gross_amount_inr", "qty").json()
    assert cor["method"] in ("correlation", "kruskal_wallis", "welch_anova")


def test_refusals(ds):
    c, i = ds
    assert cmp(c, i, "net_sales", "invoice_no").json()["detail"]["code"] == "GROUP_IS_ID"
    assert cmp(c, i, "net_sales", "city").status_code == 200  # 9 cities: fine
    assert cmp(c, i, "profit", "region").json()["detail"]["code"] == "METRIC_UNDEFINED"


def test_compare_reports_export(ds):
    from html import escape

    c, i = ds
    for outcome, group in [("net_sales", "region"), ("channel", "region")]:
        r = cmp(c, i, outcome, group).json()
        base = r["report_url"].removesuffix(".html")
        page = c.get(r["report_url"])
        assert page.status_code == 200 and escape(r["sentence"]) in page.text
        assert c.get(base + ".pdf").content.startswith(b"%PDF")
        assert c.get(base + ".xlsx").status_code == 200


def test_zero_in_a_range_sentence_is_backed_by_its_assertion():
    from ciara.engine.evidence import validate_claim
    text = "The range includes zero: no clear difference."
    claim = {"bindings": [], "assertions": [{"op": "includes_zero", "lo": "/derived/lo", "hi": "/derived/hi"}]}
    assert validate_claim(text, [], claim, {"derived": {"lo": -1.5, "hi": 2.0}}) == []
    assert validate_claim(text, [], {"bindings": [], "assertions": []}, {})[0]["code"] == "CLAIM_EVIDENCE_MISMATCH"  # no assertion: unbound
    wrong = validate_claim(text, [], claim, {"derived": {"lo": 0.5, "hi": 2.0}})  # the range does not include zero
    assert [e["code"] for e in wrong] == ["CLAIM_UNSUPPORTED_COMPARATIVE"]
