from datetime import date

import pytest
import requests

from shipfast.api import ApiClient, ApiError


class Resp:
    def __init__(self, status=200, data=None, headers=None):
        self.status_code = status
        self._data = data if data is not None else {}
        self.headers = headers or {}

    def json(self):
        return self._data


def make_client(monkeypatch, responses):
    calls, sleeps = [], []
    it = iter(responses)

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        r = next(it)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(requests, "get", fake_get)
    return ApiClient("http://x", "key", sleep=sleeps.append), calls, sleeps


def test_success_sends_key_and_timeout(monkeypatch):
    c, calls, _ = make_client(monkeypatch, [Resp(200, {"ok": 1})])
    assert c.get_json("/ping") == {"ok": 1}
    assert calls[0]["url"] == "http://x/ping"
    assert calls[0]["headers"]["X-API-Key"] == "key" and calls[0]["timeout"] == 2.0


def test_retry_backoff_then_success(monkeypatch):
    c, calls, sleeps = make_client(monkeypatch, [Resp(503), Resp(500), Resp(200, {"ok": 1})])
    assert c.get_json("/ping") == {"ok": 1}
    assert len(calls) == 3 and sleeps == [0.5, 1.0]


def test_retry_after_header(monkeypatch):
    c, _, sleeps = make_client(monkeypatch, [Resp(429, headers={"Retry-After": "3"}), Resp(200, {})])
    c.get_json("/ping")
    assert sleeps == [3.0]


def test_gives_up_after_max_retries(monkeypatch):
    c, calls, sleeps = make_client(monkeypatch, [Resp(503)] * 5)
    with pytest.raises(ApiError) as e:
        c.get_json("/ping")
    assert e.value.status == 503 and len(calls) == 5 and len(sleeps) == 4


def test_timeout_gives_status_none(monkeypatch):
    c, calls, _ = make_client(monkeypatch, [requests.Timeout()] * 5)
    with pytest.raises(ApiError) as e:
        c.get_json("/ping")
    assert e.value.status is None and len(calls) == 5


def test_other_status_no_retry(monkeypatch):
    c, calls, sleeps = make_client(monkeypatch, [Resp(401)])
    with pytest.raises(ApiError) as e:
        c.get_json("/ping")
    assert e.value.status == 401 and len(calls) == 1 and sleeps == []


def test_rates_fallback_and_cache(monkeypatch):
    c, calls, _ = make_client(monkeypatch, [Resp(404), Resp(404), Resp(200, {"rates": {"UZS": 12000.0}})])
    assert c.get_rates(date(2026, 11, 3)) == {"UZS": 12000.0}
    assert calls[2]["params"] == {"date": "2026-11-01"}
    assert c.get_rate(date(2026, 11, 3), "UZS") == 12000.0
    assert len(calls) == 3                                   # cache: no new request


def test_rates_all_404(monkeypatch):
    c, calls, _ = make_client(monkeypatch, [Resp(404)] * 8)
    with pytest.raises(ApiError):
        c.get_rates(date(2026, 11, 3))
    assert len(calls) == 8


def test_usd_needs_no_request(monkeypatch):
    c, calls, _ = make_client(monkeypatch, [])
    assert c.get_rate(date(2026, 11, 3), "USD") == 1.0 and calls == []


def test_customers_pagination(monkeypatch):
    c, calls, _ = make_client(monkeypatch, [
        Resp(200, {"items": [1, 2], "page": 1, "next_page": 2}),
        Resp(200, {"items": [3], "page": 2, "next_page": None}),
    ])
    assert c.get_all_customers() == [1, 2, 3]
    assert [x["params"] for x in calls] == [{"page": 1}, {"page": 2}]