"""X3: the figures behind the Board overview, the work log, row quality, the answer route, shares, gaps and the repeat funnel."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from ciara.db import Dataset, SessionLocal
from ciara.main import app

ROWS = [(f"I{i}", f"2026-0{1 + i % 6}-1{i % 9}", f"C{i % 23:05d}", ["North", "South"][i % 2], 100 + i * 7, i % 5) for i in range(60)]
CSV = ("invoice_no,invoice_date,customer_id,region,gross_amount_inr,discount_inr\n"
       + "".join(",".join(map(str, r)) + "\n" for r in ROWS)).encode()
NET = sum(r[4] - r[5] for r in ROWS)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def ds(client):
    return client.post("/api/datasets", files={"file": ("work.csv", CSV, "text/csv")}).json()["id"]


def ask(client, ds, q="net sales by region"):
    r = client.post("/api/analyses", json={"dataset_id": ds, "question": q, "as_of": "2026-12-10"})
    assert r.status_code == 200, r.text
    return r.json()


def test_overview_adds_up_to_the_file(client, ds):
    o = client.get(f"/api/datasets/{ds}/overview").json()
    assert [m["id"] for m in o["metrics"]] == ["net_sales", "order_count"]
    assert len(o["months"]) == 6 and sum(m["values"]["net_sales"] for m in o["months"]) == pytest.approx(NET)
    assert o["averages"]["net_sales"] == pytest.approx(NET / 6)
    assert sum(w["value"] for w in o["weekdays"]) == pytest.approx(NET)
    assert len(o["days"]) == len({r[1] for r in ROWS})  # only days that have rows
    region = next(g for g in o["groups"] if g["column"] == "region")
    assert sum(r["value"] for r in region["rows"]) == pytest.approx(NET) and sum(r["rows"] for r in region["rows"]) == 60


def test_every_board_card_is_a_question_chat_answers_with_the_same_figures(client, ds):
    o = client.get(f"/api/datasets/{ds}/overview").json()
    assert o["totals"] is None  # it has months to draw
    assert all(o["asks"].values())
    assert {g["column"]: g["ask"] for g in o["groups"]} == {"region": "net sales by region", "customer_id": None}  # "by customer id" reads as a count of customers, so it is not offered
    for q in [*o["asks"].values(), "net sales by region"]:
        assert not ask(client, ds, q)["errors"], q
    region = next(g for g in o["groups"] if g["column"] == "region")
    got = ask(client, ds, region["ask"])["result"]["rows"]
    assert {r["region"]: r["net_sales"] for r in got} == {r["name"]: pytest.approx(r["value"]) for r in region["rows"]}


def test_a_file_with_no_dates_and_no_small_groups_still_gets_a_card(client):
    csv = "note_id,note\n" + "".join(f"N{i:04d},some words number {i}\n" for i in range(80))
    d = client.post("/api/datasets", files={"file": ("notes.csv", csv.encode(), "text/csv")}).json()["id"]
    o = client.get(f"/api/datasets/{d}/overview").json()
    assert not o["months"] and not o["groups"] and list(o["totals"].values()) == [80] and o["asks"]["total"]


def test_a_card_that_no_longer_fits_its_file_says_so(client):
    """Cards made before headerless files were read correctly use the first row's values as column names."""
    d = client.post("/api/datasets", files={"file": ("old_card.csv", CSV, "text/csv")}).json()["id"]
    with SessionLocal() as s:
        row = s.get(Dataset, d)
        row.profile_json = {**row.profile_json, "columns": [{**c, "name": "12 High Street"} if c["name"] == "region" else c for c in row.profile_json["columns"]]}
        s.commit()
    for view in ("overview", "quality"):
        r = client.get(f"/api/datasets/{d}/{view}")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "CARD_OUTDATED" and "High Street" not in r.text


def test_monthly_dates_are_months_not_days(client):
    csv = "customer_id,segment,joined_on\n" + "".join(f"C{i:05d},{['Retail', 'Trade'][i % 2]},2026-{1 + i % 9:02d}-15\n" for i in range(90))
    d = client.post("/api/datasets", files={"file": ("joined.csv", csv.encode(), "text/csv")}).json()["id"]
    o = client.get(f"/api/datasets/{d}/overview").json()
    assert len(o["months"]) == 8 and o["days"] == []  # the same figures are not drawn twice


def test_quality_zones_cover_every_row_and_name_only_columns(client):
    csv = b"a,b,c,d\n1,x,2,y\n2,,3,y\n3,,,\n4,z,5,y\n"
    d = client.post("/api/datasets", files={"file": ("gaps.csv", csv, "text/csv")}).json()["id"]
    q = client.get(f"/api/datasets/{d}/quality").json()
    assert q["rows"] == 4 and sum(z["rows"] for z in q["zones"]) == 4 and q["filled_share"] == pytest.approx(12 / 16)
    low = q["zones"][1]  # 1 of 4 columns filled = 25%, the bottom edge of Low
    assert low["rows"] == 1 and low["examples"] == [{"row": 3, "missing": ["b", "c", "d"]}]
    assert q["columns"][0] == {"name": "b", "filled": 2, "share": 0.5}


def test_shares_only_for_a_metric_that_adds_up(client, ds):
    shares = ask(client, ds)["result"]["metadata"]["shares"]
    assert set(shares) == {"North", "South"} and sum(shares.values()) == pytest.approx(1)
    assert ask(client, ds, "average order value by region")["result"]["metadata"]["shares"] is None


def test_work_counts_questions_not_refreshes(client, ds):
    before = client.get("/api/work").json()
    run = ask(client, ds)
    tile = client.post("/api/dashboard/tiles", json={"run_id": run["run_id"]}).json()
    client.post("/api/dashboard/refresh")
    client.delete(f"/api/dashboard/tiles/{tile['id']}")  # its refreshes stay out of the log after it is gone
    plan = client.post("/api/analyses/plan", json={"dataset_id": ds, "question": "net sales by region", "as_of": "2026-12-10"}).json()
    client.get(f"/api/analyses/{run['run_id']}/report.xlsx")
    w = client.get("/api/work").json()
    assert w["total"] == before["total"] + 2  # one answer, one waiting plan
    assert sum(s["count"] for s in w["states"]) == w["total"] and sum(s["share"] for s in w["states"]) == pytest.approx(1)
    assert w["recent"][0]["id"] == plan["plan_id"] and w["recent"][0]["state"] == "waiting"
    mine = w["recent"][1]
    assert mine["sentence"] == run["sentence"] and mine["ask"] == "net sales by region" and mine["report_url"] == run["report_url"]
    assert abs((datetime.now(UTC) - datetime.fromisoformat(mine["at"])).total_seconds()) < 300  # right zone
    assert all(t["count"] == (t["ticks"][-1] if t["ticks"] else 0) for t in w["tally"])
    assert w["tally"][2]["count"] == before["tally"][2]["count"] + 1 and "work.csv" in w["files"]["Weekly"]["items"]


def test_route_runs_from_the_upload_through_cleaning_to_the_report(client):
    d = client.post("/api/datasets", files={"file": ("route.csv", CSV, "text/csv")}).json()["id"]
    plain = ask(client, d)
    client.post(f"/api/datasets/{d}/transforms", json={"operation": "rename", "args": {"mapping": {"region": "zone"}}})
    cleaned = ask(client, d, "net sales by zone")
    kinds = lambda run: [s["kind"] for s in client.get(f"/api/analyses/{run['run_id']}/route").json()["stops"]]  # noqa: E731
    assert kinds(plain) == ["file", "answer", "report"]  # a step approved later is not on this answer's way
    assert kinds(cleaned) == ["file", "clean", "answer", "report"]
    stops = client.get(f"/api/analyses/{cleaned['run_id']}/route").json()["stops"]
    assert stops[0]["rows"] == 60 and stops[-1]["from"] == [0, 1, 2, 3]
    assert client.get("/api/analyses/nope/route").status_code == 404


def test_compare_gaps_and_repeat_funnel_come_from_the_engine(client, ds):
    r = client.post("/api/analyses/compare", json={"dataset_id": ds, "outcome": "net_sales", "group": "region"}).json()["result"]
    med = {g["region"]: g["median"] for g in r["describe"]}
    assert r["gaps"]["North"]["South"] == pytest.approx(med["South"] - med["North"]) and r["gaps"]["North"]["North"] == 0
    steps = client.post("/api/analyses/cohort", json={"dataset_id": ds, "customer": "customer_id", "date": "invoice_date"}).json()["result"]["repeat"]
    days = {}
    for row in ROWS:
        days.setdefault(row[2], set()).add(row[1])
    assert [s["customers"] for s in steps] == [sum(len(v) >= k for v in days.values()) for k in range(1, len(steps) + 1)]
    assert steps[0]["share_of"][0] == 1 and steps[1]["left"] == steps[1]["customers"] - steps[2]["customers"] and steps[-1]["left"] is None
