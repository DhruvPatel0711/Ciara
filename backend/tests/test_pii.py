"""India PII: checksummed IDs, column tagging, masking, and the local-only planner policy."""

import pytest
from fastapi.testclient import TestClient

import ciara.api.analyses as analyses
from ciara.engine.pii import gstin_digit, mask, scan_column, value_kind, verhoeff_digit, verhoeff_ok
from ciara.main import app


def aadhaar(base11: str) -> str:
    return base11 + verhoeff_digit(base11)


def test_checksums_decide_aadhaar_and_gstin():
    assert verhoeff_ok("2363") and not verhoeff_ok("2364")  # textbook Verhoeff vector
    good = aadhaar("23412341234")
    bad = good[:-1] + str((int(good[-1]) + 1) % 10)
    assert value_kind(good) == "aadhaar" and value_kind(f"{good[:4]} {good[4:8]} {good[8:]}") == "aadhaar"
    assert value_kind(bad) is None
    g = "27AAPFU0939F1Z"
    assert value_kind(g + gstin_digit(g)) == "gstin" and value_kind(g + ("A" if gstin_digit(g) != "A" else "B")) is None


@pytest.mark.parametrize("v,kind", [("ABCPE1234F", "pan"), ("+91 98765 43210", "mobile"), ("ravi@okhdfc", "upi"),
                                    ("ravi.k@example.in", "email"), ("HDFC0001234", "ifsc"), ("INV0000001", None)])
def test_value_kinds(v, kind):
    assert value_kind(v) == kind


def test_generic_patterns_need_the_column_name():
    assert value_kind("ABC1234567", "voter_id") == "voter_id" and value_kind("ABC1234567", "invoice_no") is None


def test_column_rule_is_30_percent():
    good = [aadhaar(f"2{i:010d}") for i in range(3)]
    assert scan_column(good + ["x"] * 7)["kind"] == "aadhaar"
    assert scan_column(good[:2] + ["x"] * 8) is None
    assert mask("9876543210") == "••••••••10"


CSV = ("invoice_no,customer_name,phone,aadhaar_no,product_name,amount_inr\n" + "".join(
    f"INV{i:04d},Person {i},98765{i:05d},{aadhaar(f'2{i:010d}')},Item {i % 3},{100 + i}\n" for i in range(40))).encode()


@pytest.fixture(scope="module")
def ds():
    with TestClient(app) as c:
        body = c.post("/api/datasets", files={"file": ("people.csv", CSV, "text/csv")}).json()
        yield c, body


def test_profile_tags_and_masks(ds):
    _, body = ds
    card = body["profile"]
    cols = {c["name"]: c for c in card["columns"]}
    assert cols["phone"]["pii"]["kind"] == "mobile" and cols["aadhaar_no"]["data_class"] == "sensitive"
    assert cols["customer_name"]["data_class"] == "personal" and cols["product_name"]["data_class"] == "internal"
    assert card["data_class"] == "sensitive" and set(card["masked_columns"]) == {"customer_name", "phone", "aadhaar_no"}
    row = card["preview"][0]
    assert row["phone"].startswith("•") and row["aadhaar_no"].startswith("•") and row["product_name"] == "Item 0"
    assert "98765" not in str(card) and "Person 1" not in str(card)  # no raw personal value anywhere in the card


def test_cloud_planner_is_blocked_for_personal_data(ds, monkeypatch):
    c, body = ds
    seen = {}

    def cloud(system, user, schema, allow_cloud=True):
        seen["allow_cloud"] = allow_cloud
        return {k: None for k in schema["required"]} | {"action": "sql", "sql": "SELECT count(*) AS n FROM t"}, {"provider": "groq", "model": "x"}
    monkeypatch.setattr(analyses, "plan_json", cloud)
    r = c.post("/api/analyses", json={"dataset_id": body["id"], "question": "how many distinct buyers came back?"})
    assert seen["allow_cloud"] is False
    assert r.json()["detail"]["code"] == "PII_CLOUD_BLOCKED"


def test_local_planner_cannot_query_personal_columns(ds, monkeypatch):
    c, body = ds
    monkeypatch.setattr(analyses, "plan_json", lambda s, u, sc, allow_cloud=True: (
        {k: None for k in sc["required"]} | {"action": "sql", "sql": "SELECT phone FROM t"}, {"provider": "ollama", "model": "x"}))
    r = c.post("/api/analyses", json={"dataset_id": body["id"], "question": "phone numbers please"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "COLUMN_NOT_FOUND", r.text


def test_postcodes_and_street_addresses_are_personal_by_value():
    # W0: a headerless file names its columns column00..., so address columns are found by their values
    assert scan_column(["NR9 5FP", "NR20 3UF", "SW1A 1AA", "M1 1AE"], "column03")["kind"] == "postcode"
    assert scan_column(["DUSTY MILLER DRIVE", "CLIFTONVILLE DRIVE", "12 High Street", "4 Station Rd"], "column09")["kind"] == "street_address"
    assert scan_column(["North", "South", "Online", "Store"], "region") is None
