from datetime import date

import pytest

from ciara.engine.parse import detect_date_format, excel_serial_to_date, looks_like_excel_serial, parse_number


@pytest.mark.parametrize("raw,value", [
    ("Rs. 1,00,000", 100000), ("₹12,34,567.50", 1234567.5), ("1,234,567", 1234567), ("(Rs. 500)", -500),
    ("(500)", -500), ("-42", -42), ("42-", -42), ("12.5%", 0.125), ("2.5 lakh", 250000), ("3 crore", 30000000),
    ("1.2K", 1200), ("INR 999", 999), (".5", 0.5),
])
def test_parse_number(raw, value):
    assert parse_number(raw)["value"] == pytest.approx(value)


@pytest.mark.parametrize("raw", ["", "abc", "12/05/2026", "1,2,3", "5 apples", "INV-00012"])
def test_parse_number_rejects(raw):
    assert parse_number(raw) is None


def test_lakh_needs_confirmation_and_currency_flag():
    p = parse_number("Rs. 2.5 lakh")
    assert p["needs_unit_confirmation"] and p["currency"]
    assert not parse_number("2,50,000")["needs_unit_confirmation"]


def test_dates_detected_and_ambiguity_flagged():
    assert detect_date_format(["25/07/2026", "18/05/2026", "03/02/2026"])["format"] == "dmy_slash"
    assert detect_date_format(["2026-07-25", "2026-01-02"])["format"] == "iso"
    amb = detect_date_format(["03/02/2026", "11/12/2026", "01/05/2026"])
    assert amb["ambiguous"] and amb["format"] is None and {"dmy_slash", "mdy_slash"} <= set(amb["candidates"])
    assert detect_date_format(["hello", "world"])["format"] is None


def test_excel_serials():
    assert excel_serial_to_date(46204) == date(2026, 7, 1)
    assert excel_serial_to_date(46204 - 1462, epoch_1904=True) == date(2026, 7, 1)
    assert looks_like_excel_serial([46204, 46300]) and not looks_like_excel_serial([12, 46204])
