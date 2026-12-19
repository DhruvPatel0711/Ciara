"""Analyst skills: why a figure moved, whether the move is normal, values that cannot be right, and SQL that runs but misleads."""

import pytest
from fastapi.testclient import TestClient

from ciara.engine.change import usual_range
from ciara.engine.sqltraps import sql_risks
from ciara.main import app

AS_OF = "2026-12-10"
# (month, region, orders, value of each). Year-ago rows are left out, so the comparison is with the month before.
PLAN = [*(("2026-%02d" % m, r, n, v) for m in range(4, 10) for r, n, v in (("North", 10 + m % 3, 100), ("South", 20, 300))),
        ("2026-10", "North", 40, 100), ("2026-10", "South", 40, 300), ("2026-11", "North", 60, 100), ("2026-11", "South", 20, 300)]


def rows() -> list[dict]:
    out = []
    for month, region, n, v in PLAN:
        for k in range(n):
            out.append({"invoice_no": f"INV{len(out):05d}", "invoice_date": f"{month}-{k % 28 + 1:02d}", "region": region,
                        "channel": ["Online", "Store"][k % 2], "gross_amount_inr": v, "discount_inr": 0})
    return out


def upload(c, name, data):
    text = ",".join(data[0]) + "\n" + "".join(",".join(map(str, r.values())) + "\n" for r in data)
    r = c.post("/api/datasets", files={"file": (name, text.encode(), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        yield c, upload(c, "moves.csv", rows())


def ask(api, q):
    r = api[0].post("/api/analyses", json={"dataset_id": api[1], "question": q, "as_of": AS_OF})
    assert r.status_code == 200, r.text[:400]
    return r.json()


def parts(run) -> dict:
    key = run["result"]["columns"][0]
    return {r[key]: r["change"] for r in run["result"]["rows"]}


def test_why_splits_a_total_by_factor_and_group(api):
    out = ask(api, "why did net sales drop last month?")
    made, where = out["more"]
    # Oct 40*100 + 40*300 = 16,000 over 80 orders; Nov 60*100 + 20*300 = 12,000 over 80 orders
    assert parts(made) == {"Number of orders": 0, "Average order value": pytest.approx(-4000)}
    assert where["result"]["columns"][0] == "region" and parts(where) == {"South": -6000, "North": 2000}  # channel moved evenly: not chosen
    assert "South moved most" in where["sentence"] and "other groups moved the other way" in where["sentence"]
    for m in out["more"]:
        assert m["errors"] == [] and all(m["checks"].values()) and m["report_url"] and "cause" not in m["sentence"].lower()


def test_why_splits_a_ratio_into_rate_and_mix(api):
    out = ask(api, "why did average order value drop last month?")
    made, where = out["more"]
    # each region's own order value never moved: the whole fall from 200 to 150 is mix
    assert parts(made) == {"Rates inside each region": pytest.approx(0), "Mix of region": pytest.approx(-50)}
    assert sum(parts(where).values()) == pytest.approx(-50)


def test_split_is_only_for_why_and_can_be_pinned(api):
    assert not ask(api, "net sales change last month").get("more")
    for m in ask(api, "why did net sales drop last month?")["more"]:
        r = api[0].post("/api/dashboard/tiles", json={"run_id": m["run_id"]})
        assert r.status_code == 200, r.text
    recent = api[0].get("/api/work").json()["recent"]
    assert not any(i["question"].startswith("Change in") for i in recent)  # parts of an answer are not questions


def test_usual_range():
    assert usual_range([10, 10, 10], 5) is None and usual_range([10, 10, 10, 10], 5) is None  # too few; never varies
    r = usual_range([90, 110, 90, 110], 100)
    assert r["margin"] > 0 and r["low"] == pytest.approx(100 - 2 * 11.547, abs=0.001) and r["n"] == 4
    assert usual_range([90, 110, 90, 110], 50)["margin"] < 0


def test_change_says_when_a_move_is_not_normal(api):
    assert "inside its usual range" in ask(api, "net sales change last month")["sentence"]
    r = api[0].post("/api/analyses", json={"dataset_id": api[1], "question": "net sales change last month", "as_of": "2026-11-05"}).json()
    assert "outside its usual range" in r["sentence"] and r["errors"] == []  # Oct 16,000 after six months near 7,000


def test_values_that_cannot_be_right(api):
    data = [{"order_no": f"A{i:04d}", "order_date": "2026-05-10", "delivery_date": "2026-05-12", "city": ["Pune", "Surat"][i % 2], "amount_inr": 100 + i % 50} for i in range(200)]
    data[0]["delivery_date"], data[1]["order_date"], data[2]["order_date"] = "2026-05-01", "2027-01-05", "1900-01-01"
    data[3]["city"], data[4]["amount_inr"], data[5]["amount_inr"], data[6]["amount_inr"] = "PUNE", -5, 9999, 9999
    bad = upload(api[0], "odd.csv", data)
    text = " ".join(ask((api[0], bad), "is anything missing or wrong?")["lines"])
    for said in ("delivery date: 2 row(s) come before order date", "order date: 1 row(s) are dated after today", "order date: 1 row(s) hold a date",
                 "amount inr: 1 row(s) are below zero", "amount inr: 2 row(s) are exactly 9999", "city: 1 row(s) write a name another way"):
        assert said in text, (said, text)
    clean = " ".join(ask(api, "is anything missing or wrong?")["lines"])
    assert "row(s)" not in clean


@pytest.mark.parametrize("sql,word", [
    ("SELECT count(*) FROM t WHERE region = NULL", "IS NULL"),
    ("SELECT count(*) FROM t WHERE region NOT IN (SELECT region FROM t WHERE qty > 5)", "NOT IN"),
    ("SELECT avg(amount / qty) FROM t", "ratio"),
    ("SELECT count(*) FROM t WHERE at BETWEEN '2026-01-01' AND '2026-01-31'", "BETWEEN"),
    ("SELECT sum(unit_price) FROM t", "means nothing"),
    ("SELECT sum(a.amount) FROM t a JOIN t b ON a.region = b.region", "more than once"),
])
def test_sql_risks(sql, word):
    card = {"columns": [{"name": n, "physical_type": p, "additive": a} for n, p, a in
                        (("region", "VARCHAR", "non_additive"), ("qty", "BIGINT", "additive"), ("amount", "DOUBLE", "additive"), ("at", "TIMESTAMP", "never"), ("unit_price", "DOUBLE", "non_additive"))]}
    assert len(got := sql_risks(sql, card)) == 1 and word in got[0]
    assert sql_risks("SELECT region, sum(amount) / sum(qty) FROM t WHERE region IS NOT NULL GROUP BY 1", card) == []

