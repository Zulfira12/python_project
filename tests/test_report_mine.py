from datetime import datetime

import pandas as pd

from shipfast.report import carrier_report

CARRIERS = [{"code": "SWF", "name": "Swift Cargo"}, {"code": "ORZ", "name": "Orzu Express"}]


def fake_rate(day, currency):
    return 1.0 if currency == "USD" else 10000.0


def test_carrier_report():
    t = datetime(2026, 11, 1, 10, 0)
    clean = pd.DataFrame({
        "shipment_id": ["SF-1", "SF-2", "SF-3"],
        "carrier_code": ["SWF", "SWF", "SWF"],
        "created_at": [t, t, t],
        "cost": [20000, 10, 999],
        "currency": ["UZS", "USD", "USD"],
        "status": ["delivered", "created", "cancelled"],
    })
    metrics = pd.DataFrame({
        "shipment_id": ["SF-1", "SF-2", "SF-3"],
        "delivered_at": [datetime(2026, 11, 2, 8, 30), None, None],
        "transit_hours": [22.5, None, None],
        "on_time": [True, None, None],
    })
    rep = carrier_report(clean, metrics, CARRIERS, fake_rate)

    assert rep["carrier_code"].tolist() == ["ORZ", "SWF"]          # sorted, includes empty carrier
    orz, swf = rep.iloc[0], rep.iloc[1]

    assert (orz["shipments"], orz["delivered"], orz["revenue_usd"]) == (0, 0, 0.0)
    assert orz["on_time_rate"] is None and orz["avg_transit_hours"] is None

    assert (swf["shipments"], swf["delivered"]) == (2, 1)           # cancelled excluded
    assert swf["on_time_rate"] == 1.0
    assert swf["avg_transit_hours"] == 22.5
    assert swf["revenue_usd"] == 12.0                               # 20000/10000 + 10/1