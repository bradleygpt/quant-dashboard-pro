"""A throttled quarterly-statement fetch must not erase the cached quarterly history.

fetch_stock() swallows a failed quarterly_income_stmt into quarterly_history=[] while
the rest of the record succeeds, so the nightly rebuild used to write [] over the
last-known 12 quarters (the same silent-shrink pattern as the VIX3M incident).
"""
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd
import pytest

import build_cache


def _prev_history(n=12):
    dates = pd.date_range(end="2026-09-30", periods=n, freq="QE")[::-1]
    return [{"date": str(d.date()), "revenueRaw": 100.0 + i} for i, d in enumerate(dates)]


class _Throttled:
    info = {"marketCap": 5e10, "shortName": "X Corp", "sector": "Technology",
            "currentPrice": 100.0, "targetMeanPrice": 110.0}

    @property
    def quarterly_income_stmt(self):
        raise RuntimeError("Too Many Requests")

    quarterly_balance_sheet = property(lambda self: pd.DataFrame())
    earnings_dates = property(lambda self: None)


@pytest.fixture
def env(monkeypatch):
    close = pd.Series(np.linspace(80, 100, 260))
    monkeypatch.setattr(build_cache, "BATCH_HIST", {"X": close})
    monkeypatch.setattr(build_cache, "PREV_CACHE", {"X": {"quarterly_history": _prev_history()}})
    monkeypatch.setattr(build_cache.yf, "Ticker", lambda t: _Throttled())
    monkeypatch.setattr(build_cache, "FAILS", build_cache._collections.Counter())


def test_empty_fresh_history_keeps_the_previous_quarters(env):
    rec = build_cache.fetch_stock("X")
    assert rec is not None
    assert len(rec["quarterly_history"]) == 12
    assert rec["quarterly_history"] == _prev_history()
    assert build_cache.FAILS["quarterly_history_kept_prev"] == 1


def test_shorter_fresh_history_is_backfilled_not_truncated():
    prev = _prev_history(12)
    fresh = [{"date": "2026-12-31", "revenueRaw": 999.0}] + prev[:4]   # 1 new + 4 overlapping
    merged = build_cache.merge_quarterly_history(fresh, prev)
    assert [q["date"] for q in merged] == ["2026-12-31"] + [q["date"] for q in prev[:11]]
    assert merged[0]["revenueRaw"] == 999.0            # fresh values win
    assert len(merged) == 12


def test_no_previous_history_returns_fresh_as_is():
    fresh = _prev_history(5)
    assert build_cache.merge_quarterly_history(fresh, None) == fresh
    assert build_cache.merge_quarterly_history([], None) == []
