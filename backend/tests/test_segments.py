"""Customer groups: who is best, new, at risk or lost, checked against customers made to be exactly that."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from ciara.main import app

END = date(2026, 11, 30)


def customer(cid: str, ago: list[int], value: int) -> list[dict]:
    return [{"customer_id": cid, "invoice_date": (END - timedelta(days=a)).isoformat(), "gross_amount_inr": value, "discount_inr": 0} for a in ago]


def shop() -> list[dict]:
    out = []
    for i in range(10):
        out += customer(f"BEST{i}", [i % 3 + 30 * k for k in range(10)], 1000)      # often, a lot, this week
        out += customer(f"NEW{i}", [4 + i % 3], 200)                                 # once, this week
        out += customer(f"REG{i}", [60 + i, 90 + i, 120 + i], 300)                   # in the middle
        out += customer(f"RISK{i}", [200 + i + 30 * k for k in range(8)], 900)       # often and a lot, then silence
        out += customer(f"GONE{i}", [420 + i], 150)                                  # once, long ago
    return [{"invoice_no": f"INV{n:05d}", **r} for n, r in enumerate(out)]


def upload(c, name, rows):
    text = ",".join(rows[0]) + "\n" + "".join(",".join(map(str, r.values())) + "\n" for r in rows)
    r = c.post("/api/datasets", files={"file": (name, text.encode(), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        yield c, upload(c, "shop.csv", shop())


def ask(c, i, q):
    return c.post("/api/analyses", json={"dataset_id": i, "question": q, "as_of": "2026-12-10"})


def table(run) -> dict:
    _, mid, _ = run["result"]["columns"]
    return {r["customer_group"]: r[mid] for r in run["result"]["rows"]}


def test_each_kind_of_customer_lands_in_its_group(api):
    out = ask(*api, "who are my best customers?").json()
    assert table(out) == {"Best": 10, "Regular": 10, "New": 10, "At risk": 10, "Lost": 10}
    money = out["more"][0]
    assert table(money) == {"Best": 100_000, "Regular": 9_000, "New": 2_000, "At risk": 72_000, "Lost": 1_500}
    assert "20.0% of all customers and bring 54.2% of Net sales" in out["sentence"]  # 100,000 of 184,500
    for run in (out, money):
        assert run["errors"] == [] and all(run["checks"].values()) and run["report_url"]
    assert "BEST0" not in str(out)  # no customer is named


@pytest.mark.parametrize("q", ["customer groups", "which customers am I losing?", "show customers at risk", "segment my customers", "RFM analysis"])
def test_ways_of_asking(api, q):
    assert ask(*api, q).json()["result"]["columns"][0] == "customer_group"


def test_other_customer_questions_stay_as_they_were(api):
    for q in ("top 5 customers", "customers by customer_id", "who buys again?"):
        r = ask(*api, q).json()
        assert "customer_group" not in str(r.get("result", {}).get("columns"))


def test_both_parts_pin_and_replay(api):
    c, i = api
    out = ask(c, i, "customer groups").json()
    for run in (out, out["more"][0]):
        r = c.post("/api/dashboard/tiles", json={"run_id": run["run_id"]})
        assert r.status_code == 200, r.text


def test_nobody_inside_the_usual_wait_is_called_lost(api):
    """Everyone buys every 30 days, so the least recent fifth is only days behind the rest."""
    rows = [x for n in range(40) for x in customer(f"C{n:03d}", [n % 28 + 30 * k for k in range(4 + n % 3)], 100 + n)]
    i = upload(api[0], "steady.csv", [{"invoice_no": f"S{n:05d}", **r} for n, r in enumerate(rows)])
    assert not {"At risk", "Lost"} & set(table(ask(api[0], i, "customer groups").json()))


def test_files_that_cannot_give_groups(api):
    c = api[0]
    few = upload(c, "few.csv", [{"invoice_no": f"F{n}", **r} for n, r in enumerate(x for k in range(5) for x in customer(f"C{k}", [k, k + 9], 100 + k))])
    r = ask(c, few, "customer groups")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "SAMPLE_TOO_SMALL"
    plain = upload(c, "cities.csv", [{"city": ["Pune", "Surat"][n % 2], "visits": n} for n in range(50)])
    note = ask(c, plain, "customer groups").json()
    assert note["kind"] == "note" and "no customer column" in note["lines"][0]
