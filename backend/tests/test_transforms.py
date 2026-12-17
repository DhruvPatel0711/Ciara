"""P2: user-approved, replayable cleaning steps on the sample files."""

import tempfile
from pathlib import Path

import duckdb
import pytest

from ciara.engine.profile import profile_file
from ciara.engine.transforms import TransformError, apply, preview, replay

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "sample"


def setup(name: str, kind: str = "csv"):
    work = Path(tempfile.mkdtemp())
    return profile_file(SAMPLES / name, kind, work / "derived"), work


def cols(card):
    return {c["name"]: c for c in card["columns"]}


def test_confirm_ambiguous_date_uses_raw_text():
    card, work = setup("ambiguous_dates.csv")
    pv = preview("cast_date", {"column": "order_date", "format": "dmy_slash"}, card, work / "derived")
    assert pv["rows_out"] == 60 and pv["values_lost"] == 0 and pv["guards"] == []
    ex = pv["examples"][0]
    d, m, y = ex["before"].split("/")  # before = text as written, after = parsed as day/month
    assert ex["after"] == f"{y}-{m}-{d}"
    res = apply("cast_date", {"column": "order_date", "format": "dmy_slash"}, card, work / "derived", work / "s1.parquet", [], False)
    c = cols(res["card"])["order_date"]
    assert c["physical_type"] == "DATE" and not any(w["code"] == "DATE_AMBIGUOUS" for w in res["card"]["warnings"])


def test_parse_money_text_with_lakh_confirmation_and_loss_guard():
    card, work = setup("messy_sales.csv")
    ok = preview("parse_number", {"column": "Amount (Rs.)", "scale_words": "apply"}, card, work / "derived")
    assert ok["values_lost"] == 0 and ok["guards"] == []
    strict = preview("parse_number", {"column": "Amount (Rs.)", "scale_words": "reject"}, card, work / "derived")
    assert strict["values_lost"] == 6 and strict["guards"][0]["code"] == "PARSE_LOSS_HIGH"
    assert all("lakh" in v for v in strict["failed_examples"])
    with pytest.raises(TransformError) as e:
        apply("parse_number", {"column": "Amount (Rs.)", "scale_words": "reject"}, card, work / "derived", work / "x.parquet", [], False)
    assert e.value.code == "PARSE_LOSS_HIGH"
    res = apply("parse_number", {"column": "Amount (Rs.)", "scale_words": "apply"}, card, work / "derived", work / "s1.parquet", [], False)
    amount = cols(res["card"])["Amount (Rs.)"]
    assert amount["physical_type"] == "DOUBLE" and amount["semantic_type"] == "currency"
    with duckdb.connect() as con:
        neg = con.execute(f"SELECT count(*) FROM '{(work / 's1.parquet').as_posix()}' WHERE \"Amount (Rs.)\" < 0").fetchone()[0]
    assert neg == 8  # rows 25, 50 … 225 except 200 (a lakh row) are '(Rs. …)' refunds


def test_guards_filter_dedupe_and_zero_fill():
    card, work = setup("india_sales.csv")
    d = work / "derived"
    big = preview("remove_rows", {"column": "region", "op": "eq", "value": "North"}, card, d)
    assert big["rows_removed"] > 600 and big["guards"][0]["code"] == "FILTER_REMOVES_MANY" and big["removed_examples"]
    small = preview("remove_rows", {"column": "qty", "op": "ge", "value": 5}, card, d)
    assert small["guards"] == [] and 0 < small["rows_removed"] < 600
    weak = preview("deduplicate", {"keys": ["region"]}, card, d)
    assert weak["rows_out"] == 4 and weak["guards"][0]["code"] == "DEDUPE_KEY_WEAK"
    assert preview("deduplicate", {"keys": ["invoice_no"]}, card, d)["rows_removed"] == 0
    zero = preview("fill_missing", {"column": "discount_inr", "value": 0}, card, d)
    assert zero["guards"][0]["code"] == "MISSING_TO_ZERO"


def test_rename_trim_and_unknown_column():
    card, work = setup("india_sales.csv")
    res = apply("rename", {"mapping": {"region": "zone"}}, card, work / "derived", work / "s1.parquet", [], False)
    assert "zone" in cols(res["card"]) and "region" not in cols(res["card"])
    with pytest.raises(TransformError) as e:
        preview("trim_case", {"columns": ["nope"]}, card, work / "derived")
    assert e.value.code == "COLUMN_NOT_FOUND"


def test_workbook_header_rows_and_table_choice():
    card, work = setup("messy_workbook.xlsx", "xlsx")
    pv = preview("set_header_rows", {"table_id": "Report!A3:E34", "rows": 1}, card, work / "derived")
    assert pv["columns"][:2] == ["Invoice", "Invoice (2)"] and pv["rows_out"] == 31
    res = apply("select_table", {"table_id": "Report!B37:C41"}, card, work / "derived", work / "s1.parquet", [], False)
    assert res["card"]["table_id"] == "Report!B37:C41" and res["card"]["row_count"] == 4
    with pytest.raises(TransformError) as e:
        apply("select_table", {"table_id": "Report!A3:E34"}, card, work / "derived", work / "s2.parquet", [], True)
    assert e.value.code == "TRANSFORM_ORDER"


def test_replay_reproduces_every_step():
    card, work = setup("messy_sales.csv")
    d, steps, cur = work / "derived", [], card
    for i, (op, args) in enumerate([("parse_number", {"column": "Amount (Rs.)", "scale_words": "apply"}),
                                    ("trim_case", {"columns": ["Region"], "case": "upper"})]):
        res = apply(op, args, cur, d, work / f"s{i}.parquet", [], i > 0)
        steps.append({"id": f"s{i}", "operation": op, "args": args, "overrides": [], "content_hash": res["content_hash"]})
        cur = res["card"]
    out = replay(card, steps, d, work / "replay")
    assert [r["ok"] for r in out] == [True, True]


def test_combine_workbook_tables_with_the_same_columns(tmp_path):
    # W0 finding 3 (Online Retail II): one sheet per year; only the largest was read. Same columns -> offer to stack them.
    from openpyxl import Workbook
    wb = Workbook()
    for title, year, n in (("2009-2010", 2009, 30), ("2010-2011", 2010, 40)):
        ws = wb.create_sheet(title)
        ws.append(["Invoice", "Country", "Price"])
        for i in range(n):
            ws.append([f"{year}-{i}", "UK" if i % 2 else "France", 1.5 + i])
    del wb["Sheet"]
    raw = tmp_path / "raw" / "retail.xlsx"
    raw.parent.mkdir()
    wb.save(raw)
    card = profile_file(raw, "xlsx", tmp_path / "derived")
    assert card["row_count"] == 40
    warn = next(w for w in card["warnings"] if w["code"] == "TABLE_REGION_AMBIGUOUS")
    fix = next(f for f in warn["fixes"] if f["operation"] == "combine_tables")
    assert fix["label"] == "Combine all 2 tables (70 rows)"
    out = apply(fix["operation"], fix["args"], card, tmp_path / "derived", tmp_path / "derived" / "c.parquet", [], has_applied=False)
    assert out["card"]["row_count"] == 70
    assert {c["name"] for c in out["card"]["columns"]} == {"Invoice", "Country", "Price", "source_table"}
