"""P1: messy ingestion + column roles + data card on the sample files."""

import tempfile
from pathlib import Path

import pytest

from ciara.engine.profile import profile_file
from ciara.engine.semantics import classify

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "sample"


def card(name: str) -> dict:
    return profile_file(SAMPLES / name, "csv", Path(tempfile.mkdtemp()))


def cols(c: dict) -> dict:
    return {x["name"]: x for x in c["columns"]}


@pytest.fixture(scope="module")
def clean():
    return card("india_sales.csv")


def test_clean_file_roles(clean):
    c = cols(clean)
    assert (c["invoice_no"]["semantic_type"], c["invoice_no"]["role"]) == ("identifier", "primary_key")
    assert (c["customer_id"]["semantic_type"], c["customer_id"]["role"]) == ("identifier", "foreign_key")
    assert c["invoice_date"]["role"] == "timestamp" and c["invoice_date"]["parse"]["format"] == "iso"
    assert c["region"]["role"] == "dimension" and len(c["region"]["top_values"]) == 4
    assert c["gross_amount_inr"]["semantic_type"] == "currency" and c["gross_amount_inr"]["unit"] == "INR"
    assert c["gross_amount_inr"]["additive"] == "additive" and c["invoice_no"]["additive"] == "never"
    assert c["qty"]["semantic_type"] == "count"
    assert c["invoice_no"]["distinct"] == 3000  # exact, not approximate
    assert clean["warnings"] == []


def test_clean_file_candidates(clean):
    m = {x["id"]: x for x in clean["candidate_metrics"]}
    assert m["net_sales"]["columns"] == ["gross_amount_inr", "discount_inr", "return_amount_inr"]
    assert "order_count" in m and "aov" in m
    assert 1 <= len(clean["candidate_questions"]) <= 3
    assert all(q.startswith("net sales by ") for q in clean["candidate_questions"])


def test_messy_csv_encoding_delimiter_rejects_and_units():
    m = card("messy_sales.csv")
    assert m["reader"]["encoding"] == "cp1252" and m["reader"]["transcoded"] and m["reader"]["delimiter"] == ";"
    assert m["row_count"] == 240 and m["reader"]["rejected_rows"] == 1
    codes = [w["code"] for w in m["warnings"]]
    assert {"ENCODING_CONVERTED", "ROWS_REJECTED", "NUMBER_UNIT_UNCONFIRMED"} <= set(codes)
    rej = next(w for w in m["warnings"] if w["code"] == "ROWS_REJECTED")
    assert rej["examples"][0]["line"] == 121
    c = cols(m)
    assert c["Amount (Rs.)"]["semantic_type"] == "currency" and c["Amount (Rs.)"]["needs_confirmation"]
    assert c["Discount %"]["semantic_type"] == "percentage" and c["Discount %"]["additive"] == "non_additive"
    assert c["Invoice Date"]["parse"]["format"] == "dmy_slash"
    assert any("Café" in (r["Remarks"] or "") for r in m["preview"]) or c["Remarks"]["top_values"]


def test_ambiguous_dates_are_not_guessed():
    a = card("ambiguous_dates.csv")
    d = cols(a)["order_date"]
    assert d["parse"]["format"] is None and d["needs_confirmation"]
    assert [w["code"] for w in a["warnings"]] == ["DATE_AMBIGUOUS"]
    assert a["candidate_questions"] == []  # no question offered on an unconfirmed date


def test_classifier_excel_serial_and_boolean():
    serial = classify({"name": "Order Date", "physical_type": "BIGINT", "n": 10, "non_null": 10, "distinct": 10,
                       "min": 46000, "max": 46300, "integer": True, "nonneg": True, "samples": []})
    assert serial["semantic_type"] == "date" and serial["warnings"][0]["code"] == "EXCEL_EPOCH_AMBIGUOUS"
    flag = classify({"name": "is_returned", "physical_type": "VARCHAR", "n": 10, "non_null": 10, "distinct": 2,
                     "avg_len": 3, "samples": ["yes", "no", "yes"]})
    assert flag["semantic_type"] == "boolean" and flag["role"] == "dimension"


def test_workbook_tables_headers_and_hidden_sheet():
    w = profile_file(SAMPLES / "messy_workbook.xlsx", "xlsx", Path(tempfile.mkdtemp()))
    assert w["table_id"] == "Report!A3:E34" and w["row_count"] == 30
    assert [t["id"] for t in w["workbook"]["tables"]] == ["Report!A3:E34", "Report!B37:C41", "old_data!A1:B2"]
    assert {s["name"]: s["state"] for s in w["workbook"]["sheets"]} == {"Report": "visible", "old_data": "hidden"}
    assert {"HIDDEN_SHEET", "TABLE_REGION_AMBIGUOUS", "HEADER_DEPTH_AMBIGUOUS"} <= {x["code"] for x in w["warnings"]}
    c = cols(w)
    assert list(c) == ["Invoice / No.", "Invoice / Date", "Sales / Gross (₹)", "Sales / Discount (₹)", "Region"]
    assert c["Invoice / Date"]["role"] == "timestamp" and c["Sales / Gross (₹)"]["semantic_type"] == "currency"
    assert w["candidate_questions"] == ["net sales by Region last quarter"]


def test_headerless_csv_keeps_cell_values_out_of_column_names(tmp_path):
    # W0 finding 1 (pp-2024.csv): a file with no header row must not turn its first row (a postcode, a street) into
    # column names, which the planner sends to a cloud model. DuckDB names the columns column0, column1, ...
    rows = [f'"{{ID-{i}}}","{300000 + i}","2024-03-{i % 28 + 1:02d} 00:00","NR9 {i % 9}FP","D","Y","F","{i}","","DUSTY MILLER DRIVE","NORWICH"' for i in range(200)]
    f = tmp_path / "raw" / "pp.csv"
    f.parent.mkdir()
    f.write_text("\n".join(rows) + "\n", encoding="utf-8")
    card = profile_file(f, "csv", tmp_path / "derived")
    names = [c["name"] for c in card["columns"]]
    assert not any("NR9" in n or "DUSTY" in n or "ID-" in n for n in names), names
    assert names[0] == "column00"
    assert card["row_count"] == 200  # the first row is data, not lost to a header
    assert card["reader"]["header"] is False


def test_json_with_a_nested_object_loads(tmp_path):
    # W0 finding 2 (NYC 311 JSON): `location` is a GeoJSON object; the profiler ran floor() on the STRUCT and failed
    import json
    rows = [{"id": str(i), "agency": "NYPD" if i % 2 else "DSNY", "latitude": str(40.7 + i / 1000),
             "location": {"type": "Point", "coordinates": [-73.9 - i / 1000, 40.7 + i / 1000]}} for i in range(50)]
    f = tmp_path / "raw" / "311.json"
    f.parent.mkdir()
    f.write_text(json.dumps(rows), encoding="utf-8")
    card = profile_file(f, "json", tmp_path / "derived")
    assert card["row_count"] == 50
    assert "location" in [c["name"] for c in card["columns"]]


def test_a_short_code_list_is_not_personal_by_its_name():
    # W0 finding 6: bank `contact` (cellular/telephone) and NYC 311 `address_type` (ADDRESS/INTERSECTION/...) were masked
    # as personal by their names alone. A category with a handful of values over many rows identifies no one.
    codes = classify({"name": "contact", "physical_type": "VARCHAR", "n": 45211, "non_null": 45211, "distinct": 3,
                      "avg_len": 8, "samples": ["cellular", "telephone", "unknown"] * 30})
    assert codes["role"] != "sensitive"
    people = classify({"name": "contact", "physical_type": "VARCHAR", "n": 5000, "non_null": 5000, "distinct": 4800,
                       "avg_len": 12, "samples": ["Asha Rao", "R. Mehta"] * 30})
    assert people["role"] == "sensitive"
    small = classify({"name": "address", "physical_type": "VARCHAR", "n": 12, "non_null": 12, "distinct": 3,
                      "avg_len": 20, "samples": ["12 MG Road", "4 Park Street", "9 Lake View"]})
    assert small["role"] == "sensitive"  # too few rows to call it a code list: stay on the safe side


def test_camel_case_id_columns_are_keys():
    # W1 (NYC taxi + zone lookup, Online Retail): LocationID, PULocationID, CustomerID were 'quantity', so no relationship
    # or cohort key was found. camelCase names split into words; an integer column named ...ID is a key even with repeats.
    look = classify({"name": "LocationID", "physical_type": "BIGINT", "n": 265, "non_null": 265, "distinct": 265,
                     "min": 1, "max": 265, "integer": True, "nonneg": True, "samples": []})
    trips = classify({"name": "PULocationID", "physical_type": "INTEGER", "n": 2_964_624, "non_null": 2_964_624, "distinct": 260,
                      "min": 1, "max": 265, "integer": True, "nonneg": True, "samples": []})
    items = classify({"name": "num_items", "physical_type": "INTEGER", "n": 5000, "non_null": 5000, "distinct": 60,
                      "min": 1, "max": 60, "integer": True, "nonneg": True, "samples": []})
    assert look["semantic_type"] == trips["semantic_type"] == "identifier"
    assert items["semantic_type"] != "identifier"  # 'num' at the start is a count, not a key


def test_codes_are_never_amounts_and_people_are_counted_once(tmp_path):
    """Olist: a new customer_id on every order, customer_unique_id for the person, and a zip prefix read as an amount."""
    from ciara.engine.semantics import upgrade_card

    rows = "".join(f"c{i:04d},u{i % 300:04d},{10000 + i % 90},{['SP', 'RJ'][i % 2]},{i % 7}\n" for i in range(400))
    f = tmp_path / "raw" / "people.csv"
    f.parent.mkdir()
    f.write_text("customer_id,customer_unique_id,customer_zip_code_prefix,state,qty\n" + rows, encoding="utf-8")
    card = profile_file(f, "csv", tmp_path / "derived")
    cols = {c["name"]: c for c in card["columns"]}
    assert (cols["customer_zip_code_prefix"]["semantic_type"], cols["customer_zip_code_prefix"]["role"]) == ("category", "dimension")
    people = next(m for m in card["candidate_metrics"] if m["id"] == "customers")
    assert people["columns"] == ["customer_unique_id"] and "customer_id" in people["note"]
    assert upgrade_card(card) is None  # already current
    zip_old = {**cols["customer_zip_code_prefix"], "semantic_type": "quantity", "role": "measure", "additive": "additive"}
    old = {**{k: v for k, v in card.items() if k != "card_version"}, "candidate_metrics": [],
           "columns": [zip_old if c["name"] == "customer_zip_code_prefix" else c for c in card["columns"]]}
    new = upgrade_card(old)  # a card saved before this rule, read again without the file
    assert new["candidate_metrics"] == card["candidate_metrics"] and {c["name"]: c["role"] for c in new["columns"]} == {n: c["role"] for n, c in cols.items()}
    assert upgrade_card({"stage": "preview", "columns": []}) is None
