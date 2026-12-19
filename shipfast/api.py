"""T7: client for the partner API."""
from __future__ import annotations

import datetime as dt
import time

import requests

RETRY_STATUSES = {429, 500, 502, 503, 504}


class ApiError(Exception):
    """status = last HTTP status, or None if the last attempt was a timeout / connection error."""

    def __init__(self, status=None, message: str = ""):
        super().__init__(message or f"API error (status={status})")
        self.status = status


def _retry_after(resp):
    """Retry-After header (seconds) -> float, or None."""
    try:
        raw = resp.headers.get("Retry-After")
        if raw is None:
            raw = resp.headers.get("retry-after")
        return float(raw) if raw is not None else None
    except (TypeError, ValueError, AttributeError):
        return None


def _as_date(day) -> dt.date:
    if isinstance(day, dt.datetime):
        return day.date()
    if isinstance(day, dt.date):
        return day
    return dt.date.fromisoformat(str(day).strip())


class ApiClient:
    def __init__(self, base_url, api_key, timeout=2.0, max_retries=4, backoff=0.5, sleep=time.sleep):
        self.base_url = base_url
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self._rates_cache: dict = {}

    def get_json(self, path, params=None):
        url = self.base_url + path
        last_status = None
        for attempt in range(self.max_retries + 1):
            wait = None
            try:
                resp = requests.get(url, params=params, headers={"X-API-Key": self.api_key},
                                    timeout=self.timeout)
            except (requests.Timeout, requests.ConnectionError):
                last_status = None
            else:
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code not in RETRY_STATUSES:
                    raise ApiError(resp.status_code)          # 401, 404, ...: no retry
                last_status = resp.status_code
                wait = _retry_after(resp)

            if attempt < self.max_retries:                     # wait before retry number `attempt`
                self.sleep(wait if wait is not None else self.backoff * 2 ** attempt)
        raise ApiError(last_status)

    def get_rates(self, day):
        day = _as_date(day)
        if day in self._rates_cache:
            return self._rates_cache[day]
        for back in range(8):                                  # the day itself + up to 7 days back
            d = day - dt.timedelta(days=back)
            try:
                data = self.get_json("/rates", params={"date": d.isoformat()})
            except ApiError as err:
                if err.status == 404:
                    continue
                raise
            rates = data["rates"]
            self._rates_cache[day] = rates
            self._rates_cache.setdefault(d, rates)
            return rates
        raise ApiError(404, f"no rates for {day} or the 7 days before")

    def get_rate(self, day, currency) -> float:
        currency = str(currency).strip().upper()
        if currency == "USD":
            return 1.0
        return float(self.get_rates(day)[currency])

    def get_all_customers(self) -> list:
        customers: list = []
        page = 1
        while page is not None:
            data = self.get_json("/customers", params={"page": page})
            customers.extend(data["items"])
            page = data.get("next_page")
        return customers