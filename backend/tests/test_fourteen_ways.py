"""X4g: the 14 ways a new user asks, with the AI off. Each gets a useful answer or an honest reply with a way on.
Plus what X4c and X4d add around them: pies, saved chats, refused questions counted, a Board made in words, tool tiles."""

from collections import defaultdict
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from ciara.main import app

AS_OF = "2026-12-10"
CITY, CHANNEL = ["Pune", "Delhi", "Surat", "Agra", "Goa", "Kochi", "Indore", "Nagpur"], ["Online", "Store"]


def sales() -> list[dict]:
    """Four years of days, so a forecast can be tested on; 120 customers who come back; a 0/1 outcome for an A/B test."""
    out, d = [], date(2022, 12, 1)
    while d <= date(2026, 11, 30):
        for k in range(2):
            i = len(out)
            out.append({"invoice_no": f"INV{i:06d}", "invoice_date": d.isoformat(), "customer_id": f"C{(i * 7) % 120:05d}", "city": CITY[(i * 5 + i // 8) % 8],
                        "channel": CHANNEL[(i // 3) % 2], "gross_amount_inr": 500 + (i * 37) % 900 + (300 if d.month in (10, 11) else 0),
                        "rating": i % 5 + 1, "returned": int(i % 9 == 0)})
        d += timedelta(days=1)
    return out


SALES = sales()
PEOPLE = [{"customer_id": f"C{i:05d}", "customer_unique_id": f"P{i % 105:05d}", "state": ["SP", "RJ", "MG"][(i % 105) % 3], "remarks": "" if i % 4 else "late delivery again"}
          for i in range(120)] * 2
REVIEWS = [{"review_no": f"R{i:04d}", "feedback": ["the parcel came late and the box was broken", "lovely colour and a good fit for me", "staff were rude on the phone"][i % 3] + f" {i}"}
           for i in range(90)]


def upload(c, name, rows):
    text = ",".join(rows[0]) + "\n" + "".join(",".join(map(str, r.values())) + "\n" for r in rows)
    r = c.post("/api/datasets", files={"file": (name, text.encode(), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        yield c, {n: upload(c, f"{n}.csv", r) for n, r in (("sales", SALES), ("people", PEOPLE), ("reviews", REVIEWS))}


def ask(api, file, q, after=None, ok=True):
    c, files = api
    r = c.post("/api/analyses", json={"dataset_id": files[file]["id"], "question": q, "as_of": AS_OF, "after": after})
    assert (r.status_code == 200) is ok, (q, r.text[:400])
    out = r.json()
    assert not ok or (not out.get("errors") and all((out.get("checks") or {"": True}).values())), q
    return out if ok else out["detail"]


def table(out) -> dict:
    key, mid, *_ = out["result"]["columns"]
    return {r[key]: r[mid] for r in out["result"]["rows"]}


def total(key, rows=SALES, value="gross_amount_inr"):
    out = defaultdict(int)
    for r in rows:
        out[r[key]] += r[value]
    return dict(out)


def test_1_does_not_know_what_to_ask(api):
    for file in ("sales", "people", "reviews"):
        out = ask(api, file, "analyse this")
        assert out["kind"] == "aggregate" and f"{len({'sales': SALES, 'people': PEOPLE, 'reviews': REVIEWS}[file]):,}"[-3:] in out["about"][0], out["about"]
    out = ask(api, "sales", "run full scale analysis")
    assert table(out) == total("city") and out["more_by"] == "rules"
    for q in ("report", "give me a comprehensive report", "prepare a detailed report of this file", "create a report"):
        assert table(ask(api, "sales", q)) == total("city"), q
    assert [m["answers"] for m in out["more"]] == ["How it changes over time", "How the whole is split"]
    assert [m["chart"]["spec"]["mark"] for m in (out, *out["more"])] == ["bar", "line", "bar"] and out["more"][1]["result"]["metadata"]["chart"] == "pie"  # no shape twice
    assert any("No two numbers" in x for x in out["about"])  # nothing here moves together, and it says so
    assert all(m["errors"] == [] and all(m["checks"].values()) for m in out["more"])
    helped = ask(api, "people", "what can I ask you?")
    assert helped["kind"] == "note" and len(helped["options"]) >= 3
    for q in helped["options"]:
        assert ask(api, "people", q)["kind"] in ("aggregate", "note"), q  # every offered question works


def test_2_to_5_one_number_rank_parts_and_time(api):
    assert table(ask(api, "sales", "how many customers do I have?")) == {"All rows": 120}
    assert table(ask(api, "people", "how many customers do I have?")) == {"All rows": 105}  # people, not ids
    worst = ask(api, "sales", "worst 3 cities")
    assert table(worst) == dict(sorted(total("city").items(), key=lambda kv: kv[1])[:3])
    assert table(ask(api, "sales", "which city sold the most?")) == total("city")
    assert ask(api, "sales", "are we growing?")["result"]["metadata"]["grain"] == "month"
    assert len(table(ask(api, "sales", "which day is busiest?"))) == 7


def test_4_a_pie_only_for_parts_of_a_whole(api):
    out = ask(api, "sales", "pie chart of sales by city")
    meta, got = out["result"]["metadata"], table(out)
    ranked = sorted(total("city").items(), key=lambda kv: -kv[1])
    assert meta["chart"] == "pie" and got == {**dict(ranked[:5]), "Other": sum(v for _, v in ranked[5:])} and sum(meta["shares"].values()) == pytest.approx(1)
    page = api[0].get(out["report_url"]).text
    assert '"type":"pie"' in page and api[0].get(out["report_url"].replace(".html", ".pdf")).status_code == 200
    bars = ask(api, "sales", "make it bars", out["run_id"])
    assert "chart" not in bars["result"]["metadata"] and table(bars) == total("city")  # bars have room for every city
    avg = ask(api, "sales", "average rating by channel as a pie")
    assert "chart" not in avg["result"]["metadata"] and any("does not add up to a whole" in a for a in avg["assumptions"])
    people = ask(api, "people", "customers by state as a pie")  # nobody is in two states here, so people are parts of a whole
    assert people["result"]["metadata"]["chart"] == "pie" and sum(table(people).values()) == 105
    mixed = ask(api, "sales", "customers by city as a pie")  # customers buy in several cities
    assert mixed["result"]["metadata"]["metric"] == "Rows" and any("in more than one group" in a for a in mixed["assumptions"])


def test_6_and_7_why_and_what_next(api):
    out = ask(api, "sales", "why did sales drop?")
    assert "Nov 2026" in out["sentence"] and out["assumptions"][0].startswith("You did not say which month")
    assert "because" not in out["sentence"].lower() and "cause" not in out["sentence"].lower()
    out = ask(api, "sales", "what will I sell next month?")
    assert out["result"]["metadata"]["model"] and "Dec 2026" in str(out["result"]["rows"][-1])
    no = ask(api, "people", "what will I sell next month?", ok=False)
    assert no["code"] == "FORECAST_NOT_SUPPORTED" and no["options"]


def test_8_customers(api):
    out = ask(api, "sales", "who buys again?")
    assert out["kind"] == "cohort" and out["result"]["total_customers"] == 120
    no = ask(api, "people", "who buys again?")
    assert no["kind"] == "note" and "no date column" in no["lines"][0] and "sales.csv" in no["lines"][1]
    assert ask(api, "reviews", "what do people complain about?")["go"] == "tool:codebook"
    assert ask(api, "sales", "what do people complain about?")["lines"] == ["Themes need a column of comments or reviews."]


def test_9_trust(api):
    out = ask(api, "people", "is anything missing or wrong?")
    text = " ".join(out["lines"])
    assert "remarks is empty in 180 rows (75.0%)" in text and "120 row(s) are exact copies" in text
    assert any("No row is an exact copy" in x for x in ask(api, "sales", "are there duplicates?")["lines"])


def test_10_several_files(api):
    out = ask(api, "people", "match customers with their orders")
    assert out["go"] == "links" and any("customer_id" in x for x in out["lines"])


def test_11_follow_ups(api):
    a = ask(api, "sales", "sales by city")
    b = ask(api, "sales", "now by channel", a["run_id"])
    assert table(b) == total("channel")
    c = ask(api, "sales", "only 2026", b["run_id"])
    assert table(c) == total("channel", [r for r in SALES if r["invoice_date"] >= "2026"])
    d = ask(api, "sales", "make it a pie", c["run_id"])
    assert table(d) == table(c) and d["result"]["metadata"]["chart"] == "pie"
    e = ask(api, "sales", "explain that simply", d["run_id"])
    assert d["sentence"] in e["lines"][0]


def test_12_keep_or_share(api):
    c, files = api
    run = ask(api, "sales", "sales by channel")
    before = len(c.get("/api/dashboard").json()["tiles"])
    assert ask(api, "sales", "put this on my dashboard", run["run_id"])["go"] == "board"
    tiles = c.get("/api/dashboard").json()["tiles"]
    assert len(tiles) == before + 1 and tiles[-1]["filename"] == "sales.csv" and tiles[-1]["ask"] == "sales by channel"
    link = ask(api, "sales", "send it to Excel", run["run_id"])["links"][0]
    assert link["url"].endswith(".xlsx") and c.get(link["url"]).status_code == 200
    made = ask(api, "reviews", "make a dashboard for this file")
    mine = [t for t in c.get("/api/dashboard").json()["tiles"] if t["dataset_id"] == files["reviews"]["id"]]
    assert made["go"] == "board" and len(mine) == len(made["lines"]) >= 1
    assert ask(api, "reviews", "make a dashboard for this file")["title"] == "Nothing new to pin"  # never the same card twice
    assert ask(api, "sales", "pin this")["title"] == "Nothing to use yet"


def test_13_messy_typing(api):
    assert table(ask(api, "people", "custmer by stat")) == table(ask(api, "people", "customers by state"))
    out = ask(api, "sales", "show reviews")
    assert out["assumptions"][0].startswith("This file has nothing called 'reviews'. Your file")


def test_14_no_typing(api):
    c, files = api
    for name, f in files.items():
        card = c.get(f"/api/datasets/{f['id']}/profile").json()
        assert card["ready_questions"], name
        for q in card["ready_questions"]:
            assert ask(api, name, q)["kind"] == "aggregate", (name, q)
        o = c.get(f"/api/datasets/{f['id']}/overview").json()
        assert o["metrics"], name  # every file gets a Board card


def test_a_question_back_has_answers_to_press(api):
    no = ask(api, "sales", "net sales by city last year", ok=False)
    assert no["code"] == "PERIOD_AMBIGUOUS" and no["options"] == ["net sales by city last calendar year", "net sales by city last financial year"]
    assert ask(api, "sales", no["options"][0])["result"]["metadata"]["period"]["start"] == "2025-01-01"
    no = ask(api, "sales", "net sales by city Q1 2026", ok=False)
    for q in no["options"]:
        assert ask(api, "sales", q)["kind"] == "aggregate", q


def test_refused_questions_are_counted(api):
    c, _ = api
    failed = lambda: next(s["count"] for s in c.get("/api/work").json()["states"] if s["name"] == "Failed")  # noqa: E731
    n = failed()
    ask(api, "sales", "profit by city", ok=False)
    w = c.get("/api/work").json()
    assert failed() == n + 1 and w["recent"][0]["question"] == "profit by city" and "profit" in w["recent"][0]["problem"]


def test_chats_are_saved_per_file_and_deleted(api):
    c, files = api
    a, b = files["sales"]["id"], files["people"]["id"]
    assert c.get(f"/api/chats/{a}").json() == {"messages": []}
    msgs = [{"id": "1", "role": "user", "text": "sales by city"}, {"id": "2", "role": "run", "run": {"run_id": "x"}}]
    c.put(f"/api/chats/{a}", json={"messages": msgs[:1]})
    c.put(f"/api/chats/{a}", json={"messages": msgs})
    assert c.get(f"/api/chats/{a}").json()["messages"] == msgs and c.get(f"/api/chats/{b}").json()["messages"] == []
    c.delete(f"/api/chats/{a}")
    assert c.get(f"/api/chats/{a}").json() == {"messages": []}
    assert c.put("/api/chats/nope", json={"messages": []}).status_code == 404


def test_tool_answers_pin_and_rest_never_leads_a_tile(api):
    c, files = api
    i = files["sales"]["id"]
    ab = c.post("/api/analyses/bayes_ab", json={"dataset_id": i, "outcome": "returned", "group": "channel"}).json()
    book = c.post("/api/analyses/codebook", json={"dataset_id": files["reviews"]["id"], "column": "feedback", "codes": [{"name": "Late", "keywords": ["late"]}]}).json()
    did = c.post("/api/analyses/did", json={"dataset_id": i, "outcome": "net_sales", "unit": "city", "treated": ["Pune", "Goa"], "start": "2026-01-01"}).json()
    for run in (ab, book, did):
        assert "run_id" in run, run
        t = c.post("/api/dashboard/tiles", json={"run_id": run["run_id"]})
        assert t.status_code == 200, t.text
        assert t.json()["last"]["values"], run["tool"]
    assert next(v for k, v in c.get("/api/dashboard").json()["tiles"][-2]["last"]["values"].items() if k.startswith("Late")) == 30
    run = ask(api, "sales", "sales by city as a pie")
    tile = c.post("/api/dashboard/tiles", json={"run_id": run["run_id"]}).json()
    assert tile["last"]["aside"] == ["Other"] and "Other" in tile["last"]["shares"]
