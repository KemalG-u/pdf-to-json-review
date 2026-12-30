from decimal import Decimal

import pytest

from reader.values import date_order, number, numeric, parse_date


@pytest.mark.parametrize("raw,expected", [
    ("1,234.50", "1234.50"), ("1.234,50", "1234.50"), ("1 234,50", "1234.50"),
    ("1\u202f234,50 €", "1234.50"), ("£125.00", "125"), ("€ 40,45", "40.45"),
    ("$0.00", "0"), ("(1,250.20)", "-1250.20"), ("(£ 12.50)", "-12.50"),
    ("−13,67", "-13.67"), ("1,200,000", "1200000"), ("1.500.000,25", "1500000.25"),
])
def test_money(raw, expected):
    assert number(raw) == (Decimal(expected), ())


@pytest.mark.parametrize("raw", ["1,234", "1.234"])
def test_ambiguous_separators(raw):
    assert numeric(raw) == dict(value=None, ambiguous=True, candidates=["1.234", "1234"])


@pytest.mark.parametrize("bad", ["4.5.6", "1 23.00", "NaN", "20%", "", "12,34.50"])
def test_no_guessing(bad):
    assert number(bad) == (None, ())


@pytest.mark.parametrize("raw,iso", [
    ("30/02/2026", None), ("2026-02-29", None), ("2024-02-29", "2024-02-29"),
    ("03/29/2026", "2026-03-29"), ("29.03.2026", "2026-03-29"),
    ("5 November 2026", "2026-11-05"), ("Nov 5, 2026", "2026-11-05"),
    ("10/10/2026", "2026-10-10"),
])
def test_dates(raw, iso):
    assert parse_date(raw) == {"value": iso}


def test_ambiguous_date_requires_document_evidence():
    raw = "03/04/2026"
    assert parse_date(raw) == dict(value=None, ambiguous=True, candidates=["2026-04-03", "2026-03-04"])
    assert parse_date(raw, date_order([raw, "21/04/2026"]))["value"] == "2026-04-03"
    assert parse_date(raw, date_order([raw, "04/21/2026"]))["value"] == "2026-03-04"
    assert date_order(["30/02/2026", "03/04/2026"]) is None
    assert date_order(["03/23/2026", "23/03/2026"]) is None
