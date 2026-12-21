"""Missing data never scores as the best (or worst) grade, and a stock that lacks too much of a
pillar shows "Not rated" instead of a rating it has not earned (2026-12-21).

Until then every rank used na_option="bottom": a missing higher-is-better input took the top
percentile, so a stock with no price history got A+ Momentum, and ANT (listed 2026-11-19,
5 of 6 momentum inputs missing) ranked 21st of 1,294 and was rated Buy, pushing KMT and NVDA
out of their tiers on both sites.
"""
import numpy as np
import pandas as pd
import pytest

import build_cache
from config import PILLAR_METRICS, WEIGHT_PRESETS
from scoring import (FUND_RATING, NOT_RATED, _rank_order, composite_full, missing_inputs,
                     pillar_scores_full, score_universe)

ALL_INPUTS = {key: (pillar, name) for pillar, ms in PILLAR_METRICS.items() for key, name, _ in ms}


def _stock(i, sector="Industrials", **over):
    """A stock with every input the source supplies (revenueQuarterlyGrowth never is)."""
    rec = {"shortName": f"Co {i}", "sector": sector, "industry": "X", "type": "stock",
           "marketCap": 5e10, "currentPrice": 100.0 + i,
           "forwardPE": 14.0 + i, "trailingPE": 15.0 + i, "pegRatio": 1.0 + 0.1 * i,
           "priceToBook": 2.0 + 0.1 * i, "priceToSalesTrailing12Months": 3.0 + 0.2 * i,
           "enterpriseToEbitda": 10.0 + i, "enterpriseToRevenue": 2.0 + 0.1 * i,
           "revenueGrowth": 0.08 + 0.01 * i, "earningsGrowth": 0.10 + 0.01 * i,
           "revenueQuarterlyGrowth": None, "earningsQuarterlyGrowth": 0.05 + 0.01 * i,
           "grossMargins": 0.4 + 0.01 * i, "operatingMargins": 0.15 + 0.01 * i,
           "profitMargins": 0.1 + 0.01 * i, "returnOnEquity": 0.12 + 0.01 * i,
           "returnOnAssets": 0.05 + 0.005 * i,
           "momentum_1m": 0.01 * i, "momentum_3m": 0.02 * i, "momentum_6m": 0.03 * i,
           "momentum_12m": 0.04 * i, "momentum_vs_sma50": 0.01 * i, "momentum_vs_sma200": 0.02 * i,
           "analyst_mean_target_upside": 0.01 * i, "analyst_recommendation_score": 3.0 - 0.1 * i,
           "earnings_surprise_pct": 0.01 * i, "analyst_count": 5 + i}
    rec.update(over)
    return rec


def _fund(i, momentum):
    return {"shortName": f"Fund {i}", "sector": "ETF", "industry": "Leveraged", "type": "etf",
            "marketCap": 5e9, "currentPrice": 50.0 + i, "momentum_1m": momentum,
            "momentum_3m": momentum, "momentum_6m": momentum, "momentum_12m": momentum,
            "momentum_vs_sma50": momentum, "momentum_vs_sma200": momentum, "analyst_count": 0}


NO_MOMENTUM = {k: None for k, _, _ in PILLAR_METRICS["Momentum"]}


def _universe(n=20, **extra):
    data = {f"S{i:02d}": _stock(i) for i in range(n)}
    data.update(extra)
    return data


def test_a_missing_higher_is_better_input_is_not_graded_at_all():
    data = _universe(NEW=_stock(5, momentum_6m=None))
    scored = score_universe(data)
    assert pd.isna(scored.at["NEW", "pct|Momentum|6-Month Return"])
    assert pd.isna(scored.at["NEW", "metric|Momentum|6-Month Return"])
    # the pillar is the average of the five inputs it has
    assert scored.at["NEW", "Momentum_inputs"] == 5
    assert pd.notna(scored.at["NEW", "Momentum_score"])


def test_a_stock_with_no_momentum_does_not_get_a_momentum_grade_or_a_rating():
    data = _universe(NEW=_stock(19, **NO_MOMENTUM))     # best on everything it has
    scored = score_universe(data)
    assert pd.isna(scored.at["NEW", "Momentum_score"])
    assert pd.isna(scored.at["NEW", "Momentum_grade"])
    assert pd.isna(scored.at["NEW", "composite_score"])
    assert scored.at["NEW", "overall_rating"] == NOT_RATED


def test_before_the_fix_this_stock_would_have_ranked_first():
    """The old rule, reproduced here, put missing momentum at the 100th percentile."""
    col = pd.Series([0.01 * i for i in range(20)] + [np.nan])
    assert col.rank(pct=True, na_option="bottom").iloc[-1] == 1.0
    assert pd.isna(col.rank(pct=True).iloc[-1])


def test_a_missing_lower_is_better_input_is_not_graded_worst_either():
    data = _universe(NEW=_stock(5, trailingPE=None))
    scored = score_universe(data)
    assert pd.isna(scored.at["NEW", "metric|Valuation|Trailing P/E"])
    assert scored.at["NEW", "Valuation_inputs"] == 6


def test_a_pillar_needs_half_its_inputs():
    """Momentum has 6 inputs, so 3 grade it and 2 do not (ANT will have the 1-month return,
    the 50-day average and then the 3-month return before it is rated, around February)."""
    three = dict(NO_MOMENTUM, momentum_1m=0.5, momentum_3m=0.5, momentum_vs_sma50=0.5)
    two = dict(NO_MOMENTUM, momentum_1m=0.5, momentum_vs_sma50=0.5)
    scored = score_universe(_universe(THREE=_stock(5, **three), TWO=_stock(5, **two)))
    assert pd.notna(scored.at["THREE", "Momentum_score"])
    assert pd.isna(scored.at["TWO", "Momentum_score"])
    assert scored.at["TWO", "overall_rating"] == NOT_RATED


def test_an_input_the_source_never_supplies_does_not_count():
    """revenueQuarterlyGrowth is blank for every stock, so Growth has 3 inputs and a
    loss-maker with only revenue growth (1 of 3) is graded on it."""
    loss_maker = _stock(5, earningsGrowth=None, earningsQuarterlyGrowth=None)
    full = pillar_scores_full(_universe(LOSS=loss_maker))
    assert [k for k, _ in full["sourced"]["Growth"]] == ["revenueGrowth", "earningsGrowth",
                                                          "earningsQuarterlyGrowth"]
    assert pd.notna(full["scores"].at["LOSS", "Growth"])


def test_a_stock_is_not_rated_only_where_the_weights_use_the_missing_pillar():
    no_eps = {k: None for k, _, _ in PILLAR_METRICS["EPS Revisions"]}
    data = _universe(NEW=_stock(19, **no_eps))
    m_heavy = WEIGHT_PRESETS["m_heavy"]["weights"]
    assert m_heavy["EPS Revisions"] == 0
    assert score_universe(data).at["NEW", "overall_rating"] == NOT_RATED
    assert score_universe(data, m_heavy).at["NEW", "overall_rating"] != NOT_RATED


def test_a_not_rated_stock_never_takes_a_top_25_place():
    data = {f"S{i:02d}": _stock(i % 20) for i in range(40)}
    data["NEW"] = _stock(99, **NO_MOMENTUM)
    scored = score_universe(data)
    buys = scored[scored["overall_rating"].str.contains("Buy")]
    assert len(buys) == 25 and "NEW" not in buys.index


def test_missing_inputs_names_what_is_missing():
    data = _universe(NEW=_stock(5, **NO_MOMENTUM, earningsGrowth=None))
    full = pillar_scores_full(data)
    scored = score_universe(data)
    miss = missing_inputs(scored.loc["NEW"], full["sourced"])
    assert miss["Momentum"] == [n for _, n, _ in PILLAR_METRICS["Momentum"]]
    assert miss["Growth"] == ["Earnings Growth (QoQ)"]        # never revenueQuarterlyGrowth
    assert missing_inputs(scored.loc["S05"], full["sourced"]) == {}


def test_funds_get_no_stock_grade_composite_or_rating():
    data = _universe(**{f"F{i}": _fund(i, 0.01 * i) for i in range(12)}, TQQQ=_fund(99, 3.0))
    scored = score_universe(data)
    funds = scored[scored["sector"] == "ETF"]
    assert len(funds) == 13
    assert funds["composite_score"].isna().all()
    assert (funds["overall_rating"] == FUND_RATING).all()
    for p in PILLAR_METRICS:
        assert funds[f"{p}_score"].isna().all() and funds[f"{p}_grade"].isna().all()
    assert funds["fair_value"].isna().all() and funds["buy_point"].isna().all()


def test_funds_do_not_move_any_stock_grade_even_in_a_small_sector():
    """A stock in a sector under 10 names is ranked against all stocks; funds never join."""
    stocks = _universe(STEL=_stock(7, sector=""))
    funds = {f"F{i}": _fund(i, 0.01 * i) for i in range(12)} | {"SOXL": _fund(99, -0.9)}
    a, b = score_universe(stocks), score_universe(stocks | funds)
    cols = [c for c in a.columns if c.startswith(("pct|", "metric|")) or c.endswith(("_score", "_grade"))]
    pd.testing.assert_frame_equal(a.loc[list(stocks), cols], b.loc[list(stocks), cols])


def test_ties_break_on_the_full_composite_then_the_ticker():
    df = pd.DataFrame({"composite_score": [8.47, 8.47, 8.47, np.nan],
                       "composite_unrounded": [8.4712, 8.4688, 8.4712, np.nan]},
                      index=["NUE", "KMT", "AAA", "ZZZ"])
    assert _rank_order(df) == ["AAA", "NUE", "KMT", "ZZZ"]


def test_adding_a_stock_cannot_swap_two_tied_stocks():
    """Two stocks with identical inputs tie exactly; the ticker decides, whatever is added."""
    base = {f"S{i:02d}": _stock(i % 20) for i in range(40)}
    base["KMT"] = _stock(19)
    base["NUE"] = _stock(19)
    for extra in ({}, {"X1": _stock(3)}, {"X1": _stock(3), "X2": _stock(18)}):
        order = _rank_order(score_universe(base | extra))
        assert order.index("KMT") < order.index("NUE")


def test_composite_is_blank_when_a_weighted_pillar_is_blank():
    pillars = pd.DataFrame({"Valuation": [6.0, 6.0], "Growth": [7.0, np.nan],
                            "Profitability": [8.0, 8.0], "Momentum": [9.0, 9.0],
                            "EPS Revisions": [5.0, 5.0]}, index=["A", "B"])
    eq = WEIGHT_PRESETS["equal"]["weights"]
    c = composite_full(pillars, eq)
    assert c["A"] == pytest.approx(7.0) and pd.isna(c["B"])


def test_the_scorer_and_the_bake_read_one_pillar_computation():
    """bake.unrounded_pillars returns pillar_scores_full's scores; rounded, they are exactly
    score_universe's pillar columns (the bake logs mismatches, which must be 0)."""
    data = _universe(NEW=_stock(19, **NO_MOMENTUM), F1=_fund(1, 0.2))
    scored = score_universe(data)
    full = pillar_scores_full(data)["scores"]
    for p in PILLAR_METRICS:
        a, b = full[p].round(2), scored[f"{p}_score"].reindex(full.index)
        assert ((a - b).abs() > 1e-9).sum() == 0
        assert (a.isna() == b.isna()).all()


@pytest.mark.parametrize("n,expect", [(21, None), (132, None), (239, None),
                                      (240, ("ret", 238)), (251, ("ret", 249)), (260, ("ret", 252))])
def test_a_12_month_return_needs_a_near_full_year(n, expect):
    assert build_cache._momentum_12m(n, lambda days: ("ret", days)) == expect


def test_a_one_month_listing_gets_no_12_month_return_from_the_batch_history():
    out = build_cache._price_fields(pd.Series(np.linspace(100, 174, 21)))
    assert out["momentum_12m"] is None and out["currentPrice"] == 174.0
    out = build_cache._price_fields(pd.Series(np.linspace(100, 120, 251)))
    assert out["momentum_12m"] == pytest.approx(round(120 / out_first(100, 120, 251) - 1, 4))


def out_first(a, b, n):
    """The close the near-full-year fallback measures from: index 1 of n (n - 2 days back)."""
    return float(np.linspace(a, b, n)[1])
