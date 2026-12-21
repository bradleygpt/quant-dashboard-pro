"""Fund grades from the underlying index, for the leveraged index funds (2026-12-21).

A 3x fund holds swaps and futures, not a business: it gets no stock grade or rating (owner's
rule). What the dashboards show for TQQQ, SPXL and SOXL instead is the grade of the index each
one tracks: the index-weighted average of its constituents' equal-weight composites and pillar
scores, over the constituents that are in the scored universe and rated. It is labelled as the
index's grade, and carries the fund's leverage and its realized one-year volatility beside it, so
it cannot read as a low-risk signal.

A fund whose assets are not stocks (IBIT holds bitcoin) is labelled as such and gets no grade.
"""
import json
import math
import os
import re

import pandas as pd

from config import PILLAR_METRICS
from scoring import FUND_SECTOR, _score_to_grade

PILLARS = list(PILLAR_METRICS)
WEIGHTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index_weights.json")


def load_index_weights(path: str = WEIGHTS_FILE) -> dict:
    try:
        with open(path) as f:
            return (json.load(f) or {}).get("funds") or {}
    except (OSError, ValueError):
        return {}


def realized_vol_1y(closes) -> float | None:
    """Annualized sample standard deviation of daily simple returns over the last 253 closes."""
    if closes is None:
        return None
    c = pd.Series(closes, dtype=float).dropna()
    c = c[c > 0].iloc[-253:]
    if len(c) < 22:
        return None
    r = c.pct_change().dropna()
    return float(r.std(ddof=1) * math.sqrt(252))


def index_grade(fund: str, entry: dict, scored: pd.DataFrame, closes=None) -> dict | None:
    """The index's grade for one fund. `scored` is score_universe's equal-weight frame (all stocks)."""
    weights = entry.get("weights") or {}
    if not weights:
        return None
    stocks = scored[scored["sector"] != FUND_SECTOR] if "sector" in scored.columns else scored
    comp_col = "composite_unrounded" if "composite_unrounded" in stocks.columns else "composite_score"
    in_uni = {t: w for t, w in weights.items() if t in stocks.index}
    rated = {t: w for t, w in in_uni.items() if pd.notna(stocks.at[t, comp_col])}
    rated_w = sum(rated.values())
    if rated_w <= 0:
        return None
    composite = sum(w * float(stocks.at[t, comp_col]) for t, w in rated.items()) / rated_w
    pillars, grades = {}, {}
    for p in PILLARS:
        col = f"{p}_score"
        have = {t: w for t, w in in_uni.items() if col in stocks.columns and pd.notna(stocks.at[t, col])}
        hw = sum(have.values())
        v = (sum(w * float(stocks.at[t, col]) for t, w in have.items()) / hw) if hw > 0 else None
        pillars[p] = None if v is None else round(v, 2)
        grades[p] = None if v is None else _score_to_grade(v)
    vol = realized_vol_1y(closes)
    index = entry.get("index")
    lev = entry.get("leverage")
    return {
        "index": index,
        "label": f"Grade of the {index}, the index {fund} tracks at {lev}x daily — not a grade of the fund",
        "composite": round(composite, 2),
        "grade": _score_to_grade(composite),
        "pillars": pillars,
        "grades": grades,
        "leverage": lev,
        "dailyReset": True,
        "realizedVol1y": None if vol is None else round(vol, 4),
        "weighting": entry.get("weighting"),
        "nConstituents": len(weights),
        "nRated": len(rated),
        "coverage": round(rated_w, 4),            # share of index weight graded
        "notInUniverse": round(sum(w for t, w in weights.items() if t not in in_uni), 4),
        "notRated": round(sum(in_uni.values()) - rated_w, 4),
        "source": entry.get("source"),
        "issuer": entry.get("issuer"),
        "asOf": entry.get("asOf"),
        "stale": bool(entry.get("stale")),
        "model": "equal",
    }


def fund_kind(row: dict) -> str | None:
    """What a fund holds, when it is not a stock index the model can grade."""
    if (row.get("sector") or "") != FUND_SECTOR:
        return None
    industry = (row.get("industry") or "").strip().lower()
    name = row.get("name") or row.get("shortName") or ""
    if industry == "digital assets":
        return "Bitcoin fund" if re.search(r"bitcoin", name, re.I) else "Crypto fund"
    return None


def build_index_grades(scored: pd.DataFrame, price_lookup=None, path: str = WEIGHTS_FILE) -> dict:
    """{fund: index grade} for every fund in index_weights.json that the frame can grade."""
    out = {}
    for fund, entry in load_index_weights(path).items():
        closes = None
        if price_lookup is not None:
            try:
                closes = price_lookup(fund)
            except Exception:  # noqa: BLE001 - volatility is shown when available, never invented
                closes = None
        g = index_grade(fund, entry, scored, closes)
        if g:
            out[fund] = g
    return out


__all__ = ["build_index_grades", "index_grade", "fund_kind", "realized_vol_1y", "load_index_weights"]
