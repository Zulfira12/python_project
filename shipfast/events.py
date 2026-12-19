"""T5-T6: tracking events and delivery metrics."""
from __future__ import annotations

import datetime as dt
import json
import pathlib

import pandas as pd

from .parsing import parse_datetime

EVENT_COLUMNS = ["event_id", "shipment_id", "type", "ts"]
METRIC_COLUMNS = ["shipment_id", "delivered_at", "transit_hours", "on_time"]


# ------------------------------------------------------------------- T5
def _is_empty(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def read_events(folder) -> tuple[pd.DataFrame, dict]:
    """T5. Read every *.jsonl file in `folder` -> (events, stats). See DATASET.md section 3."""
    files = sorted(pathlib.Path(folder).glob("*.jsonl"), key=lambda p: p.name)
    stats = {"files": len(files), "lines": 0, "bad_lines": 0, "duplicates": 0, "events": 0}
    seen: set = set()
    rows: list[dict] = []

    for path in files:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():                 # blank lines are skipped, not counted
                    continue
                stats["lines"] += 1

                try:
                    obj = json.loads(line)
                except ValueError:
                    stats["bad_lines"] += 1
                    continue
                if not isinstance(obj, dict) or any(_is_empty(obj.get(k)) for k in EVENT_COLUMNS):
                    stats["bad_lines"] += 1
                    continue
                try:
                    hash(obj["event_id"])
                    ts = parse_datetime(obj["ts"])
                except (ValueError, TypeError):
                    stats["bad_lines"] += 1
                    continue
                if ts is None:
                    stats["bad_lines"] += 1
                    continue

                event_id = obj["event_id"]
                if event_id in seen:                 # keep the FIRST occurrence
                    stats["duplicates"] += 1
                    continue
                seen.add(event_id)
                rows.append({"event_id": event_id, "shipment_id": obj["shipment_id"],
                             "type": obj["type"], "ts": ts})

    events = pd.DataFrame(rows, columns=EVENT_COLUMNS)
    events["ts"] = pd.to_datetime(events["ts"])
    events = events.sort_values(["ts", "event_id"], kind="stable").reset_index(drop=True)
    stats["events"] = len(events)
    return events, stats


# ------------------------------------------------------------------- T6
def _to_dt(value):
    """Timestamp / datetime -> python datetime, or None."""
    if value is None:
        return None
    t = pd.Timestamp(value)
    if pd.isna(t):
        return None
    return t.to_pydatetime()


def _to_date(value):
    """date / datetime / Timestamp -> date, or None."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return pd.Timestamp(value).date()


def delivery_metrics(clean: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """T6. One row per shipment in `clean`: delivered_at, transit_hours, on_time."""
    delivered: dict = {}
    if len(events):
        sub = events[events["type"] == "delivered"]
        for sid, ts in zip(sub["shipment_id"], sub["ts"]):
            t = _to_dt(ts)
            if t is not None:
                delivered.setdefault(sid, []).append(t)

    ids, dels, hours, ons = [], [], [], []
    for rec in clean.sort_values("shipment_id", kind="stable").to_dict("records"):
        sid = rec["shipment_id"]
        created = _to_dt(rec["created_at"])
        promised = _to_date(rec.get("promised_date"))

        delivered_at = None
        if rec["status"] != "cancelled" and created is not None:
            candidates = [t for t in delivered.get(sid, []) if t >= created]   # ignore events before creation
            if candidates:
                delivered_at = min(candidates)

        transit = None
        on_time = None
        if delivered_at is not None:
            transit = round((delivered_at - created).total_seconds() / 3600, 2)
            if promised is not None:
                on_time = delivered_at.date() <= promised

        ids.append(sid)
        dels.append(delivered_at)
        hours.append(transit)
        ons.append(on_time)

    return pd.DataFrame({
        "shipment_id": pd.Series(ids, dtype=object),
        "delivered_at": pd.Series(dels, dtype=object),
        "transit_hours": pd.Series(hours, dtype=object),
        "on_time": pd.Series(ons, dtype=object),
    }, columns=METRIC_COLUMNS)