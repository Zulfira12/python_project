"""T4: shipment cleaning."""
from __future__ import annotations

import datetime as dt
import json
import pathlib

import pandas as pd

from .parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight

CLEAN_COLUMNS = ["shipment_id", "customer_phone", "carrier_code", "origin_city", "dest_city", "created_at",
                 "promised_date", "weight_kg", "cost", "currency", "status", "updated_at"]
REJECT_COLUMNS = ["row", "shipment_id", "reason"]
VALID_STATUSES = {"created", "in_transit", "delivered", "cancelled", "lost"}


def load_reference(data_dir) -> tuple[list[dict], dict]:
    """Given: returns (carriers, cities) from carriers.json and cities.json."""
    d = pathlib.Path(data_dir)
    carriers = json.loads((d / "carriers.json").read_text(encoding="utf-8"))["carriers"]
    cities = json.loads((d / "cities.json").read_text(encoding="utf-8"))
    return carriers, cities


def read_shipments(path) -> pd.DataFrame:
    """Given: every column as a string, empty cells as "" (not NaN)."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


# ---------------------------------------------------------------- helpers
def _s(value) -> str:
    """Any cell -> trimmed string ('' for None/NaN)."""
    if value is None:
        return ""
    if isinstance(value, float) and value != value:
        return ""
    return str(value).strip()


def _normalize_status(value) -> str:
    s = _s(value).lower().replace("-", "_").replace(" ", "_")
    return "cancelled" if s == "canceled" else s


def _build_city_lookup(cities: dict) -> dict:
    """casefolded canonical name / alias -> canonical name (canonical names win)."""
    lookup = {}
    for canonical in cities:
        lookup[canonical.strip().casefold()] = canonical
    for canonical, aliases in cities.items():
        for alias in aliases:
            lookup.setdefault(str(alias).strip().casefold(), canonical)
    return lookup


def _updated_key(rec: dict) -> dt.datetime:
    try:
        value = parse_datetime(_s(rec.get("updated_at")))
    except ValueError:
        value = None
    return value or dt.datetime.min


def _validate(rec: dict, sid: str, carrier_codes: set, city_lookup: dict):
    """Return (reason, None) for the FIRST failing rule, or (None, clean_row)."""
    # 1. BAD_DATE
    try:
        created_at = parse_datetime(_s(rec.get("created_at")))
        promised = parse_date(_s(rec.get("promised_date")))
    except ValueError:
        return "BAD_DATE", None
    if created_at is None:
        return "BAD_DATE", None

    # 2. BAD_WEIGHT
    try:
        weight = parse_weight(_s(rec.get("weight_kg")))
    except ValueError:
        return "BAD_WEIGHT", None
    if weight is None or weight <= 0:
        return "BAD_WEIGHT", None

    # 3. BAD_COST
    try:
        cost = parse_amount(_s(rec.get("cost")))
    except ValueError:
        return "BAD_COST", None
    if cost is None or cost <= 0:
        return "BAD_COST", None

    # 4. UNKNOWN_CARRIER
    carrier = _s(rec.get("carrier_code")).upper()
    if carrier not in carrier_codes:
        return "UNKNOWN_CARRIER", None

    # 5. UNKNOWN_CITY
    origin = city_lookup.get(_s(rec.get("origin_city")).casefold())
    dest = city_lookup.get(_s(rec.get("dest_city")).casefold())
    if origin is None or dest is None:
        return "UNKNOWN_CITY", None

    # 6. BAD_STATUS
    status = _normalize_status(rec.get("status"))
    if status not in VALID_STATUSES:
        return "BAD_STATUS", None

    row = {
        "shipment_id": sid,
        "customer_phone": normalize_phone(_s(rec.get("customer_phone"))),
        "carrier_code": carrier,
        "origin_city": origin,
        "dest_city": dest,
        "created_at": created_at,
        "promised_date": promised,
        "weight_kg": weight,
        "cost": cost,
        "currency": _s(rec.get("currency")).upper(),
        "status": status,
        "updated_at": _updated_key(rec),
    }
    return None, row


# ------------------------------------------------------------------- T4
def clean_shipments(raw: pd.DataFrame, carriers: list[dict], cities: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """T4. Returns (clean, rejects). See TASKS.md for the exact rules, columns and order."""
    carrier_codes = {_s(c.get("code")).upper() for c in carriers}
    city_lookup = _build_city_lookup(cities)

    rejects: list[dict] = []
    latest: dict[str, tuple] = {}          # shipment_id -> (updated_at, row number, record)

    # Step 1 + 2: missing ids, then keep the latest version of each id
    for n, rec in enumerate(raw.to_dict("records"), start=1):
        sid = _s(rec.get("shipment_id"))
        if not sid:
            rejects.append({"row": n, "shipment_id": "", "reason": "MISSING_ID"})
            continue
        upd = _updated_key(rec)
        current = latest.get(sid)
        if current is None or upd >= current[0]:     # tie: the later row wins
            latest[sid] = (upd, n, rec)

    # Step 3: validate the kept rows
    clean_rows: list[dict] = []
    for sid, (_, n, rec) in latest.items():
        reason, row = _validate(rec, sid, carrier_codes, city_lookup)
        if reason:
            rejects.append({"row": n, "shipment_id": sid, "reason": reason})
        else:
            clean_rows.append(row)

    clean = pd.DataFrame(clean_rows, columns=CLEAN_COLUMNS)
    for col in ("customer_phone", "promised_date", "cost"):     # keep None / date / Decimal as they are
        clean[col] = pd.Series([r[col] for r in clean_rows], index=clean.index, dtype=object)
    clean = clean.sort_values("shipment_id", kind="stable").reset_index(drop=True)

    rej = pd.DataFrame(rejects, columns=REJECT_COLUMNS)
    rej["row"] = rej["row"].astype(int)
    rej = rej.sort_values("row", kind="stable").reset_index(drop=True)
    return clean, rej