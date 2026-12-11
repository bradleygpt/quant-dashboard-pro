"""A transient SEC failure must not be cached as if it were data.

get_ticker_to_cik_map() returned {} on any error and st.cache_data kept that {} for
7 days, so one SEC hiccup made every ticker "not found in SEC database" for a week.
fetch_company_facts() likewise cached a timeout/429 error dict for 24 hours.
"""
from unittest import mock

import pytest

import edgar_data


class _Resp:
    def __init__(self, payload=None, status=200):
        self._payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


TICKERS = {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}}


@pytest.fixture(autouse=True)
def _clear_caches():
    for name in ("get_ticker_to_cik_map", "_ticker_to_cik_map_cached",
                 "fetch_company_facts", "_fetch_company_facts_cached"):
        fn = getattr(edgar_data, name, None)
        if fn is not None and hasattr(fn, "clear"):
            fn.clear()
    yield


def test_cik_map_recovers_after_a_failed_fetch():
    responses = [ConnectionError("SEC timeout"), _Resp(TICKERS)]

    def fake_get(*a, **k):
        r = responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    with mock.patch.object(edgar_data.requests, "get", side_effect=fake_get):
        assert edgar_data.get_ticker_to_cik_map() == {}            # failure still reads as empty
        assert edgar_data.get_ticker_to_cik_map() == {"AAPL": "0000320193"}


def test_company_facts_recovers_after_a_throttled_fetch():
    calls = {"facts": 0}

    def fake_get(url, *a, **k):
        if url.endswith("company_tickers.json"):
            return _Resp(TICKERS)
        calls["facts"] += 1
        return _Resp(status=429) if calls["facts"] == 1 else _Resp({"facts": {"ok": 1}})

    with mock.patch.object(edgar_data.requests, "get", side_effect=fake_get):
        first = edgar_data.fetch_company_facts("AAPL")
        assert "error" in first
        assert edgar_data.fetch_company_facts("AAPL") == {"facts": {"ok": 1}}


def test_a_real_not_found_is_still_an_error():
    def fake_get(url, *a, **k):
        if url.endswith("company_tickers.json"):
            return _Resp(TICKERS)
        return _Resp(status=404)

    with mock.patch.object(edgar_data.requests, "get", side_effect=fake_get):
        assert "no XBRL data" in edgar_data.fetch_company_facts("AAPL")["error"]
        assert "not found" in edgar_data.fetch_company_facts("ZZZZ")["error"]
