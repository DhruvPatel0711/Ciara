"""S0 slice: India sales CSV -> net sales by region last quarter -> table, chart, bound sentence, HTML report."""

import csv
from html import escape
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ciara.engine.analysis import AnalysisError, last_completed_quarter, parse_intent
from ciara.engine.evidence import fmt, indian_group, render_claim, validate_claim
from ciara.main import app  # conftest.py points the app at a temp DB/storage

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample" / "india_sales.csv"
AS_OF = "2026-12-10"


def gold_net_sales_by_region(start: str, end: str) -> dict[str, float]:
    """Independent path: plain csv module, no DuckDB."""
    out: dict[str, float] = {}
    with SAMPLE.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if start <= r["invoice_date"] < end:
                v = float(r["gross_amount_inr"]) - float(r["discount_inr"]) - float(r["return_amount_inr"])
                out[r["region"]] = out.get(r["region"], 0.0) + v
    return out


@pytest.fixture(scope="module")
def run():
    with TestClient(app) as c:
        up = c.post("/api/datasets", files={"file": ("india_sales.csv", SAMPLE.read_bytes(), "text/csv")})
        assert up.status_code == 200, up.text
        r = c.post("/api/analyses", json={"dataset_id": up.json()["id"], "question": "net sales by region last quarter", "as_of": AS_OF})
        assert r.status_code == 200, r.text
        yield c, up.json(), r.json()


def test_period_is_last_completed_quarter():
    p = last_completed_quarter(date(2026, 12, 10))
    assert (p.start, p.end) == ("2026-07-01", "2026-10-01")
    assert "FY2026-27 Q2" in p.label
    p = last_completed_quarter(date(2026, 2, 1))
    assert (p.start, p.end) == ("2025-10-01", "2026-01-01")


def test_result_matches_independent_computation(run):
    _, _, body = run
    gold = gold_net_sales_by_region("2026-07-01", "2026-10-01")
    got = {r["region"]: r["net_sales"] for r in body["result"]["rows"]}
    assert got.keys() == gold.keys()
    for k in gold:
        assert got[k] == pytest.approx(gold[k], abs=0.01)
    assert list(got.values()) == sorted(got.values(), reverse=True)


def test_plan_uses_fixed_tool_only(run):
    _, _, body = run
    assert [s["tool"] for s in body["plan"]["steps"]] == ["aggregate_metric", "create_chart", "render_report"]


def test_chart_equals_table_and_checks_pass(run):
    _, _, body = run
    trace = body["chart"]["figure"]["data"][0]
    assert dict(zip(trace["x"], trace["y"])) == {r["region"]: r["net_sales"] for r in body["result"]["rows"]}
    assert body["chart"]["spec"]["y_zero"] and body["chart"]["spec"]["alt_text"]
    assert all(body["checks"].values()) and body["errors"] == []


def test_sentence_numbers_are_bound(run):
    _, _, body = run
    top = body["result"]["rows"][0]
    total = sum(r["net_sales"] for r in body["result"]["rows"])
    s = body["sentence"]
    assert fmt(total, "inr") in s and fmt(top["net_sales"], "inr") in s and top["region"] in s
    assert fmt(top["net_sales"] / total, "pct") in s


def test_report_html_served(run):
    c, up, body = run
    html = c.get(body["report_url"])
    assert html.status_code == 200 and "text/html" in html.headers["content-type"]
    assert escape(body["sentence"]) in html.text
    assert "india_sales.csv" in html.text
    assert c.get("/api/analyses/not-a-uuid/report.html").status_code == 404


def test_unbound_number_is_caught():
    claim = {"text_template": "Sales were {{v}} across 4 regions.", "bindings": [{"token": "v", "pointer": "/v", "format": "inr"}]}
    text, spans = render_claim(claim, {"v": 1234567})
    assert "₹12,34,567" in text
    errors = validate_claim(text, spans, claim, {"v": 1234567})
    assert [e["code"] for e in errors] == ["CLAIM_EVIDENCE_MISMATCH"]
    claim["text_template"] = "Sales were {{v}}, about double last year."
    assert validate_claim(*render_claim(claim, {"v": 5}), claim, {"v": 5})[0]["message"].startswith("Unbound number 'double'")


def test_indian_grouping():
    assert [indian_group(n) for n in (0, 999, 1000, 123456, 1234567, 123456789)] == ["0", "999", "1,000", "1,23,456", "12,34,567", "12,34,56,789"]


def test_unclear_questions_ask_instead_of_guessing():
    cols = {"region", "gross_amount_inr", "discount_inr", "return_amount_inr", "invoice_date"}
    for q, code in [("profit by region", "METRIC_UNDEFINED"), ("net sales by store", "COLUMN_NOT_FOUND"),
                    ("net sales by region in March", "NEEDS_CLARIFICATION"), ("how are net sales", "NEEDS_CLARIFICATION"),
                    ("median net sales by region", "NEEDS_CLARIFICATION"), ("share of sales by region", "NEEDS_CLARIFICATION")]:
        with pytest.raises(AnalysisError) as e:
            parse_intent(q, cols)
        assert e.value.code == code, q


def test_metric_words_skill_maps_everyday_words_and_abstains_when_unsure():
    from ciara.engine.analysis import find_metric
    full = [{"id": "net_sales", "kind": "sum", "unit": "INR", "say": ["net sales"]}, {"id": "order_count", "kind": "count_distinct", "say": ["orders"]},
            {"id": "aov", "kind": "ratio", "unit": "INR", "say": ["average order value"]}, {"id": "customers", "kind": "count_distinct", "say": ["customers"]}]
    for q, want in [("spend by region", "net_sales"), ("number of bills by region", "order_count"), ("shoppers by channel", "customers"),
                    ("ticket size by category", "aov"), ("takings by month", "net_sales")]:
        assert find_metric(q, full) == want, q
    for q in ["median spend by region", "spend per customer by region", "how many spend by region", "spend and bills by region",
              "gmv by region", "basket size by region"]:
        assert find_metric(q, full) is None, q
    assert find_metric("shoppers by city", full[:3]) is None  # no customer id: never some other metric
    two_money = [{"id": "sum_a", "kind": "sum", "unit": "INR"}, {"id": "sum_b", "kind": "sum", "unit": "INR"}]
    assert find_metric("spend by city", two_money) is None


def test_compare_skill_reads_compare_wording_and_abstains_when_unsure():
    from ciara.engine.analysis import compare_intent

    def c(name, t, sem, role="dimension"):
        return {"name": name, "physical_type": t, "semantic_type": sem, "role": role}
    card = {"columns": [c("region", "VARCHAR", "category"), c("channel", "VARCHAR", "category"), c("qty", "BIGINT", "count", "measure"),
                        c("discount_inr", "DOUBLE", "currency", "measure"), c("invoice_no", "VARCHAR", "identifier"),
                        c("invoice_date", "DATE", "date", "timestamp")],
            "candidate_metrics": [{"id": "net_sales", "kind": "sum", "unit": "INR", "say": ["net sales", "sales"]},
                                  {"id": "aov", "kind": "ratio", "unit": "INR", "say": ["average order value"]}]}
    for q, want in [("does net sales differ across regions?", ("net_sales", "region")), ("is spend linked to qty", ("net_sales", "qty")),
                    ("does discount inr depend on channel", ("discount_inr", "channel")), ("is channel related to qty?", ("qty", "channel")),
                    ("is qty correlated with discount inr", ("qty", "discount_inr"))]:
        assert compare_intent(q, card) == want, q
    for q in ["net sales by region", "does net sales differ", "do region and channel differ", "does average order value vary by region",
              "does net sales per order differ by region", "do sales differ by invoice no", "does qty vary by invoice date",
              "does net sales differ by region and channel", "does channel affect net sales"]:
        assert compare_intent(q, card) is None, q


def test_shape_templates_fill_only_clear_slots_and_pass_the_gate():
    from ciara.engine.shapes import shape_sql
    from ciara.engine.sqlgate import check_sql

    def c(name, t, sem, role="dimension"):
        return {"name": name, "physical_type": t, "semantic_type": sem, "role": role, "parse": None}
    card = {"columns": [c("region", "VARCHAR", "category"), c("qty", "BIGINT", "count", "measure"), {**c("phone", "VARCHAR", "phone", "sensitive"), "data_class": "personal"},
                        c("gross_inr", "DOUBLE", "currency", "measure"), c("invoice_date", "DATE", "date", "timestamp")],
            "candidate_metrics": [{"id": "sum_gross_inr", "name": "Total gross_inr", "kind": "sum", "unit": "INR", "format": "inr", "formula": "sum(gross_inr)",
                                   "say": ["total gross inr", "gross inr"], "columns": ["gross_inr"], "formula_ast": {"agg": "sum", "expr": {"col": "gross_inr"}}}]}
    for q, name in [("top 3 regions by spend", "top_n"), ("bottom 3 region by total gross inr", "top_n"), ("gross inr by month", "trend"),
                    ("daily spend", "trend"), ("median qty by region", "median"), ("units sold by region", "units"), ("share of spend by region", "share")]:
        t = shape_sql(q, card)
        assert t and t["name"] == name, q
        check_sql(t["sql"], {x["name"] for x in card["columns"]})
    for q in ["top 3 regions", "top 500 regions by spend", "median spend by region", "units sold by phone", "spend by quarter",
              "top 3 regions by profit", "gross inr by month last quarter", "median qty by phone"]:
        assert shape_sql(q, card) is None, q


def test_period_question_refused_on_ambiguous_dates(run):
    c, _, _ = run
    import io
    rows = "invoice_no,invoice_date,region,gross_amount_inr,discount_inr,return_amount_inr\n" + "".join(
        f"I{i},0{1 + i % 9}/0{1 + (i * 7) % 9}/2026,North,100,0,0\n" for i in range(30))
    up = c.post("/api/datasets", files={"file": ("amb.csv", io.BytesIO(rows.encode()), "text/csv")}).json()
    r = c.post("/api/analyses", json={"dataset_id": up["id"], "question": "net sales by region last quarter", "as_of": AS_OF})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "DATE_AMBIGUOUS"


def test_xlsx_question_runs_on_selected_table(run):
    c, _, _ = run
    up = c.post("/api/datasets", files={"file": ("wb.xlsx", (SAMPLE.parent / "messy_workbook.xlsx").read_bytes(), "application/octet-stream")})
    assert up.status_code == 200, up.text
    r = c.post("/api/analyses", json={"dataset_id": up.json()["id"], "question": "net sales by region last quarter", "as_of": AS_OF})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["result"]["columns"][0] == "Region" and all(body["checks"].values())
    assert "Sales / Gross (₹) − Sales / Discount (₹)" in body["result"]["metadata"]["definition"]


def test_text_money_column_asks_for_parsing(run):
    c, _, _ = run
    up = c.post("/api/datasets", files={"file": ("m.csv", (SAMPLE.parent / "messy_sales.csv").read_bytes(), "text/csv")}).json()
    r = c.post("/api/analyses", json={"dataset_id": up["id"], "question": "net sales by region", "as_of": AS_OF})
    assert r.status_code == 422 and r.json()["detail"]["code"] in ("METRIC_UNDEFINED", "COLUMN_NEEDS_PARSING")


def test_confirm_then_ask_then_undo_and_replay(run):
    """Messy CSV: money is text -> question refused -> confirm conversion -> question works -> replay -> undo."""
    c, _, _ = run
    rows = ("invoice_no,invoice_date,region,gross_amount_inr,discount_inr,return_amount_inr\n"
            + "".join(f"I{i},2026-08-{1 + i % 28:02d},{'North' if i % 2 else 'South'},\"Rs. 1,{i:02d},000\",0,0\n" for i in range(40)))
    ds = c.post("/api/datasets", files={"file": ("text_money.csv", rows.encode(), "text/csv")}).json()
    q = {"dataset_id": ds["id"], "question": "net sales by region last quarter", "as_of": AS_OF}
    assert c.post("/api/analyses", json=q).json()["detail"]["code"] == "COLUMN_NEEDS_PARSING"
    w = next(w for w in ds["profile"]["warnings"] if w["code"] == "NUMBERS_AS_TEXT" and w["column"] == "gross_amount_inr")
    fix = w["fixes"][0]
    pv = c.post(f"/api/datasets/{ds['id']}/transforms/preview", json=fix).json()
    assert pv["values_lost"] == 0 and pv["examples"][0]["before"].startswith("Rs.")
    applied = c.post(f"/api/datasets/{ds['id']}/transforms", json=fix)
    assert applied.status_code == 200, applied.text
    r = c.post("/api/analyses", json=q)
    assert r.status_code == 200, r.text
    expected = sum(100000 + i * 1000 for i in range(40))
    assert r.json()["result"]["metadata"]["total"] == pytest.approx(expected)
    rep = c.post(f"/api/datasets/{ds['id']}/transforms/replay").json()
    assert rep["reproducible"] and len(rep["steps"]) == 1
    undo = c.post(f"/api/datasets/{ds['id']}/transforms/undo").json()
    assert undo["undone"]["status"] == "undone"
    assert c.post("/api/analyses", json=q).json()["detail"]["code"] == "COLUMN_NEEDS_PARSING"
    hist = c.get(f"/api/datasets/{ds['id']}/transforms").json()
    assert [h["status"] for h in hist] == ["undone"]
    assert c.post(f"/api/datasets/{ds['id']}/transforms/undo").status_code == 409


def test_report_pdf_and_xlsx(run):
    import io
    from openpyxl import load_workbook

    c, _, body = run
    base = body["report_url"].removesuffix(".html")
    pdf = c.get(base + ".pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and b"/Image" in pdf.content
    assert "attachment" in pdf.headers["content-disposition"]
    x = c.get(base + ".xlsx")
    assert x.status_code == 200
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Result", "Definitions", "Lineage"]
    ws = wb["Result"]
    got = {ws.cell(r, 1).value: ws.cell(r, 2).value for r in range(3, ws.max_row + 1)}
    assert got == pytest.approx({r["region"]: r["net_sales"] for r in body["result"]["rows"]}, abs=0.005)  # numbers stay numbers
    assert ws.cell(3, 2).number_format.startswith("[$₹")
    assert wb["Definitions"]["B2"].value == body["sentence"]
    assert c.get(base + ".exe").status_code == 404


def test_report_docx(run):
    import io
    from docx import Document

    c, _, body = run
    r = c.get(body["report_url"].removesuffix(".html") + ".docx")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    doc = Document(io.BytesIO(r.content))
    text = [p.text for p in doc.paragraphs]
    assert body["sentence"] in text and "Limitations and assumptions" in text
    table = doc.tables[0]
    assert len(table.rows) == len(body["result"]["rows"]) + 1  # header + one row per result row
    assert doc.inline_shapes and doc.core_properties.language == "en-IN"  # chart embedded as PNG


def test_xlsx_cells_cannot_run_formulas():
    from ciara.engine.export import safe_cell

    assert safe_cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")" and safe_cell("@SUM(A1)").startswith("'")
    assert safe_cell("North") == "North" and safe_cell(-5) == -5


def test_plan_then_approve(run):
    c, up, body = run
    q = {"dataset_id": up["id"], "question": "net sales by region last quarter", "as_of": AS_OF}
    p = c.post("/api/analyses/plan", json=q).json()
    assert p["action"] == {"action": "aggregate", "question": q["question"]} and p["planner"] is None
    assert "region" in p["steps"][0] and "FY2026-27 Q2" in p["steps"][0]
    r = c.post(f"/api/analyses/plans/{p['plan_id']}/approve")
    assert r.status_code == 200 and r.json()["sentence"] == body["sentence"]
    assert c.post(f"/api/analyses/plans/{p['plan_id']}/approve").json()["detail"]["code"] == "PLAN_NOT_PENDING"
    p2 = c.post("/api/analyses/plan", json=q).json()
    assert c.post(f"/api/analyses/plans/{p2['plan_id']}/cancel").json()["status"] == "cancelled"
    assert c.post(f"/api/analyses/plans/{p2['plan_id']}/approve").status_code == 409
    assert c.post("/api/analyses/plan", json={**q, "question": "profit by region"}).json()["detail"]["code"] == "METRIC_UNDEFINED"
