"""X4g: what asking the user's real files with the AI on showed. Each is rebuilt here on synthetic rows; the AI is faked."""

import pytest
from fastapi.testclient import TestClient

import ciara.api.analyses as analyses
from ciara.db import Dataset, SessionLocal
from ciara.main import app

from test_fourteen_ways import AS_OF, upload
from test_planner import fake

SHOP = [{"invoice_no": f"INV{i:05d}", "invoice_date": f"2025-{i % 12 + 1:02d}-{i % 28 + 1:02d}", "customer_id": f"C{i % 70:04d}", "region": ["North", "South", "East"][i % 3],
         "channel": ["Online", "Store"][i % 2], "category": ["Grocery", "Toys"][i // 2 % 2], "gross_amount_inr": 100 + i % 50} for i in range(600)]
RECIPES = [{"column00": i % 40, "recipe_code": 100 + i % 20, "recipe_name": f"dish {i % 20}", "comment_id": f"sp_{i:05d}_x", "stars": i % 5 + 1,
            "text": f"the sauce was far too salty for my family number {i}"} for i in range(400)]
CALLS = [{"unique_key": 90000 + i, "complaint_type": ["Noise", "Heat", "Parking"][i % 3], "latitude": 40.5 + i / 10000} for i in range(600)]


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        before = {d["id"] for d in c.get("/api/datasets").json()}
        yield c, {n: upload(c, f"{n}.csv", r)["id"] for n, r in (("shop", SHOP), ("recipes", RECIPES), ("calls", CALLS))}
        with SessionLocal() as db:  # 'your file X may have it' looks at every file, so other tests must not find these
            db.query(Dataset).filter(Dataset.id.not_in(before)).delete()
            db.commit()


def ask(api, file, q, code=200):
    c, ids = api
    r = c.post("/api/analyses", json={"dataset_id": ids[file], "question": q, "as_of": AS_OF})
    assert r.status_code == code, (q, r.text[:400])
    return r.json() if code == 200 else r.json()["detail"]


def test_one_outdated_file_does_not_stop_matching(api):
    c, ids = api
    old = upload(c, "old.csv", [{"customer_id": f"C{i:04d}", "name_of_shop": f"s{i}"} for i in range(70)])["id"]
    with SessionLocal() as db:
        ds = db.get(Dataset, old)
        ds.profile_json = {**ds.profile_json, "columns": [{**x, "name": "gone_" + x["name"]} for x in ds.profile_json["columns"]]}
        db.commit()
    assert c.post("/api/relationships/infer").status_code == 200
    assert ask(api, "shop", "match customers with their orders")["kind"] == "note"
    ids["old"] = old
    assert ask(api, "old", "match customers with their orders", 409)["code"] == "CARD_OUTDATED"  # not 'no match found'


def test_two_groups_are_not_two_periods(api):
    out = ask(api, "shop", "average order value online vs store")
    assert out["result"]["columns"][0] == "channel" and {r["channel"] for r in out["result"]["rows"]} == {"Online", "Store"}
    two = ask(api, "shop", "net sales North vs South")
    assert {r["region"]: r["net_sales"] for r in two["result"]["rows"]} == {k: sum(r["gross_amount_inr"] for r in SHOP if r["region"] == k) for k in ("North", "South")}


def test_ready_questions_fit_the_dates_the_file_holds(api):
    c, ids = api
    qs = c.get(f"/api/datasets/{ids['shop']}/profile").json()["ready_questions"]
    assert qs and not any("last quarter" in q for q in qs)  # the file ends in 2025
    for q in ask(api, "shop", "net sales by region only 2030", 422)["options"]:
        assert ask(api, "shop", q)["result"]["rows"], q


def test_no_date_column_is_said_without_the_ai(api, monkeypatch):
    monkeypatch.setattr(analyses, "plan_json", lambda *a, **k: pytest.fail("the AI must not guess a date"))
    for q in ("are we growing?", "which day is busiest?", "only 2026"):
        assert ask(api, "recipes", q)["assumptions"][0].startswith("This file has no date column"), q


def test_default_figure_says_something(api):
    out = ask(api, "recipes", "analyse this")
    assert {r["row_count"] for r in out["result"]["rows"]} and out["result"]["metadata"]["metric"] == "Rows"  # not 1 recipe for each recipe
    assert ask(api, "calls", "analyse this")["result"]["metadata"]["metric"] == "Records"  # a 'unique_key' is not an order
    assert ask(api, "shop", "which product category sold the most?")["result"]["columns"][0] == "category"
    few = ask(api, "shop", "which 2 regions have the fewest customers?")["result"]
    assert len(few["rows"]) == 2 and few["metadata"]["sort"] == "asc" and few["metadata"]["metric"] == "Customers"
    assert ask(api, "calls", "most common complaint type")["result"]["columns"][0] == "complaint_type"


def test_what_people_write_about(api):
    assert "'text'" in ask(api, "recipes", "what do people complain about?")["title"]  # never the comment ids
    out = ask(api, "calls", "what do people complain about?")
    assert {r["complaint_type"]: r["row_count"] for r in out["result"]["rows"]} == {"Noise": 200, "Heat": 200, "Parking": 200}


def test_the_engine_names_what_is_missing_whatever_the_ai_says(api, monkeypatch):
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "clarify", "clarifying_question": "What reviews?"}))
    assert ask(api, "calls", "show recipes")["assumptions"][0].startswith("This file has nothing called 'recipes'. Your file recipes.csv ")
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "calculate", "calc": {"how": "count"}}))
    assert ask(api, "calls", "how many customers do I have?")["assumptions"][0].startswith("This file has nothing called 'customers'. Your file ")
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "calculate", "calc": {"how": "count", "group_by": "region"}}))
    no = ask(api, "calls", "what share comes from each region?", 422)
    assert "shop.csv" in no["message"] and "Planner" not in no["message"] and no["options"]


def test_slips_in_the_ais_plan_are_put_right(api, monkeypatch):
    calc = {"metric": "stars", "how": "avg", "group_by": "recipe_name", "filters": [{"column": "recipe_name", "op": "not_empty", "values": ["x"]}, {"column": "stars", "op": "ge", "values": ["1"]}]}
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "calculate", "calc": calc}))
    out = ask(api, "recipes", "tastiest dish?")
    assert out["result"]["metadata"]["metric"] == "Average stars" and out["result"]["metadata"]["rows_in_scope"] == 400
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "calculate", "calc": {"how": "sum", "column": "column00", "group_by": "recipe_name"}}))
    assert "column00" not in ask(api, "recipes", "tastiest dish?")["sentence"]  # a number without a header is never shown to the AI
    when = {"metric": "net_sales", "filters": [{"column": "invoice_date", "op": "ge", "values": ["2025-06-01 00:01:37"]}]}
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "calculate", "calc": when}))
    assert ask(api, "shop", "takings since early summer?")["result"]["metadata"]["total"] == sum(r["gross_amount_inr"] for r in SHOP if r["invoice_date"] >= "2025-06-01")


def test_codes_are_groups_in_a_comparison(api):
    c, _ = api
    i = upload(c, "trips.csv", [{"payment_type": k % 4 + 1, "fare_amount": 10 + k % 37} for k in range(400)])["id"]
    out = c.post("/api/analyses/compare", json={"dataset_id": i, "outcome": "fare_amount", "group": "payment_type"}).json()
    assert len(out["result"]["describe"]) == 4


def test_the_local_model_cannot_add_what_nobody_asked(api, monkeypatch):
    calc = {"metric": "net_sales", "group_by": "region", "sort": "asc", "top": 2, "rest": "drop", "period": "last month", "filters": [
        {"column": "region", "op": "not_empty", "values": []}, {"column": "channel", "op": "is", "values": ["Store"]}, {"column": "invoice_date", "op": "gt", "values": ["2025-03-04"]}]}

    def local(system, user, schema, **kw):
        return {**{k: None for k in schema["required"]}, "action": "calculate", "calc": dict(calc)}, {"provider": "ollama", "model": "fake-local", "temperature": 0}
    monkeypatch.setattr(analyses, "plan_json", local)
    out = ask(api, "shop", "sabse zyada bikri kahan hui?")["result"]
    assert out["metadata"]["rows_in_scope"] == 600 and out["metadata"]["sort"] == "desc" and len(out["rows"]) == 3
    store = ask(api, "shop", "sabse zyada bikri kahan hui store mein?")["result"]
    assert store["metadata"]["rows_in_scope"] == 300  # said in the question: kept


def test_with_the_ai_off_the_other_file_is_still_named(api):
    no = ask(api, "calls", "how many customers do I have?", 422)
    assert "nothing called 'customers'" in no["message"] and "unavailable" in no["message"] and no["options"]


def test_two_numbers_are_related_not_split(api, monkeypatch):
    c, ids = api
    ids["rides"] = upload(c, "rides.csv", [{"distance": k % 90 + k / 1000, "tip": (k % 90) / 10 + k % 3} for k in range(400)])["id"]
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "calculate", "calc": {"how": "avg", "column": "tip", "group_by": "distance"}}))
    out = ask(api, "rides", "do longer ones pay better?")
    assert out["kind"] == "compare" and out["result"]["effect"]["value"] > 0.5


def test_a_running_total_of_cases_is_not_money(api, monkeypatch):
    from ciara.engine.semantics import name_has, upgrade_card
    assert [n for n in ("total_cases", "total_deaths_per_million", "total_amount", "order_total", "Total", "total_bill", "total_sales") if name_has(n, "currency")] == [
        "total_amount", "order_total", "Total", "total_bill", "total_sales"]
    c, ids = api
    rows = [{"country": ["India", "Peru"][i % 2], "code": ["IND", "PER"][i % 2], "date": f"2021-{i // 56 + 1:02d}-{i // 2 % 28 + 1:02d}", "total_cases": i * 10, "new_cases": 20} for i in range(560)]
    card = upload(c, "covid.csv", rows)
    ids["covid"], card = card["id"], card["profile"]
    assert card["candidate_metrics"] == [] and next(x for x in card["columns"] if x["name"] == "total_cases")["unit"] is None
    assert "₹" not in ask(api, "covid", "analyse this")["sentence"]
    old = {**card, "card_version": 3, "columns": [{**x, "semantic_type": "currency", "unit": "INR"} if x["name"] == "total_cases" else x for x in card["columns"]]}
    assert next(x for x in upgrade_card(old)["columns"] if x["name"] == "total_cases")["semantic_type"] == "quantity"
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "calculate", "calc": {"how": "max", "column": "new_cases", "grain": "month"}}))
    assert ask(api, "covid", "when was the worst month for covid?")["planner"]  # 'covid' is in the file's name; it is not what a row is


def test_values_and_unnamed_columns(api, monkeypatch):
    c, ids = api
    ids["places"] = upload(c, "places.csv", [{"place": f"p{i % 60}" if i % 60 else "shop", "column01": f"k{i:05d}", "size_m": i % 200} for i in range(600)])["id"]
    seen = [x for x in c.get(f"/api/datasets/{ids['places']}/profile").json()["columns"] if x["name"] == "place"][0]
    assert seen["distinct"] == 60
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "calculate", "calc": {"how": "count"}}))
    assert not any("nothing called" in a for a in ask(api, "places", "busy shop numbers")["assumptions"])  # 'shop' is a place in this file, not only the name of shop.csv
    card = c.get(f"/api/datasets/{ids['places']}/profile").json()
    assert card["candidate_metrics"][0]["name"] == "Records" and card["ready_questions"]
    monkeypatch.setattr(analyses, "plan_json", fake({"action": "calculate", "calc": {"metric": "order_count", "group_by": "column01"}}))
    assert len(ask(api, "places", "busy spots overall?")["result"]["rows"]) == 1  # not one group a row
