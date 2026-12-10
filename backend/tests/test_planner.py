"""LLM planner with a fake model: what is sent (no cell values), validation, and dispatch to engine actions."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import ciara.api.analyses as analyses
from ciara.main import app

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample" / "india_sales.csv"
SENT: list[str] = []


def fake(reply: dict):
    def call(system, user, schema, **kw):
        SENT.append(user)
        base = {k: None for k in schema["required"]}
        return {**base, **reply}, {"provider": "groq", "model": "fake-model", "temperature": 0}
    return call


@pytest.fixture(scope="module")
def ds():
    with TestClient(app) as c:
        yield c, c.post("/api/datasets", files={"file": ("india_sales.csv", SAMPLE.read_bytes(), "text/csv")}).json()["id"]


def ask(c, i, q):
    return c.post("/api/analyses", json={"dataset_id": i, "question": q, "as_of": "2026-12-10"})


def test_rules_answer_without_the_planner(ds, monkeypatch):
    c, i = ds
    monkeypatch.setattr(analyses, "plan_json", lambda *a: pytest.fail("planner must not run"))
    assert ask(c, i, "net sales by region last quarter").json()["planner"] is None


def test_planner_aggregate_and_what_was_sent(ds, monkeypatch):
    c, i = ds
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "aggregate", "metric": "net_sales", "group_by": "channel", "period": "all"}))
    r = ask(c, i, "how much did each sales channel bring in overall?").json()
    assert r["kind"] == "aggregate" and r["planner"]["action"] == "aggregate" and r["result"]["columns"][0] == "channel"
    sent = SENT[-1]
    assert '"top_values"' not in sent and "preview" not in sent and "North" not in sent and "INV0" not in sent
    assert '"invoice_date"' in sent and r["planner"]["envelope"]["sent"]["cell_values"] is False


def test_planner_compare(ds, monkeypatch):
    c, i = ds
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "compare", "outcome": "net_sales", "group": "category"}))
    r = ask(c, i, "do product categories differ in what customers spend?").json()
    assert r["kind"] == "compare" and r["method"] in ("kruskal_wallis", "welch_anova") and r["errors"] == []


def test_planner_sql_is_gated_and_runs(ds, monkeypatch):
    c, i = ds
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "sql", "sql": "SELECT city, count(*) AS invoices FROM t GROUP BY city ORDER BY 2 DESC", "purpose": "invoices per city"}))
    r = ask(c, i, "which cities have the most invoices?").json()
    assert r["kind"] == "sql" and r["sentence"] is None and len(r["result"]["rows"]) == 12
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "sql", "sql": "SELECT * FROM read_csv('C:/secret.csv')"}))
    bad = ask(c, i, "show me everything in the secret file")
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "SQL_POLICY_DENIED"


def test_planner_invented_column_and_clarify(ds, monkeypatch):
    c, i = ds
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "compare", "outcome": "profit", "group": "region"}))
    assert ask(c, i, "is profit different by region?").json()["detail"]["code"] == "PLAN_SCHEMA_INVALID"
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "clarify", "clarifying_question": "Which year do you mean?"}))
    r = ask(c, i, "how were sales in that period?").json()
    assert r["detail"] == {"code": "NEEDS_CLARIFICATION", "message": "Which year do you mean?"}


def test_planner_down_keeps_rules_message(ds):
    c, i = ds  # PLANNER_ENABLED=false in tests behaves like "unavailable"
    r = ask(c, i, "what is the profit by region").json()
    assert r["detail"]["code"] == "METRIC_UNDEFINED" and "unavailable" in r["detail"]["message"]


def test_aggregate_of_unsupported_metric_is_refused_not_rewritten(ds, monkeypatch):
    c, i = ds
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "aggregate", "metric": "order_count", "group_by": "city", "period": "all"}))
    r = ask(c, i, "which cities had the most invoices?").json()
    assert r["detail"]["code"] == "PLAN_SCHEMA_INVALID"  # never silently answered as net sales


def test_ratio_metric_cannot_be_compared_per_row(ds, monkeypatch):
    c, i = ds
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "compare", "outcome": "aov", "group": "channel"}))
    assert ask(c, i, "average order value by channel").json()["detail"]["code"] == "PLAN_SCHEMA_INVALID"
    r = c.post("/api/analyses/compare", json={"dataset_id": i, "outcome": "aov", "group": "channel"}).json()
    assert r["detail"]["code"] == "METRIC_UNDEFINED"
