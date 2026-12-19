from datetime import date, datetime
from decimal import Decimal

import pytest

from shipfast.parsing import (normalize_phone, parse_amount, parse_date,
                              parse_datetime, parse_weight)


@pytest.mark.parametrize("raw, expected", [
    ("125 000", "125000.00"),
    ("1,250.50", "1250.50"),
    ("1.250,50", "1250.50"),
    ("$12.50", "12.50"),
    ("98 000 so'm", "98000.00"),
    ("12,5", "12.50"),
    ("125,000", "125000.00"),
    ("1.250.000", "1250000.00"),
    ("-45,5", "-45.50"),
    ("1\u00a0250 UZS", "1250.00"),
])
def test_amount_ok(raw, expected):
    assert parse_amount(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", [None, "", "  ", "-", "n/a", "NA", "null", "None"])
def test_amount_empty(raw):
    assert parse_amount(raw) is None


@pytest.mark.parametrize("raw", ["abc", "1,2345", "12.345,678", "1234,567", "1..2"])
def test_amount_bad(raw):
    with pytest.raises(ValueError):
        parse_amount(raw)


def test_amount_numbers():
    assert parse_amount(5) == Decimal("5.00")
    assert parse_amount(Decimal("2.5")) == Decimal("2.50")
    with pytest.raises(ValueError):
        parse_amount(Decimal("1.234"))


def test_datetime():
    assert parse_datetime("2026-11-03 10:15") == datetime(2026, 11, 3, 10, 15)
    assert parse_datetime("2026-11-03T10:15:30") == datetime(2026, 11, 3, 10, 15, 30)
    assert parse_datetime("03.11.2026 10:15") == datetime(2026, 11, 3, 10, 15)
    assert parse_datetime("11/03/2026 10:15:30") == datetime(2026, 11, 3, 10, 15, 30)
    assert parse_datetime("2026-11-03T10:00:00Z") == datetime(2026, 11, 3, 15, 0)
    assert parse_datetime("2026-11-03T10:00:00+03:00") == datetime(2026, 11, 3, 12, 0)
    assert parse_datetime("2026-11-03T10:00:00+05:00") == datetime(2026, 11, 3, 10, 0)
    assert parse_datetime("1767225600") == datetime(2026, 1, 1, 5, 0)
    assert parse_datetime("  ") is None and parse_datetime(None) is None


@pytest.mark.parametrize("raw", ["31.11.2026 10:00", "2026-11-03", "hello", "13/45/2026 10:00"])
def test_datetime_bad(raw):
    with pytest.raises(ValueError):
        parse_datetime(raw)


def test_date():
    assert parse_date("2026-11-03") == date(2026, 11, 3)
    assert parse_date("03.11.2026") == date(2026, 11, 3)
    assert parse_date("11/03/2026") == date(2026, 11, 3)
    assert parse_date("") is None
    with pytest.raises(ValueError):
        parse_date("2026/11/03")


@pytest.mark.parametrize("raw, expected", [
    ("1.5", 1.5), ("1,5", 1.5), ("2.25 kg", 2.25), ("1500g", 1.5), ("0.7KG", 0.7),
    ("700 G", 0.7), ("3", 3.0),
])
def test_weight(raw, expected):
    assert parse_weight(raw) == expected


def test_weight_edge():
    assert parse_weight("") is None
    with pytest.raises(ValueError):
        parse_weight("heavy")


@pytest.mark.parametrize("raw, expected", [
    ("+998 90 123 45 67", "+998901234567"),
    ("90-123-45-67", "+998901234567"),
    ("8 90 123-45-67", "+998901234567"),
    ("n/a", None), ("12345", None), (None, None),
])
def test_phone(raw, expected):
    assert normalize_phone(raw) == expected