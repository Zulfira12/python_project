"""T8: carrier report."""
from __future__ import annotations

import pandas as pd

REPORT_COLUMNS = ["carrier_code", "carrier_name", "shipments", "delivered", "on_time_rate",
                  "avg_transit_hours", "revenue_usd"]


def _missing(value) -> bool:
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def carrier_report(clean: pd.DataFrame, metrics: pd.DataFrame, carriers: list[dict], get_rate) -> pd.DataFrame:
    """T8. One row per carrier in carriers.json (cancelled shipments excluded everywhere).
    get_rate(date, currency) -> float: units of `currency` per 1 USD."""
    df = clean.merge(metrics, on="shipment_id", how="left")
    df = df[df["status"] != "cancelled"]

    by_code: dict[str, list[dict]] = {}
    for rec in df.to_dict("records"):
        by_code.setdefault(str(rec["carrier_code"]).strip().upper(), []).append(rec)

    rate_cache: dict = {}

    def rate(day, currency):
        key = (day, currency)
        if key not in rate_cache:
            rate_cache[key] = float(get_rate(day, currency))
        return rate_cache[key]

    rows = []
    for carrier in sorted(carriers, key=lambda c: c["code"]):
        recs = by_code.get(str(carrier["code"]).strip().upper(), [])

        delivered = [r for r in recs if not _missing(r.get("delivered_at"))]

        judged = [r["on_time"] for r in recs if not _missing(r.get("on_time"))]
        on_time_rate = round(sum(1 for v in judged if v) / len(judged), 4) if judged else None

        hours = [float(r["transit_hours"]) for r in delivered if not _missing(r.get("transit_hours"))]
        avg_hours = round(sum(hours) / len(hours), 2) if hours else None

        revenue = 0.0
        for r in recs:
            day = pd.Timestamp(r["created_at"]).date()
            revenue += float(r["cost"]) / rate(day, r["currency"])

        rows.append({
            "carrier_code": carrier["code"],
            "carrier_name": carrier["name"],
            "shipments": len(recs),
            "delivered": len(delivered),
            "on_time_rate": on_time_rate,
            "avg_transit_hours": avg_hours,
            "revenue_usd": round(revenue, 2) if recs else 0.0,
        })

    out = pd.DataFrame(rows, columns=REPORT_COLUMNS)
    for col in ("on_time_rate", "avg_transit_hours"):
        out[col] = pd.Series([r[col] for r in rows], index=out.index, dtype=object)
    return out