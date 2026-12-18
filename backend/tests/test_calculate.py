"""X4a: one checked calculation for any file. Every figure is recomputed here from the rows, without DuckDB."""

import csv
import io
import random
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import mean

import pytest
from fastapi.testclient import TestClient

from ciara.main import app

AS_OF = "2026-12-10"
rng = random.Random(7)
STATES = [f"S{i:02d}" for i in range(26)] + ["Other"]  # a real group called Other


def customers() -> list[dict]:
    """Like olist_customers_dataset.csv: no money, no dates, a zip code, two ids, 27 uneven states, some cells empty."""
    out = []
    for i in range(3000):
        person = f"u{rng.randrange(2600):05d}"
        out.append({"customer_id": f"c{i:06d}", "customer_unique_id": person, "customer_zip_code_prefix": rng.randrange(10000, 99999),
                    "customer_state": "" if i % 97 == 0 else STATES[min(int(rng.expovariate(0.2)), 26)]})
    return out


def orders() -> list[dict]:
    """Two years of orders ending mid-month, one month with none, a price (never summed) and a score with gaps."""
    out, d = [], date(2025, 1, 1)
    while d <= date(2026, 11, 12):
        if (d.year, d.month) != (2025, 6):
            for _ in range(rng.randrange(1, 4)):
                out.append({"order_id": f"o{len(out):06d}", "order_date": d.isoformat(), "city": rng.choice(["Pune", "Delhi", "Surat"]),
                            "amount_inr": rng.randrange(100, 9000), "unit_price": rng.randrange(10, 90), "score": "" if rng.random() < 0.1 else rng.randrange(1, 6)})
        d += timedelta(days=1)
    return out


CUSTOMERS, ORDERS = customers(), orders()


def upload(c, name: str, rows: list[dict]) -> str:
    f = io.StringIO()
    w = csv.DictWriter(f, rows[0])
    w.writeheader()
    w.writerows(rows)
    r = c.post("/api/datasets", files={"file": (name, f.getvalue().encode(), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        yield c, {"customers": upload(c, "customers.csv", CUSTOMERS), "orders": upload(c, "orders.csv", ORDERS)}


def ask(api, file, **args):
    c, ids = api
    r = c.post("/api/analyses/calculate", json={"dataset_id": ids[file], "as_of": AS_OF, "args": args})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["errors"] == [] and all(out["checks"].values())
    key, mid, _ = out["result"]["columns"]
    return out, {r[key]: r[mid] for r in out["result"]["rows"]}


def refused(api, file, **args) -> str:
    c, ids = api
    r = c.post("/api/analyses/calculate", json={"dataset_id": ids[file], "as_of": AS_OF, "args": args})
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else "SCHEMA"


def test_count_by_group_with_the_rest_and_empty_cells(api):
    gold = Counter(r["customer_state"] for r in CUSTOMERS)
    empty = gold.pop("")
    ranked = sorted(gold.items(), key=lambda kv: (-kv[1], kv[0]))
    out, got = ask(api, "customers", how="count", group_by="customer_state", top=5)
    rest = "All other groups" if "Other" in dict(ranked[:5]) else "Other"
    assert got == {**dict(ranked[:5]), rest: sum(n for _, n in ranked[5:]), "(empty)": empty}
    meta = out["result"]["metadata"]
    assert meta["other"]["groups"] == len(ranked) - 5 and sum(meta["shares"].values()) == pytest.approx(1)
    assert f"{ranked[0][0]} is highest" in out["sentence"] and "₹" not in out["sentence"]


def test_a_group_really_called_other_stays_apart(api):
    out, got = ask(api, "customers", how="count", group_by="customer_state", filters=[{"column": "customer_state", "op": "is", "values": ["other", "S00", "S01", "S02"]}], top=2, sort="asc")
    gold = Counter(r["customer_state"] for r in CUSTOMERS if r["customer_state"] in ("Other", "S00", "S01", "S02"))
    low = sorted(gold.items(), key=lambda kv: (kv[1], kv[0]))
    assert low[0][0] == "Other" or low[1][0] == "Other"
    assert got == {**dict(low[:2]), "All other groups": sum(n for _, n in low[2:])}
    assert f"{low[0][0]} is lowest" in out["sentence"]


def test_distinct_count_of_the_rest_is_counted_not_added_up(api):
    people = defaultdict(set)
    for r in CUSTOMERS:
        people[r["customer_state"]].add(r["customer_unique_id"])
    people.pop("")
    ranked = sorted(people, key=lambda s: (-len(people[s]), s))
    out, got = ask(api, "customers", how="count_distinct", column="customer_unique_id", group_by="customer_state", top=5)
    rest = set().union(*(people[s] for s in ranked[5:]))
    assert got[out["result"]["metadata"]["other"]["label"]] == len(rest) < sum(len(people[s]) for s in ranked[5:])
    assert out["result"]["metadata"]["total"] == len({r["customer_unique_id"] for r in CUSTOMERS}) and out["result"]["metadata"]["shares"] is None


def test_one_number_top_n_and_average(api):
    out, got = ask(api, "customers", how="count")
    assert got == {"All rows": 3000} and out["chart"] is None and out["sentence"] == "Rows in the whole file: 3,000."
    out, got = ask(api, "customers", how="count", group_by="customer_state", top=3, rest="drop")
    assert len(got) == 3 and "3 of 27 groups are named; the rest are left out." in out["sentence"]
    scores = [(r["city"], int(r["score"])) for r in ORDERS if r["score"] != ""]
    out, got = ask(api, "orders", how="avg", column="score", group_by="city")
    assert got == {c: pytest.approx(mean(s for x, s in scores if x == c)) for c in ("Pune", "Delhi", "Surat")}
    assert out["result"]["metadata"]["total"] == pytest.approx(mean(s for _, s in scores))
    assert any(f"{len(ORDERS) - len(scores):,} row(s) have no score" in a for a in out["assumptions"])


def test_filters_and_period(api):
    out, got = ask(api, "orders", how="sum", column="amount_inr", period="last month", filters=[
        {"column": "city", "op": "is_not", "values": [" pune "]}, {"column": "amount_inr", "op": "ge", "values": [1000]}])
    gold = sum(r["amount_inr"] for r in ORDERS if r["order_date"][:7] == "2026-11" and r["city"] != "Pune" and r["amount_inr"] >= 1000)
    assert got == {"Matching rows": gold} and "city is not  pune  and amount inr is at least 1000" in out["sentence"]
    _, got = ask(api, "orders", how="count", filters=[{"column": "order_date", "op": "lt", "values": ["2025-02-01"]}])
    assert got == {"Matching rows": sum(r["order_date"] < "2025-02-01" for r in ORDERS)}
    _, got = ask(api, "orders", how="count", filters=[{"column": "score", "op": "empty"}])
    assert got == {"Matching rows": sum(r["score"] == "" for r in ORDERS)}


def test_over_time_names_gaps_and_the_cut_short_month(api):
    gold = defaultdict(int)
    for r in ORDERS:
        gold[f"{date.fromisoformat(r['order_date']):%b %Y}"] += r["amount_inr"]
    out, got = ask(api, "orders", how="sum", column="amount_inr", grain="month")
    assert got == gold and list(got)[0] == "Jan 2025" and out["chart"]["spec"]["mark"] == "line"
    assert out["result"]["metadata"]["partial"] == ["Nov 2026"]
    full = {k: v for k, v in gold.items() if k != "Nov 2026"}
    assert f"{max(full, key=full.get)} is highest" in out["sentence"] and f"{min(full, key=full.get)} is lowest" in out["sentence"]
    assert any("1 month(s) in between have no rows" in a for a in out["assumptions"])
    out, got = ask(api, "orders", how="count", grain="day")  # 600+ days
    assert out["result"]["metadata"]["grain"] == "week" and sum(got.values()) == len(ORDERS)
    _, got = ask(api, "orders", how="count", grain="weekday")
    assert got == Counter(f"{date.fromisoformat(r['order_date']):%A}" for r in ORDERS)


def test_what_it_refuses(api):
    assert refused(api, "customers", how="sum", column="customer_zip_code_prefix") == "NOT_A_QUANTITY"
    assert refused(api, "customers", how="avg", column="customer_zip_code_prefix") == "NOT_A_QUANTITY"
    assert refused(api, "orders", how="avg", column="order_id") == "NOT_A_QUANTITY"
    assert refused(api, "orders", how="sum", column="unit_price") == "SUM_NOT_MEANINGFUL"
    assert refused(api, "customers", how="count", grain="month") == "COLUMN_NOT_FOUND"
    assert refused(api, "customers", how="count", group_by="nope") == "COLUMN_NOT_FOUND"
    assert refused(api, "orders", how="count", filters=[{"column": "amount_inr", "op": "gt", "values": ["1 OR 1=1"]}]) == "FILTER_INVALID"
    assert refused(api, "orders", how="count", filters=[{"column": "city", "op": "is", "values": ["Mumbai'; DROP TABLE t"]}]) == "NO_ROWS_IN_PERIOD"
    assert refused(api, "orders", how="count", metric="order_count") == "SCHEMA"
    assert refused(api, "orders", how="count", group_by="city", grain="month") == "SCHEMA"


def test_personal_columns_are_only_counted(api):
    c, _ = api
    i = upload(c, "people.csv", [{"email": f"p{n}@example.com", "city": "Pune"} for n in range(120)])
    people = (c, {"people": i})
    assert ask(people, "people", how="count_distinct", column="email")[1] == {"All rows": 120}
    assert refused(people, "people", how="count", group_by="email") == "PII_GROUP_BLOCKED"
    assert refused(people, "people", how="count", filters=[{"column": "email", "op": "is", "values": ["p1@example.com"]}]) == "PII_GROUP_BLOCKED"


def test_unreadable_rows_are_never_counted(api):
    """DuckDB rejects a bad line only when the query reads the column that breaks: a bare count used to include it."""
    c, _ = api
    good = [f"{n},{'Pune' if n % 3 else 'Delhi'},{n * 2}" for n in range(30000)]
    text = "\n".join(["k,city,amount_inr", *good[:25000], "25000,Pune,not a number", *good[25001:]])  # past the reader's type sample
    up = c.post("/api/datasets", files={"file": ("bad_line.csv", text.encode(), "text/csv")}).json()
    files = (c, {"bad": up["id"]})
    assert up["row_count"] == 29999
    assert ask(files, "bad", how="count")[1] == {"All rows": 29999}
    assert ask(files, "bad", how="count", group_by="city")[1] == {"Pune": 19999, "Delhi": 10000}


def test_an_outdated_card_says_so(api):
    from ciara.db import Dataset, SessionLocal

    c, _ = api
    i = upload(c, "stale.csv", [{"city": "Pune", "n": k} for k in range(9)])
    with SessionLocal() as db:
        ds = db.get(Dataset, i)
        ds.profile_json = {**ds.profile_json, "columns": [{**x, "name": "town" if x["name"] == "city" else x["name"]} for x in ds.profile_json["columns"]]}
        db.commit()
    assert refused((c, {"stale": i}), "stale", how="count", group_by="town") == "CARD_OUTDATED"


def test_it_pins_refreshes_and_exports(api):
    c, _ = api
    for args in ({"how": "count", "group_by": "customer_state", "top": 5}, {"how": "count"}):
        out, got = ask(api, "customers", **args)
        tile = c.post("/api/dashboard/tiles", json={"run_id": out["run_id"]})
        assert tile.status_code == 200, tile.text
        assert [v for k, v in tile.json()["last"]["values"].items() if not k.endswith("row_count")] == list(got.values())
        for ext in ("html", "xlsx", "docx"):
            assert c.get(out["report_url"].replace(".html", f".{ext}")).status_code == 200
        c.delete(f"/api/dashboard/tiles/{tile.json()['id']}")
