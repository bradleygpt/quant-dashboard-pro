"""The holdings added on 2026-12-20 are in the universe, on the right side of it.

The universe is the set of rows the V2 and V3 sites can price, so a holding missing from it has no
value on the Portfolio page. A fund filed as a stock would be ranked, valued and given a buy point
as if it were a company.
"""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import build_cache
from scoring import score_universe

HELD_STOCKS = {"ANT", "SPCX", "MSTR"}
HELD_FUNDS = {"TQQQ", "SPXL", "SOXL", "IBIT"}
PORTFOLIO_STOCKS_BEFORE = {"CLS", "IREN", "ASTS", "RKLB", "BMNR", "ONDS", "CRDO", "LITE", "TH"}


def test_no_ticker_is_both_a_stock_and_a_fund():
    assert set(build_cache.ALL_STOCKS) & set(build_cache.ALL_ETFS) == set()


def test_held_stocks_are_in_the_stock_universe():
    assert HELD_STOCKS <= set(build_cache.ALL_STOCKS)


def test_held_funds_are_in_the_fund_universe():
    assert HELD_FUNDS <= set(build_cache.ALL_ETFS)


def test_the_earlier_portfolio_names_stay():
    assert PORTFOLIO_STOCKS_BEFORE <= set(build_cache.PORTFOLIO_STOCKS)


@pytest.mark.parametrize("ticker", sorted(HELD_FUNDS))
def test_a_fund_record_is_an_etf_with_a_price_and_no_company_fields(ticker, monkeypatch):
    info = {"shortName": ticker, "category": "Trading--Leveraged Equity", "totalAssets": 5e9,
            # a fund's .info can carry company-looking ratios; none may reach the record
            "trailingPE": 30.0, "priceToBook": 8.0, "recommendationMean": 1.5, "sector": "Technology"}
    monkeypatch.setattr(build_cache, "BATCH_HIST", {ticker: pd.Series(np.linspace(40, 50, 251))})
    monkeypatch.setattr(build_cache.yf, "Ticker", lambda _t: SimpleNamespace(info=info))

    record = build_cache.fetch_etf(ticker)

    assert record["sector"] == "ETF" and record["type"] == "etf"
    assert record["currentPrice"] == 50.0
    for field in ("trailingPE", "priceToBook", "revenueGrowth", "returnOnEquity",
                  "analyst_mean_target_upside", "analyst_recommendation_score"):
        assert record[field] is None, field


def _company(i):
    return {"shortName": f"Co {i}", "sector": "Technology", "industry": "Software", "type": "stock",
            "marketCap": 5e10, "currentPrice": 100.0 + i, "trailingPE": 15.0 + i, "forwardPE": 14.0 + i,
            "priceToBook": 2.0 + 0.1 * i, "priceToSalesTrailing12Months": 3.0 + 0.2 * i,
            "enterpriseToEbitda": 10.0 + i, "revenueGrowth": 0.08 + 0.01 * i,
            "earningsGrowth": 0.10 + 0.01 * i, "operatingMargins": 0.15 + 0.01 * i,
            "returnOnEquity": 0.12 + 0.01 * i, "momentum_3m": 0.01 * i, "momentum_12m": 0.02 * i,
            "analyst_mean_target_upside": 0.05, "analyst_count": 10}


def _fund(i, momentum):
    return {"shortName": f"Fund {i}", "sector": "ETF", "industry": "Trading--Leveraged Equity",
            "type": "etf", "marketCap": 5e9, "currentPrice": 50.0 + i, "momentum_3m": momentum,
            "momentum_12m": momentum, "analyst_count": 0}


def test_a_fund_gets_no_fair_value_buy_point_or_buy_tier():
    data = {f"S{i}": _company(i) for i in range(12)}
    data |= {f"F{i}": _fund(i, 0.01 * i) for i in range(12)}
    data["TQQQ"] = _fund(99, 3.0)             # the best momentum in the whole universe

    scored = score_universe(data)

    funds = scored[scored["sector"] == "ETF"]
    assert len(funds) == 13
    assert funds["fair_value"].isna().all()
    assert funds["buy_point"].isna().all()
    assert not funds["overall_rating"].str.contains("Buy").any()


def test_a_leveraged_fund_does_not_move_the_grades_of_stocks_in_a_real_sector():
    """Ranks are taken within a sector of 10 or more names, so a fund only meets other funds."""
    stocks = {f"S{i}": _company(i) for i in range(12)}
    funds = {f"F{i}": _fund(i, 0.01 * i) for i in range(12)}
    before = score_universe(stocks | funds)
    after = score_universe(stocks | funds | {"TQQQ": _fund(98, 3.0), "SOXL": _fund(99, -0.9)})

    columns = [c for c in before.columns if c.startswith(("pct|", "metric|")) or c.endswith(("_score", "_grade"))]
    assert columns
    pd.testing.assert_frame_equal(before.loc[list(stocks), columns], after.loc[list(stocks), columns])
