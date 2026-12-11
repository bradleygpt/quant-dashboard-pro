"""One price for one page.

The Stock Detail page shows a current price in the header, in Fair Value Analysis and in
Quant Buy Point, and feeds a fair value to the AI earnings review. Each of those used to
get its price its own way (scored_df's cached price, a 5-day yfinance fetch, and a second
1-year yfinance fetch inside compute_buy_point), so the numbers could disagree by several
percent and the same ticker was downloaded twice per render.

resolve_price_context() fetches the ticker's 1-year daily history ONCE and derives the
current price from it. app.py passes the result explicitly to every consumer:

    ctx = resolve_price_context(sel, scored_df)
    compute_fair_value(sel, scored_df, current_price=ctx["current_price"])
    compute_buy_point(sel, scored_df, fair_value=..., price_history=ctx["history"],
                      current_price=ctx["current_price"])
"""
import math

import pandas as pd


def _valid_price(value):
    """Return value as a float if it is a finite positive number, else None."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f) or f <= 0:
        return None
    return f


def _default_fetch_history(ticker, period):
    import yfinance as yf
    return yf.Ticker(ticker).history(period=period)


def resolve_price_context(ticker, scored_df=None, fetch_history=None, period="1y"):
    """Fetch price history once and pick the single current price for a page.

    Args:
        ticker: symbol.
        scored_df: scored universe; its cached currentPrice is the fallback price.
        fetch_history: callable(ticker, period) -> DataFrame with a 'Close' column.
            Defaults to yfinance. Injected in tests.
        period: history window handed to fetch_history (1y covers SMA50/Bollinger/support).

    Returns:
        {"history": DataFrame or None, "current_price": float or None,
         "source": "live" | "cached" | None, "error": str or None}
        "history" is passed to compute_buy_point as price_history so it never refetches.
    """
    fetch = fetch_history or _default_fetch_history
    history = None
    error = None
    try:
        h = fetch(ticker, period)
        if h is not None and not getattr(h, "empty", True):
            history = h
    except Exception as e:  # network/throttle: fall back to the cached price, but say so
        error = f"price history fetch failed: {str(e)[:120]}"

    current_price = None
    source = None
    if history is not None:
        col = "Close" if "Close" in history.columns else ("close" if "close" in history.columns else None)
        if col is not None:
            closes = pd.to_numeric(history[col], errors="coerce").dropna()
            if len(closes):
                current_price = _valid_price(closes.iloc[-1])
        if current_price is not None:
            source = "live"

    if current_price is None and scored_df is not None:
        try:
            if ticker in scored_df.index:
                current_price = _valid_price(scored_df.loc[ticker].get("currentPrice"))
        except Exception:
            current_price = None
        if current_price is not None:
            source = "cached"

    return {"history": history, "current_price": current_price, "source": source, "error": error}
