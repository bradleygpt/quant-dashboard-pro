"""Small synthetic fixtures shared by the tests."""
import numpy as np
import pandas as pd


def make_scored_df(target_overrides=None, n_peers=8, sector="Healthcare"):
    """A scored universe with one target ticker 'TGT' and n_peers sector peers.

    Every value is set so all four fair-value methods work for the target.
    """
    rng = np.random.default_rng(0)
    rows = {}
    for i in range(n_peers):
        rows[f"P{i}"] = {
            "sector": sector, "currentPrice": 50.0 + i,
            "trailingPE": 15.0 + i, "forwardPE": 14.0 + i,
            "earningsGrowth": 0.10 + 0.01 * i, "revenueGrowth": 0.08 + 0.01 * i,
            "operatingMargins": 0.15 + 0.01 * i, "returnOnEquity": 0.12 + 0.01 * i,
            "priceToSalesTrailing12Months": 3.0 + 0.2 * i, "priceToBook": 2.0 + 0.1 * i,
            "enterpriseToEbitda": 10.0 + i,
            "analyst_mean_target_upside": 0.05, "analyst_count": 10,
            "shortName": f"Peer {i}",
        }
    target = {
        "sector": sector, "currentPrice": 100.0,
        "trailingPE": 20.0, "forwardPE": 18.0,
        "earningsGrowth": 0.20, "revenueGrowth": 0.15,
        "operatingMargins": 0.20, "returnOnEquity": 0.18,
        "priceToSalesTrailing12Months": 4.0, "priceToBook": 3.0,
        "enterpriseToEbitda": 12.0,
        "analyst_mean_target_upside": 0.10, "analyst_count": 20,
        "shortName": "Target Co",
    }
    target.update(target_overrides or {})
    rows["TGT"] = target
    _ = rng  # deterministic; kept for future noise
    return pd.DataFrame.from_dict(rows, orient="index")


def make_history(n=260, last_close=105.0, start=90.0, col="Close", index=None):
    """A smooth daily close series ending exactly at last_close."""
    closes = np.linspace(start, last_close, n)
    closes = closes + 0.5 * np.sin(np.arange(n) / 3.0)
    closes[-1] = last_close
    if index is None:
        index = pd.bdate_range(end="2026-12-10", periods=n)
    return pd.DataFrame({col: closes}, index=index)
