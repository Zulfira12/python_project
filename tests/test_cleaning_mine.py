from datetime import datetime
from decimal import Decimal

import pandas as pd
import pytest

from shipfast.cleaning import CLEAN_COLUMNS, clean_shipments

CARRIERS = [{"code": "SWF"}, {"code": "ORZ"}]
CITIES = {"Tashkent": ["toshkent"], "Bukhara": ["buxoro", "бухара"]}


def make(**kw):
    base = {"shipment_id": "SF-000001", "customer_phone": "+998 90 123 45 67", "carrier_code": "SWF",
            "origin_city": "Tashkent", "dest_city": "Bukhara", "created_at": "2026-11-01 10:00:00",
            "promised_date": "2026-11-05", "weight_kg": "1.5", "cost": "125 000", "currency": "UZS",
            "status": "Delivered", "updated_at": "2026-11-02 10:00:00"}
    base.update(kw)
    return base


def frame(*rows):
    return pd.DataFrame(list(rows), dtype=str)


def run(*rows):
    return clean_shipments(frame(*rows), CARRIERS, CITIES)


def test_missing_id():
    clean, rej = run(make(), make(shipment_id="  "))
    assert list(clean["shipment_id"]) == ["SF-000001"]
    assert rej.to_dict("records") == [{"row": 2, "shipment_id": "", "reason": "MISSING_ID"}]


def test_latest_version_wins():
    old = make(status="Created", updated_at="2026-11-01 09:00:00")
    new = make(status="in-transit", updated_at="2026-11-01 12:00:00")
    clean, rej = run(new, old)
    assert len(clean) == 1 and clean["status"].iloc[0] == "in_transit"
    assert rej.empty


def test_tie_later_row_wins():
    a = make(status="Created")
    b = make(status="Delivered")
    clean, _ = run(a, b)
    assert clean["status"].iloc[0] == "delivered"


def test_latest_invalid_rejects_shipment():
    ok = make(updated_at="2026-11-01 09:00:00")
    bad = make(weight_kg="abc", updated_at="2026-11-01 12:00:00")
    clean, rej = run(ok, bad)
    assert len(clean) == 0
    assert rej.to_dict("records") == [{"row": 2, "shipment_id": "SF-000001", "reason": "BAD_WEIGHT"}]


@pytest.mark.parametrize("overrides, reason", [
    ({"created_at": "", "weight_kg": "abc"}, "BAD_DATE"),
    ({"promised_date": "2026/11/05"}, "BAD_DATE"),
    ({"weight_kg": "0", "cost": "-"}, "BAD_WEIGHT"),
    ({"cost": "0", "carrier_code": "XXX"}, "BAD_COST"),
    ({"carrier_code": "XXX", "dest_city": "Nowhere"}, "UNKNOWN_CARRIER"),
    ({"dest_city": "Nowhere", "status": "weird"}, "UNKNOWN_CITY"),
    ({"status": "weird"}, "BAD_STATUS"),
])
def test_reason_order(overrides, reason):
    clean, rej = run(make(**overrides))
    assert len(clean) == 0
    assert rej["reason"].tolist() == [reason]


def test_normalisation():
    clean, rej = run(make(carrier_code=" orz ", origin_city="toshkent", dest_city="БУХАРА",
                          status="Canceled", currency=" usd ", cost="2 981 600", weight_kg="11361g",
                          promised_date="", customer_phone="n/a"))
    assert rej.empty and list(clean.columns) == CLEAN_COLUMNS
    assert clean["carrier_code"].iloc[0] == "ORZ"
    assert clean["origin_city"].iloc[0] == "Tashkent" and clean["dest_city"].iloc[0] == "Bukhara"
    assert clean["status"].iloc[0] == "cancelled"
    assert clean["currency"].iloc[0] == "USD"
    assert clean["cost"].iloc[0] == Decimal("2981600.00")
    assert clean["weight_kg"].iloc[0] == 11.361
    assert clean["promised_date"].iloc[0] is None
    assert clean["customer_phone"].iloc[0] is None
    assert clean["created_at"].iloc[0] == datetime(2026, 11, 1, 10, 0)