"""Ciara on a demo workspace: its own storage folder and its own throwaway database, so your files are never touched.
It fills the workspace through the real API, one step per feature, then keeps serving. All data is synthetic.

  cd backend && uv run --no-sync python demo.py   ->   http://127.0.0.1:8012

The AI planner is off, so nothing goes to a cloud model. Everything is gone when the process ends.
shortcut: a killed process leaves its folder (the next demo removes it) and its ciara_demo_* database (drop it by hand, as with the tests)."""

import atexit
import os
import random
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

PORT = int(os.environ.get("PORT", 8012))
HOME = Path(tempfile.mkdtemp(prefix="ciara-demo-"))


def remove(folder: Path) -> None:
    """Raw uploads are stored read-only, so each one is unlocked before it goes."""
    def unlock(fn, path, _):
        os.chmod(path, 0o700)
        fn(path)
    try:
        shutil.rmtree(folder, onexc=unlock)
    except OSError:
        pass  # still open in another demo


for old in Path(tempfile.gettempdir()).glob("ciara-demo-*"):  # left by a demo that was killed
    if old != HOME:
        remove(old)
atexit.register(remove, HOME)
os.environ.update(STORAGE_DIR=str(HOME / "storage"), THROWAWAY_DB="demo", PLANNER_ENABLED="false", WATCH_INTERVAL_S="2")  # before ciara is imported

import httpx  # noqa: E402
import uvicorn  # noqa: E402

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample"
results: list[tuple[str, str]] = []


def step(name: str, fn):
    """Run one feature. A step that fails is reported and the demo goes on."""
    try:
        out = fn()
        results.append(("ok", name))
        return out
    except Exception as e:
        results.append(("FAIL", f"{name}: {str(e)[:200]}"))


def seed(api: httpx.Client) -> None:
    def call(method: str, url: str, **kw):
        r = api.request(method, url, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code} {r.text[:160]}")
        return r.json()

    def post(url: str, body: dict | None = None):
        return call("POST", url, json=body or {})

    def upload(name: str, text: bytes) -> str:
        return call("POST", "/api/datasets", files={"file": (name, text, "text/csv")})["id"]

    def ask(ds: str, q: str) -> dict:
        plan = post("/api/analyses/plan", {"dataset_id": ds, "question": q})
        return post(f"/api/analyses/plans/{plan['plan_id']}/approve")

    rng = random.Random(7)
    head, *rows = (SAMPLE / "india_sales.csv").read_bytes().strip().splitlines()
    part = lambda a, b: b"\n".join([head, *rows[a:b]]) + b"\n"  # noqa: E731

    messy = step("upload a messy file", lambda: upload("messy_sales.csv", (SAMPLE / "messy_sales.csv").read_bytes()))

    def clean():
        card = call("GET", f"/api/datasets/{messy}/profile")
        fix = next(f for w in card["warnings"] for f in w.get("fixes") or [])
        guards = post(f"/api/datasets/{messy}/transforms/preview", fix)["guards"]
        post(f"/api/datasets/{messy}/transforms", {**fix, "overrides": [g["code"] for g in guards]})
    step("clean it: preview, approve", clean)

    def combine():
        ids = [upload("sales_part_1.csv", part(0, 300)), upload("sales_part_2.csv", part(300, 600).replace(b"gross_amount_inr", b"gross_value_inr", 1))]
        post("/api/datasets/union", {"dataset_ids": ids, "confirmed": {ids[1]: {"gross_value_inr": "gross_amount_inr"}}})
    step("combine two files, one column renamed", combine)

    ab = "visitor_id,variant,converted\n" + "".join(f"V{i:05d},{'AB'[i % 2]},{int(rng.random() < (0.10, 0.14)[i % 2])}\n" for i in range(4000))
    step("A/B conversion", lambda: post("/api/analyses/bayes_ab", {"dataset_id": upload("checkout_test.csv", ab.encode()), "outcome": "converted", "group": "variant"}))

    stores = "store,sale_date,gross_amount_inr\n" + "".join(
        f"S{s:02d},2026-{m:02d}-15,{round(90000 + s * 2500 + m * 1200 + (14000 if s <= 4 and m >= 7 else 0) + rng.gauss(0, 2500))}\n" for s in range(1, 13) for m in range(1, 12))
    step("before and after a change", lambda: post("/api/analyses/did", {"dataset_id": upload("store_refit.csv", stores.encode()), "outcome": "gross_amount_inr",
                                                                        "unit": "store", "treated": ["S01", "S02", "S03", "S04"], "start": "2026-07-01"}))

    said = ["Delivery was late by two days", "Great price and good quality", "Cheap but the box was damaged", "Fast delivery, very happy", "Quality could be better",
            "The price is fair for this quality", "Courier came late again", "Colour was not as shown", "Good quality cloth", "Packing was torn and damaged"]
    notes = "response_id,review\n" + "".join(f'R{i:04d},"{rng.choice(said)} ({rng.choice(['order', 'visit', 'gift'])} {i % 9 + 1})"\n' for i in range(400))
    codes = [{"name": "Delivery", "keywords": ["delivery", "late", "courier"]}, {"name": "Price", "keywords": ["price", "cheap"]},
             {"name": "Quality", "keywords": ["quality"]}, {"name": "Packing", "keywords": ["box", "packing", "damaged"]}]
    step("text themes", lambda: post("/api/analyses/codebook", {"dataset_id": upload("reviews.csv", notes.encode()), "column": "review", "codes": codes}))

    # a forecast needs 36 months: four years of monthly sales with a festival peak in October and November
    years = "invoice_no,sale_date,gross_amount_inr\n" + "".join(
        f"H{m:03d}{d},{2023 + m // 12}-{m % 12 + 1:02d}-{d * 9:02d},{round((200000 + m * 2500) * (1.6 if m % 12 in (9, 10) else 1) + rng.gauss(0, 6000))}\n"
        for m in range(47) for d in (1, 2, 3))
    step("forecast", lambda: ask(upload("sales_history.csv", years.encode()), "forecast net sales for the next 3 months"))

    people = step("upload customers", lambda: upload("customers.csv", (SAMPLE / "customers.csv").read_bytes()))
    sales = step("upload the sales file", lambda: upload("india_sales.csv", part(0, 2400)))

    def link():
        rel = next(r for r in post("/api/relationships/infer") if r["left_dataset_id"] == sales and r["right_dataset_id"] == people)
        guards = post(f"/api/relationships/{rel['id']}/preview")["guards"]
        post(f"/api/relationships/{rel['id']}/approve", {"overrides": [g["code"] for g in guards]})
    step("link sales to customers", link)

    step("cohort retention", lambda: post("/api/analyses/cohort", {"dataset_id": sales, "max_months": 12}))
    step("price and volume", lambda: post("/api/analyses/decompose", {"dataset_id": sales, "item": "category", "qty": "qty", "revenue": "net_sales",
                                                                     "base": ["2026-04-01", "2026-07-01"], "current": ["2026-07-01", "2026-10-01"]}))
    step("compare groups", lambda: post("/api/analyses/compare", {"dataset_id": sales, "outcome": "net_sales", "group": "channel"}))
    step("change against the month before", lambda: ask(sales, "net sales change last month"))
    step("a question across two linked files", lambda: ask(sales, "net sales by segment"))

    pinned = []
    for q in ("net sales by region", "net sales by category"):
        run = step(f"ask: {q}", lambda q=q: ask(sales, q))
        if run:
            pinned.append(run["run_id"])
            step(f"pin: {q}", lambda r=run: post("/api/dashboard/tiles", {"run_id": r["run_id"]}))

    def export():
        for ext in ("html", "pdf", "xlsx", "docx"):
            r = api.get(f"/api/analyses/{pinned[0]}/report.{ext}")
            if r.status_code != 200 or not r.content:
                raise RuntimeError(f"{ext}: {r.status_code}")
    step("export HTML, PDF, Excel, Word", export)
    step("a plan left waiting for you", lambda: post("/api/analyses/plan", {"dataset_id": sales, "question": "orders by state"}))

    def append():
        url = f"/api/datasets/{sales}/new-data"
        pv = call("POST", f"{url}/preview", files={"file": ("september.csv", part(2300, 2700), "text/csv")}, data={"mode": "append"})
        if pv["rows"]["duplicates"] != 100 or pv["rows"]["added"] != 300:
            raise RuntimeError(f"unexpected rows {pv['rows']}")
        post(url, {"upload_sha256": pv["upload_sha256"], "mode": "append"})
    step("add new rows, repeats skipped", append)

    def watch():
        folder = HOME / "exports"
        folder.mkdir()
        call("PUT", f"/api/datasets/{sales}/watch", json={"path": str(folder), "mode": "append"})
        (folder / "december.csv").write_bytes(part(2600, 3000))
        for _ in range(60):
            if next(d for d in call("GET", "/api/datasets") if d["id"] == sales)["row_count"] == 3000:
                return
            time.sleep(1)
        raise RuntimeError("the dropped file was not picked up within 60 s")
    step("watch a folder, drop a file in it", watch)

    def board():
        for _ in range(60):  # the watcher refreshes the tiles after the rows land
            tiles = call("GET", "/api/dashboard")["tiles"]
            if len(tiles) == 2 and all(t["runs"] >= 3 and t["last"]["status"] == "complete" for t in tiles):
                return
            time.sleep(1)
        raise RuntimeError("the pinned answers did not refresh")
    step("pinned answers refresh by themselves", board)
    step("storage clean-up, preview only", lambda: call("GET", "/api/retention?days=30"))


def fill() -> None:
    with httpx.Client(base_url=f"http://127.0.0.1:{PORT}", timeout=300) as api:
        for _ in range(120):
            try:
                if api.get("/api/health").json()["db"] == "ok":
                    break
            except httpx.TransportError:
                time.sleep(0.5)
        seed(api)
    for state, name in results:
        print(f"[demo] {state:4} {name}", flush=True)
    bad = sum(s != "ok" for s, _ in results)
    print(f"[demo] ready: {len(results) - bad} of {len(results)} steps worked -> http://127.0.0.1:{PORT}", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    threading.Thread(target=fill, daemon=True).start()
    uvicorn.run("ciara.main:app", host="127.0.0.1", port=PORT, log_level="warning")  # localhost only, like the app
