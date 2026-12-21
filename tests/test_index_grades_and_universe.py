"""Index fund grades, the quarter-over-quarter revenue input, and the 2026-12-21 universe clean-up."""
import pandas as pd
import pytest

import build_cache
import build_index_weights as biw
from index_grade import fund_kind, index_grade, realized_vol_1y
from scoring import NOT_RATED, score_universe

HOLDINGS = {"TQQQ", "SPXL", "SOXL", "ANT", "SPCX", "IBIT", "MSTR"}
DELISTED = set("ACA AES AMWD APLS ARI AVB AVNS BLD BLFS CPRX CSGS CTRA DV EA GDEN HZO IRDM ITGR KVUE KW "
               "LBRDA LBRDK LEG LXP MASI MCW OGN PCRX PRA QRVO RAMP ROKU SEM SNCY STEL TBPH TECH TPH TWO "
               "VRE WBD WBS WSR INDV CYBR EXAS HOLX SEE SKX SMAR".split())
RENAMED = {"BK": "BNY", "PSTG": "P", "VSCO": "VSXY", "FDP": "DMC", "EQR": "VMRK", "HLX": "HOS",
           "IAC": "PPLI", "EXPI": "AGNT", "MMC": "MRSH"}


# ── universe ──────────────────────────────────────────────────────────────

def test_every_holding_stays_in_the_universe():
    assert HOLDINGS <= set(build_cache.ALL_STOCKS) | set(build_cache.ALL_ETFS)


def test_delisted_names_are_gone():
    assert DELISTED & set(build_cache.ALL_STOCKS) == set()


def test_renamed_names_carry_their_new_symbol():
    stocks = set(build_cache.ALL_STOCKS)
    assert set(RENAMED) & stocks == set()
    assert set(RENAMED.values()) <= stocks


def test_no_ticker_is_both_a_stock_and_a_fund():
    assert set(build_cache.ALL_STOCKS) & set(build_cache.ALL_ETFS) == set()


# ── revenue growth, quarter over quarter ──────────────────────────────────

def _q(date, rev):
    return {"date": date, "revenueRaw": rev}


def test_revenue_growth_qoq_from_two_consecutive_quarters():
    assert build_cache.revenue_growth_qoq([_q("2026-09-30", 110.0), _q("2026-06-30", 100.0)]) == 0.1


@pytest.mark.parametrize("qhist", [
    [],
    [_q("2026-09-30", 110.0)],
    [_q("2026-09-30", 110.0), _q("2026-03-31", 100.0)],      # a quarter missing in between
    [_q("2026-09-30", 110.0), _q("2026-06-30", None)],
    [_q("2026-09-30", 110.0), _q("2026-06-30", -5.0)],
    [_q("bad", 110.0), _q("2026-06-30", 100.0)],
])
def test_revenue_growth_qoq_is_blank_without_two_clean_quarters(qhist):
    assert build_cache.revenue_growth_qoq(qhist) is None


def test_the_qoq_input_is_labelled_qoq_and_the_yahoo_one_yoy():
    from config import PILLAR_METRICS
    names = {k: n for k, n, _ in PILLAR_METRICS["Growth"]}
    assert names["revenueQuarterlyGrowth"] == "Revenue Growth (QoQ)"
    assert names["revenueGrowth"] == "Revenue Growth (YoY)"
    assert len(set(names.values())) == len(names)


# ── index weights from the funds' own holdings files ──────────────────────

DIREXION = '''Direxion Daily Semiconductor Bull 3X ETF
SOXL
Shares Outstanding:381950060


"TradeDate","AccountTicker","StockTicker","SecurityDescription","Shares","Price","MarketValue","Cusip","HoldingsPercent"
"12/18/2026 12:00:00 AM","SOXL","AMD","ADVANCED MICRO DEVICES","1","1","300.0","x","1"
"12/18/2026 12:00:00 AM","SOXL","NVDA","NVIDIA CORP","1","1","100.0","x","1"
"12/18/2026 12:00:00 AM","SOXL","","DREYFUS GOVT CASH MAN INS","1","1","5000.0","x","1"
"12/18/2026 12:00:00 AM","SOXL","","ICESEMI SWAP ASSET LEG","1","1","9000.0","x","1"
'''

PROSHARES = '''PORTFOLIO HOLDINGS INFORMATION,,,,
AS OF 12/18/2026,,,,
,,,,
Fund Ticker, Fund Name, Security Ticker, Security Sedol, Security Description, Coupon, Maturity Date, Shares/Contracts, Exposure Value (Notional + G/L), Market Value
"TQQQ","ProShares UltraPro QQQ","","","NASDAQ 100 Index SWAP BNP Paribas",,,1,9658390128.4,,
"TQQQ","ProShares UltraPro QQQ","","","NASDAQ 100 E-MINI EQUITY INDEX 19/MAR/2027 NQH7 INDEX",,,1,3077823645,,
"TQQQ","ProShares UltraPro QQQ","IQMM","BTGTPK8","PROSHARES GENIUS MNY MKT ETF",,,1,,6116971275,
"TQQQ","ProShares UltraPro QQQ","AAPL","2046251","APPLE INC",,,1,,750,
"TQQQ","ProShares UltraPro QQQ","BRK/B","x","BERKSHIRE",,,1,,250,
'''


def test_direxion_file_gives_stock_weights_without_cash_or_swaps():
    lines, as_of = biw.parse_direxion(DIREXION)
    weights, weighting = biw.weights_from(lines)
    assert weights == {"AMD": 0.75, "NVDA": 0.25} and weighting == "index"
    assert biw.to_iso(as_of) == "2026-12-18"


def test_proshares_file_gives_stock_weights_without_swaps_futures_or_money_market():
    lines, as_of = biw.parse_proshares(PROSHARES)
    weights, weighting = biw.weights_from(lines)
    assert weights == {"AAPL": 0.75, "BRK-B": 0.25} and weighting == "index"
    assert biw.to_iso(as_of) == "2026-12-18"


def test_equal_weight_when_a_file_gives_no_market_values():
    weights, weighting = biw.weights_from([("A", None), ("B", None)])
    assert weights == {"A": 0.5, "B": 0.5} and weighting == "equal"


def test_a_failed_fetch_keeps_the_previous_entry_marked_stale():
    prev = {"funds": {f: {"index": "x", "asOf": "2026-12-01", "weights": {"A": 1.0}} for f in biw.FUNDS}}
    def boom(url):
        raise OSError("down")
    out = biw.build(fetch=boom, prev=prev)
    assert set(out["funds"]) == set(biw.FUNDS)
    assert all(e["stale"] and e["asOf"] == "2026-12-01" for e in out["funds"].values())


# ── the index grade ───────────────────────────────────────────────────────

def _stock(i, **over):
    rec = {"shortName": f"Co {i}", "sector": "Technology", "industry": "X", "marketCap": 5e10,
           "currentPrice": 100.0, "forwardPE": 10.0 + i, "trailingPE": 12.0 + i, "priceToBook": 2.0 + i,
           "revenueGrowth": 0.05 * i, "earningsGrowth": 0.04 * i, "earningsQuarterlyGrowth": 0.03 * i,
           "revenueQuarterlyGrowth": 0.01 * i, "grossMargins": 0.3 + 0.01 * i, "operatingMargins": 0.2,
           "profitMargins": 0.1 + 0.01 * i, "returnOnEquity": 0.1, "returnOnAssets": 0.05,
           "momentum_1m": 0.01 * i, "momentum_3m": 0.02 * i, "momentum_6m": 0.03 * i,
           "momentum_12m": 0.04 * i, "momentum_vs_sma50": 0.01, "momentum_vs_sma200": 0.02,
           "analyst_mean_target_upside": 0.1, "analyst_recommendation_score": 2.0,
           "earnings_surprise_pct": 0.02, "analyst_count": 10}
    rec.update(over)
    return rec


def _scored():
    data = {f"S{i:02d}": _stock(i) for i in range(12)}
    data["NEW"] = _stock(5, **{k: None for k in ("momentum_1m", "momentum_3m", "momentum_6m", "momentum_12m",
                                                 "momentum_vs_sma50", "momentum_vs_sma200")})
    data["TQQQ"] = {"shortName": "ProShares UltraPro QQQ", "sector": "ETF", "industry": "Leveraged",
                    "marketCap": 1e10, "currentPrice": 50.0, "momentum_1m": 0.5}
    return score_universe(data)


def test_index_grade_is_the_index_weighted_composite_of_rated_constituents():
    scored = _scored()
    entry = {"index": "Nasdaq-100", "leverage": 3, "weighting": "index",
             "weights": {"S11": 0.5, "S00": 0.3, "NEW": 0.1, "ZZZZ": 0.1}}
    closes = [100 * (1.05 if i % 2 else 0.95) ** (i % 3) for i in range(253)]
    g = index_grade("TQQQ", entry, scored, closes)
    c = scored["composite_unrounded"]
    assert scored.at["NEW", "overall_rating"] == NOT_RATED
    assert g["composite"] == round((0.5 * c["S11"] + 0.3 * c["S00"]) / 0.8, 2)
    assert g["coverage"] == 0.8 and g["notInUniverse"] == 0.1 and g["notRated"] == 0.1
    assert g["nConstituents"] == 4 and g["nRated"] == 2
    assert g["leverage"] == 3 and g["realizedVol1y"] is not None
    assert "not a grade of the fund" in g["label"] and "Nasdaq-100" in g["label"]
    assert set(g["grades"]) == {"Valuation", "Growth", "Profitability", "Momentum", "EPS Revisions"}


def test_the_index_grade_never_rates_the_fund_row_itself():
    scored = _scored()
    assert pd.isna(scored.at["TQQQ", "composite_score"])
    assert "Buy" not in str(scored.at["TQQQ", "overall_rating"])


def test_no_index_grade_without_any_rated_constituent():
    assert index_grade("X", {"weights": {"ZZZZ": 1.0}}, _scored()) is None


def test_realized_vol_matches_the_sample_definition():
    closes = [100.0, 110.0, 99.0] * 30
    r = pd.Series(closes[-253:]).pct_change().dropna()
    assert realized_vol_1y(closes) == pytest.approx(float(r.std(ddof=1) * 252 ** 0.5))
    assert realized_vol_1y([1.0] * 10) is None


def test_a_bitcoin_fund_is_labelled_and_never_graded():
    assert fund_kind({"sector": "ETF", "industry": "Digital Assets", "name": "iShares Bitcoin Trust ETF"}) == "Bitcoin fund"
    assert fund_kind({"sector": "ETF", "industry": "Equity Digital Assets", "name": "Bitwise Crypto Industry"}) is None
    assert fund_kind({"sector": "Technology", "industry": "Digital Assets", "name": "x"}) is None


def test_quarterly_history_reads_operating_revenue_when_total_revenue_is_gone():
    """Yahoo's statements now carry "Operating Revenue" where "Total Revenue" used to be."""
    from types import SimpleNamespace
    cols = pd.to_datetime(["2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31", "2025-09-30"])
    income = pd.DataFrame({c: {"Operating Revenue": 100.0 + 10 * (4 - i), "Cost Of Revenue": 40.0,
                               "Operating Income": 20.0, "Net Income": 10.0}
                           for i, c in enumerate(cols)})
    t = SimpleNamespace(quarterly_income_stmt=income, quarterly_balance_sheet=pd.DataFrame())
    qh = build_cache.fetch_quarterly_history(t)
    assert [q["revenueRaw"] for q in qh] == [140.0, 130.0, 120.0, 110.0, 100.0]
    assert qh[0]["revenueGrowth"] == pytest.approx(0.4)
    assert build_cache.revenue_growth_qoq(qh) == pytest.approx(round(140 / 130 - 1, 4))


def test_portfolio_leaves_out_missing_scores_and_treats_a_fund_as_a_fund():
    from portfolio import analyze_portfolio
    scored = _scored()
    rated = [t for t in scored.index if t.startswith("S")][:2]
    holdings = [{"ticker": rated[0], "shares": 10}, {"ticker": rated[1], "shares": 10},
                {"ticker": "NEW", "shares": 10}, {"ticker": "TQQQ", "shares": 10}]
    a = analyze_portfolio(holdings, scored)
    df = a["holdings_df"].set_index("ticker")
    assert df.at["TQQQ", "type"] == "etf" and df.at["TQQQ", "overall_rating"] == "N/A (ETF)"
    w = df["weight"]; c = scored["composite_score"]
    expected = (w[rated[0]] * c[rated[0]] + w[rated[1]] * c[rated[1]]) / (w[rated[0]] + w[rated[1]])
    assert a["weighted_composite"] == pytest.approx(expected)


def test_max_drawdown_counts_a_fall_on_the_first_day():
    import numpy as np
    import risk_metrics as rm
    rets = np.array([-0.30, 0.10, 0.05])          # from the first close: 1.0 -> 0.70 -> 0.77 -> 0.8085
    assert rm.compute_max_drawdown(rets) == pytest.approx(30.0)
    prices = np.array([100.0, 70.0, 77.0, 80.85])
    assert rm.compute_max_drawdown(prices, is_returns=False) == pytest.approx(30.0)


def test_every_growth_input_says_what_it_measures():
    from config import PILLAR_METRICS
    names = {k: n for k, n, _ in PILLAR_METRICS["Growth"]}
    assert names == {"revenueGrowth": "Revenue Growth (YoY)", "earningsGrowth": "EPS Growth (YoY)",
                     "revenueQuarterlyGrowth": "Revenue Growth (QoQ)",
                     "earningsQuarterlyGrowth": "Net Income Growth (YoY)"}
