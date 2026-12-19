"""T10: the pipeline.  python -m shipfast.main --data data --out out --api-url URL --api-key KEY [--dsn DSN]"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import sys

import pandas as pd

from .api import ApiClient
from .cleaning import CLEAN_COLUMNS, clean_shipments, load_reference, read_shipments
from .events import METRIC_COLUMNS, delivery_metrics, read_events
from .report import REPORT_COLUMNS, carrier_report


def _missing(v) -> bool:
    if v is None:
        return True
    try:
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def _txt(v) -> str:
    return "" if _missing(v) else str(v)


def _dt(v) -> str:
    return "" if _missing(v) else pd.Timestamp(v).strftime("%Y-%m-%d %H:%M:%S")


def _date(v) -> str:
    return "" if _missing(v) else pd.Timestamp(v).strftime("%Y-%m-%d")


def _num(v, digits: int) -> str:
    return "" if _missing(v) else f"{float(v):.{digits}f}"


def _bool(v) -> str:
    return "" if _missing(v) else ("true" if bool(v) else "false")


def _write_csv(path: pathlib.Path, header: list, rows) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def run(data_dir, out_dir, api_url, api_key, dsn=None) -> dict:
    data = pathlib.Path(data_dir)
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 1. reference data + shipments -> T4
    carriers, cities = load_reference(data)
    raw = read_shipments(data / "shipments.csv")
    clean, rejects = clean_shipments(raw, carriers, cities)
    print(f"shipments: {len(raw)} read, {len(clean)} clean, {len(rejects)} rejected")

    # 2. events -> T5, T6
    events, stats = read_events(data / "events")
    metrics = delivery_metrics(clean, events)
    print(f"events: {stats}")

    # 3. carrier report with rates from the API -> T7, T8
    client = ApiClient(api_url, api_key)
    report = carrier_report(clean, metrics, carriers, client.get_rate)

    # 4. customers -> T7
    customers = client.get_all_customers()
    print(f"customers: {len(customers)}")

    # 5. optional PostgreSQL load -> T9
    if dsn:
        from .load import load_shipments
        load_shipments(clean, dsn)
        print("loaded into PostgreSQL")

    # ---- output files
    _write_csv(out / "clean_shipments.csv", CLEAN_COLUMNS, (
        [_txt(r["shipment_id"]), _txt(r["customer_phone"]), _txt(r["carrier_code"]),
         _txt(r["origin_city"]), _txt(r["dest_city"]), _dt(r["created_at"]),
         _date(r["promised_date"]), _num(r["weight_kg"], 3), _num(r["cost"], 2),
         _txt(r["currency"]), _txt(r["status"]), _dt(r["updated_at"])]
        for r in clean.to_dict("records")))

    _write_csv(out / "rejects.csv", ["row", "shipment_id", "reason"], (
        [int(r["row"]), _txt(r["shipment_id"]), _txt(r["reason"])] for r in rejects.to_dict("records")))

    _write_csv(out / "delivery_metrics.csv", METRIC_COLUMNS, (
        [_txt(r["shipment_id"]), _dt(r["delivered_at"]), _num(r["transit_hours"], 2), _bool(r["on_time"])]
        for r in metrics.to_dict("records")))

    _write_csv(out / "carrier_report.csv", REPORT_COLUMNS, (
        [_txt(r["carrier_code"]), _txt(r["carrier_name"]), int(r["shipments"]), int(r["delivered"]),
         _num(r["on_time_rate"], 4), _num(r["avg_transit_hours"], 2), _num(r["revenue_usd"], 2)]
        for r in report.to_dict("records")))

    by_reason = {k: int(v) for k, v in sorted(rejects["reason"].value_counts().items())}
    summary = {
        "rows_read": int(len(raw)),
        "clean": int(len(clean)),
        "rejected": int(len(rejects)),
        "rejects_by_reason": by_reason,
        "events": {k: int(v) for k, v in stats.items()},
        "customers": int(len(customers)),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="ShipFast pipeline")
    p.add_argument("--data", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--api-url", required=True)
    p.add_argument("--api-key", required=True)
    p.add_argument("--dsn", default=None)
    a = p.parse_args(argv)
    run(a.data, a.out, a.api_url, a.api_key, a.dsn)
    return 0


if __name__ == "__main__":
    sys.exit(main())