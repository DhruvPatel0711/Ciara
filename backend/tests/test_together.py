"""X6b: a full analysis ends with one statistical chart, only when the data supports it, and tools ask for what they cannot know."""

import random

import pytest
from fastapi.testclient import TestClient

from ciara.engine.evidence import fmt
from ciara.main import app

rng = random.Random(3)
RIDES = [{"ride_no": f"R{i:05d}", "zone": ["North", "South", "East"][i % 3], "distance_km": (d := round(rng.uniform(1, 30), 1)),
          "fare_inr": round(40 + 14 * d + rng.gauss(0, 60)), "rating": rng.randint(1, 5)} for i in range(600)]
SHOPS = [{"visit_no": f"V{i:05d}", "town": (t := ["Pune", "Agra", "Goa"][i % 3]), "bill_inr": round({"Pune": 900, "Agra": 500, "Goa": 700}[t] + rng.gauss(0, 60))} for i in range(600)]


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        def up(name, rows):
            text = ",".join(rows[0]) + "\n" + "".join(",".join(map(str, r.values())) + "\n" for r in rows)
            return c.post("/api/datasets", files={"file": (name, text.encode(), "text/csv")}).json()["id"]
        yield c, {"rides": up("rides.csv", RIDES), "shops": up("shops.csv", SHOPS)}


def report(api, file):
    c, ids = api
    r = c.post("/api/analyses", json={"dataset_id": ids[file], "question": "give me a full report", "as_of": "2026-12-10"})
    assert r.status_code == 200, r.text
    return r.json()


def test_two_numbers_that_move_together_get_one_chart_and_a_plain_conclusion(api):
    last = report(api, "rides")["more"][-1]
    assert last["answers"] == "What moves together" and last["method"] == "correlation" and not last["errors"]
    assert {last["result"]["effect"]["kind"]} == {"pearson_r"} and "usually higher too" in last["plain"] and not any(ch.isdigit() for ch in last["plain"])
    steps = last["result"]["describe"]
    assert len(steps) == 5 and sum(s["n"] for s in steps) == 600 and last["chart"]["spec"]["mark"] == "boxplot"
    assert [s["median"] for s in steps] == sorted(s["median"] for s in steps)
    page = api[0].get(last["report_url"])
    assert page.status_code == 200 and "In plain words" in page.text


def test_an_amount_and_its_own_price_are_not_a_finding(api):
    c, _ = api
    rows = [{"bill_no": f"B{i:05d}", "shop": ["A1", "B2"][i % 2], "unit_price_inr": (p := rng.randint(50, 900)), "qty": (q := rng.randint(1, 9)), "gross_amount_inr": p * q} for i in range(500)]
    text = ",".join(rows[0]) + "\n" + "".join(",".join(map(str, r.values())) + "\n" for r in rows)
    i = c.post("/api/datasets", files={"file": ("bills.csv", text.encode(), "text/csv")}).json()["id"]
    out = report((c, {"bills": i}), "bills")
    assert all(m["kind"] == "aggregate" for m in out["more"]) and any("No two numbers" in x for x in out["about"])


def test_without_such_a_pair_a_real_difference_between_groups_is_shown(api):
    last = report(api, "shops")["more"][-1]
    assert last["answers"] == "Where the groups really differ" and "really differs by town" in last["plain"]


def test_a_tool_asks_in_plain_words(api):
    c, ids = api
    said = c.post("/api/analyses/cohort", json={"dataset_id": ids["rides"]}).json()["detail"]["message"]
    assert "customers" in said and "_key" not in said
    said = c.post("/api/analyses/cohort", json={"dataset_id": ids["rides"], "customer": "ride_no"}).json()["detail"]["message"]
    assert said.startswith("This file has no date column")


def test_a_rounded_number_keeps_its_whole_part():
    assert [fmt(x, "num") for x in (1.999, 12.5, -0.996, 100000)] == ["2", "12.50", "-1", "1,00,000"]
