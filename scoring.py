"""
Scoring engine with SECTOR-RELATIVE grading.
Stocks are ranked within their sector, not the entire universe.
This means a bank is compared to other banks, not to SaaS companies.

Rating system aligned to the Top25 1Q-reselect backtested strategy:
- Top 25 non-ETF stocks always classified as Buy or stronger (the validated portfolio size)
- Within the top 25, tier is determined by current price vs Quant Buy Point (QBP) and Fair Value (FV):
    Strong Buy+  = price AT OR BELOW QBP AND AT OR BELOW FV   (best entry + deep value)
    Strong Buy   = price AT OR BELOW FV but ABOVE QBP          (good value, not at technical entry)
    Buy          = price ABOVE FV  (or missing FV/QBP data)    (quality pick, currently expensive)
- High composite score alone does NOT grant Strong Buy or Strong Buy+ status.
  Value-relative-to-price is the gate.
- Hold / Sell / Strong Sell use score bands for ranks 26+.
- A missing input is left out, never ranked best or worst; a stock missing a weighted
  pillar is "Not rated" (see the Missing data note below).
- Funds get no stock grade, composite or rating and take no part in the stock ranks.
"""
import numpy as np
import pandas as pd
from config import (
    PILLAR_METRICS,
    GRADE_PERCENTILE_MAP,
    GRADE_SCORES,
    OVERALL_RATING_MAP,
    DEFAULT_PILLAR_WEIGHTS,
)

# ── Top-N portfolio strategy constants ──
# The validated backtested strategy is TOP25 quarterly rebalance.
# SB + B must always equal this number.
TOP_PORTFOLIO_N = 25

# Top 25 tier assignment uses Fair Value (FV) and Quant Buy Point (QBP) comparisons.
# Tier resolver lives in _classify_top25_tier(). Cliff detection (legacy approach
# based on score gaps) has been removed.


# ── Missing data (2026-12-21) ──────────────────────────────────────
# A missing input is left out: it is never ranked as the best or the worst value. Until
# 2026-12-21 every rank used na_option="bottom", which put a missing value at the top of a
# higher-is-better metric: a stock with no price history got A+ Momentum, and ANT (listed
# 2026-11-19) ranked 21st of 1,294 on 5 of 6 missing momentum inputs.
#
# A pillar is graded only when at least half of its inputs are present (rounded down, never
# fewer than one). Inputs the source supplies for no stock at all are not counted
# (revenueQuarterlyGrowth has been blank for every stock). A stock missing a pillar that
# the preset weights is "Not rated" for that preset: no composite, no rank, no tier.
#
# Funds are not stocks: they take no part in the stock ranks and get no stock grade,
# composite or rating (owner's rule).
FUND_SECTOR = "ETF"
NOT_RATED = "Not rated"
FUND_RATING = "Not applicable (fund)"
MIN_SECTOR = 10


def _rank_pct(col: pd.Series, groups: pd.Series | None, higher_is_better: bool) -> pd.Series:
    """Percentile 0-100 among present values; a missing value stays NaN."""
    if groups is not None:
        # Rank within each sector, but a sector too small to be a peer group (e.g. a lone
        # "Unknown"-sector IPO like MCW) falls back to the all-stock rank, so a singleton
        # sector cannot award a deterministic A+.
        sec_n = groups.map(groups.value_counts())
        sec_pct = col.groupby(groups).rank(pct=True)
        uni_pct = col.rank(pct=True)
        pct = sec_pct.where(sec_n >= MIN_SECTOR, uni_pct)
    else:
        pct = col.rank(pct=True)
    return (pct if higher_is_better else 1 - pct) * 100


def pillar_scores_full(data_or_df, sector_relative: bool = True) -> dict:
    """The one pillar computation (score_universe and bake.unrounded_pillars both use it).

    Returns a dict with full-precision "scores" (DataFrame, pillar -> score, NaN when the
    pillar is not graded), "metric_grades" and "metric_pct" (column key -> Series, NaN for a
    missing input or a fund), "inputs" (pillar -> Series of inputs present), and "sourced"
    (pillar -> list of (yf_key, display_name) the source supplies for at least one stock).
    """
    df = (data_or_df if isinstance(data_or_df, pd.DataFrame)
          else pd.DataFrame.from_dict(data_or_df, orient="index"))
    is_stock = (df["sector"] != FUND_SECTOR) if "sector" in df.columns else pd.Series(True, index=df.index)
    st = df[is_stock]
    groups = st["sector"] if (sector_relative and "sector" in st.columns) else None

    scores, inputs, sourced = {}, {}, {}
    metric_grades, metric_pct = {}, {}
    for pillar_name, metrics in PILLAR_METRICS.items():
        nums, present = [], []
        sourced[pillar_name] = []
        for yf_key, display_name, higher_is_better in metrics:
            if yf_key not in st.columns:
                continue
            col = pd.to_numeric(st[yf_key], errors="coerce")
            pct = _rank_pct(col, groups, higher_is_better).reindex(df.index)
            grades = pct.map(lambda p: None if pd.isna(p) else _percentile_to_grade(p))
            key = f"{pillar_name}|{display_name}"
            metric_grades[key] = grades
            metric_pct[key] = pct
            if col.notna().any():
                sourced[pillar_name].append((yf_key, display_name))
                nums.append(grades.map(GRADE_SCORES).astype(float))
                present.append(pct.notna())
        if nums:
            have = pd.concat(present, axis=1).sum(axis=1)
            need = max(1, len(nums) // 2)
            avg = pd.concat(nums, axis=1).mean(axis=1, skipna=True)
            scores[pillar_name] = avg.where(have >= need)
            inputs[pillar_name] = have.where(is_stock, 0).astype(int)
        else:
            scores[pillar_name] = pd.Series(np.nan, index=df.index)
            inputs[pillar_name] = pd.Series(0, index=df.index)
    return {"scores": pd.DataFrame(scores, index=df.index), "metric_grades": metric_grades,
            "metric_pct": metric_pct, "inputs": inputs, "sourced": sourced}


def missing_inputs(row, sourced: dict) -> dict:
    """{pillar: [display names of the inputs this stock is missing]} for pillars missing any."""
    out = {}
    for pillar_name, metrics in sourced.items():
        miss = [name for key, name in metrics
                if pd.isna(pd.to_numeric(row.get(key), errors="coerce"))]
        if miss:
            out[pillar_name] = miss
    return out


def composite_full(pillars: pd.DataFrame, weights: dict[str, float]) -> pd.Series:
    """Weighted composite at full precision; NaN when a pillar the weights use is not graded."""
    composite = pd.Series(0.0, index=pillars.index)
    for pillar_name, w in weights.items():
        if w and pillar_name in pillars.columns:
            composite = composite + pillars[pillar_name] * w
    total_weight = sum(w for p, w in weights.items() if p in pillars.columns)
    if total_weight > 0:
        composite = composite / total_weight * (sum(weights.values()))
    return composite


def score_universe(
    data: dict[str, dict],
    weights: dict[str, float] | None = None,
    sector_relative: bool = True,
    preset_name: str | None = None,
    price_histories: dict | None = None,
) -> pd.DataFrame:
    """
    Score all tickers across the five pillars.
    If sector_relative=True, percentile ranks are computed within each sector.
    """
    if not data:
        return pd.DataFrame()

    weights = weights or DEFAULT_PILLAR_WEIGHTS
    df = pd.DataFrame.from_dict(data, orient="index")
    df.index.name = "ticker"

    full = pillar_scores_full(df, sector_relative=sector_relative)
    pillar_scores = {p: full["scores"][p] for p in PILLAR_METRICS}
    pillar_grades = {p: s.map(lambda v: None if pd.isna(v) else _score_to_grade(v))
                     for p, s in pillar_scores.items()}
    metric_grades = full["metric_grades"]
    metric_percentiles = full["metric_pct"]

    # Weighted composite (NaN = not rated under these weights)
    composite = composite_full(full["scores"], weights)
    if "sector" in df.columns:
        composite = composite.where(df["sector"] != FUND_SECTOR)

    # Build result with ALL raw metric columns
    keep_cols = ["shortName", "sector", "industry", "marketCap", "currentPrice"]
    for pillar_name, metrics in PILLAR_METRICS.items():
        for yf_key, display_name, higher_is_better in metrics:
            if yf_key in df.columns:
                keep_cols.append(yf_key)

    result = df[keep_cols].copy()
    result["marketCapB"] = (result["marketCap"] / 1e9).round(1)

    for pillar_name in PILLAR_METRICS:
        result[f"{pillar_name}_score"] = pillar_scores[pillar_name].round(2)
        result[f"{pillar_name}_grade"] = pillar_grades[pillar_name]
        result[f"{pillar_name}_inputs"] = full["inputs"][pillar_name]

    for key, grades in metric_grades.items():
        result[f"metric|{key}"] = grades
    for key, pcts in metric_percentiles.items():
        result[f"pct|{key}"] = pcts

    result["composite_score"] = composite.round(2)
    # Full precision, for the top-25 order: a tie at two decimals is a display artifact.
    result["composite_unrounded"] = composite

    # Rating assignment: Top25 selected, then tier-classified by QBP/FV
    result["overall_rating"] = _assign_ratings_top25(result, price_histories=price_histories)

    result = result.loc[_rank_order(result)]

    return result


def _rank_order(df: pd.DataFrame) -> list:
    """Tickers best first: full-precision composite, then ticker A-Z; not rated last.

    One fixed order, so adding or removing any stock cannot swap two tied stocks
    (KMT and NUE tied at 8.47, NVDA and AFRM at 8.25, on 2026-12-20)."""
    key = df["composite_unrounded"] if "composite_unrounded" in df.columns else df["composite_score"]
    k = pd.DataFrame({"c": pd.to_numeric(key, errors="coerce").to_numpy(),
                      "t": [str(t) for t in df.index]}, index=df.index)
    k = k.sort_values(["c", "t"], ascending=[False, True], na_position="last", kind="mergesort")
    return k.index.tolist()


def _assign_ratings_top25(scored_df: pd.DataFrame, price_histories: dict | None = None):
    """
    Assign overall_rating aligned with the backtested Top25 1Q-reselect strategy.

    Top 25 non-ETF stocks ranked by composite_score are eligible for Buy / Strong Buy /
    Strong Buy+. The split is determined by current price vs Quant Buy Point (QBP)
    and Fair Value (FV) — high composite score alone does NOT grant Strong Buy status.

    Tier definitions:
      Strong Buy+ = TOP25 AND price <= QBP AND price <= FV
      Strong Buy  = TOP25 AND price <= FV AND (price > QBP OR QBP missing)
      Buy         = TOP25 AND (price > FV OR FV missing)

    Side effect: writes fair_value and buy_point columns to scored_df for TOP25 stocks.
    Other rows get NaN in those columns.

    Args:
        scored_df: Scored universe with composite_score, currentPrice, sector.
        price_histories: Optional dict {ticker: price_history_df} for QBP calculation.
                         When None, every TOP25 stock falls back to FV-only or Buy.

    Returns:
        Series of ratings indexed by ticker.
    """
    # Apply Hold/Sell/Strong Sell to all rows by default; a stock without a composite is
    # not rated, and a fund never gets a stock rating.
    ratings = scored_df["composite_score"].map(
        lambda s: NOT_RATED if pd.isna(s) else _score_to_rating_band_capped_at_hold(s)).astype(object)
    if "sector" in scored_df.columns:
        ratings[scored_df["sector"] == FUND_SECTOR] = FUND_RATING

    # Initialize fair_value and buy_point columns with NaN
    scored_df["fair_value"] = float("nan")
    scored_df["buy_point"] = float("nan")

    # Identify non-ETF stocks
    if "sector" in scored_df.columns:
        is_stock = scored_df["sector"] != "ETF"
    else:
        is_stock = pd.Series(True, index=scored_df.index)

    stock_df = scored_df[is_stock].copy()
    if len(stock_df) == 0:
        return ratings

    # Rated stocks in one fixed order (_rank_order); the top 25 get tier classification
    order = _rank_order(stock_df)
    rated = [t for t in order if pd.notna(stock_df.at[t, "composite_score"])]
    top_tickers = set(rated[:TOP_PORTFOLIO_N])

    # Compute FV and QBP for ALL non-ETF stocks; tier classification only for top 25
    all_stock_tickers = order
    for ticker in all_stock_tickers:
        tier, fv_val, qbp_val = _classify_top25_tier(ticker, scored_df, price_histories)
        if fv_val is not None:
            scored_df.loc[ticker, "fair_value"] = fv_val
        if qbp_val is not None:
            scored_df.loc[ticker, "buy_point"] = qbp_val
        # Only apply Strong Buy+/Strong Buy/Buy tier to top 25;
        # others keep their composite-score-band rating (Hold/Sell/etc.)
        if ticker in top_tickers:
            ratings.loc[ticker] = tier

    return ratings


def _classify_top25_tier(ticker: str, scored_df: pd.DataFrame,
                          price_histories: dict | None):
    """Classify a TOP25 stock into Strong Buy+ / Strong Buy / Buy based on QBP and FV.

    Returns:
        (tier_string, fair_value_or_None, buy_point_or_None)
    """
    # Get current price
    if ticker not in scored_df.index:
        return "Buy", None, None
    current_price = scored_df.loc[ticker].get("currentPrice")
    if not current_price or not isinstance(current_price, (int, float)) or current_price <= 0:
        return "Buy", None, None

    # Compute Fair Value (in-process, no external calls)
    fv_price = None
    try:
        from fairvalue import compute_fair_value
        fv_result = compute_fair_value(ticker, scored_df)
        if fv_result and "error" not in fv_result:
            cfv = fv_result.get("composite_fair_value")
            if cfv and cfv > 0:
                fv_price = float(cfv)
    except Exception:
        pass

    # Compute QBP if price history available (regardless of FV outcome, we want
    # to display QBP in the screener)
    qbp_price = None
    if price_histories and ticker in price_histories:
        try:
            from buy_point import compute_buy_point
            # current_price: the buy point measures its distance from the same price the
            # fair value used, not the price history's last close (2026-10-20).
            bp_result = compute_buy_point(
                ticker, scored_df, fair_value=fv_price,
                price_history=price_histories[ticker],
                current_price=current_price,
            )
            if bp_result and "error" not in bp_result:
                qbp = bp_result.get("buy_point")
                if qbp and qbp > 0:
                    qbp_price = float(qbp)
        except Exception:
            pass

    # Apply tier logic
    # If no FV, can't be Strong Buy or Strong Buy+ — stay at Buy
    if fv_price is None:
        return "Buy", fv_price, qbp_price

    # Price must be at or below FV to qualify for Strong Buy
    if current_price > fv_price:
        return "Buy", fv_price, qbp_price

    # If FV passed but QBP missing or not at/below QBP, classify as Strong Buy
    if qbp_price is None or current_price > qbp_price:
        return "Strong Buy", fv_price, qbp_price

    # Both gates passed: price at or below FV and QBP
    return "Strong Buy+", fv_price, qbp_price


def _score_to_rating_band_capped_at_hold(score: float) -> str:
    """
    Map a composite score to Hold / Sell / Strong Sell.
    Strong Buy and Buy are intentionally NOT returned here — those are reserved
    for the top-25 stocks identified by _assign_ratings_top25.

    Score bands (from OVERALL_RATING_MAP, but SB/B capped to Hold):
      score >= 8.0  -> Hold (would have been SB/B but capped)
      6.0-8.0       -> Hold
      5.0-6.0       -> Sell
      < 5.0         -> Strong Sell
    """
    if pd.isna(score):
        return "Hold"
    if score >= 6.0:
        return "Hold"
    if score >= 5.0:
        return "Sell"
    return "Strong Sell"


# Legacy helpers kept for backward compatibility
def _score_to_rating_band(score: float) -> str:
    """Original full score-band mapping. Not used in the active rating logic
    but kept for any external callers."""
    if pd.isna(score):
        return "Hold"
    for rating, (low, high) in OVERALL_RATING_MAP.items():
        if low <= score <= high:
            return rating
    return "Hold"


def _score_to_rating(score: float) -> str:
    """Legacy alias kept for backward compatibility with external imports."""
    return _score_to_rating_band(score)


# ── Sector Statistics ──────────────────────────────────────────────

def get_sector_stats(scored_df: pd.DataFrame) -> dict:
    """
    Compute sector averages and A-grade thresholds for every metric.
    Returns dict of {metric_key: {sector: {mean, median, a_threshold}}}.
    """
    stats = {}
    for pillar_name, metrics in PILLAR_METRICS.items():
        for yf_key, display_name, higher_is_better in metrics:
            if yf_key not in scored_df.columns:
                continue
            col = pd.to_numeric(scored_df[yf_key], errors="coerce")
            key = f"{pillar_name}|{display_name}"
            stats[key] = {}
            for sector in scored_df["sector"].dropna().unique():
                sector_vals = col[scored_df["sector"] == sector].dropna()
                if len(sector_vals) < 3:
                    continue
                mean_val = sector_vals.mean()
                median_val = sector_vals.median()
                # A-grade threshold = 85th percentile within sector
                if higher_is_better:
                    a_threshold = sector_vals.quantile(0.85)
                else:
                    a_threshold = sector_vals.quantile(0.15)
                stats[key][sector] = {
                    "mean": mean_val,
                    "median": median_val,
                    "a_threshold": a_threshold,
                    "count": len(sector_vals),
                }
    return stats


# ── Detail View ────────────────────────────────────────────────────

def get_pillar_detail(ticker: str, scored_df: pd.DataFrame, sector_stats: dict = None) -> dict:
    """
    Get detailed metric breakdown with sector averages and A-grade thresholds.
    """
    if ticker not in scored_df.index:
        return {}
    row = scored_df.loc[ticker]
    ticker_sector = row.get("sector", "Unknown")
    detail = {}
    for pillar_name, metrics in PILLAR_METRICS.items():
        pillar_detail = []
        for yf_key, display_name, higher_is_better in metrics:
            raw_val = row.get(yf_key)
            grade_key = f"metric|{pillar_name}|{display_name}"
            grade = row.get(grade_key, "N/A")
            if grade is None or (isinstance(grade, float) and np.isnan(grade)):
                grade = "N/A"   # a missing input has no grade
            pct_key = f"pct|{pillar_name}|{display_name}"
            percentile = row.get(pct_key)
            # Format raw value
            formatted = _format_value(raw_val, display_name)
            # Get sector stats
            sector_avg = "N/A"
            sector_median = "N/A"
            a_threshold = "N/A"
            if sector_stats:
                stat_key = f"{pillar_name}|{display_name}"
                if stat_key in sector_stats and ticker_sector in sector_stats[stat_key]:
                    s = sector_stats[stat_key][ticker_sector]
                    sector_avg = _format_value(s["mean"], display_name)
                    sector_median = _format_value(s["median"], display_name)
                    a_threshold = _format_value(s["a_threshold"], display_name)
            pillar_detail.append({
                "metric": display_name,
                "value": formatted,
                "grade": grade if grade != "N/A" else "---",
                "percentile": f"{percentile:.0f}th" if percentile is not None and not (isinstance(percentile, float) and np.isnan(percentile)) else "---",
                "sector_avg": sector_avg,
                "a_threshold": a_threshold,
                "higher_is_better": higher_is_better,
            })
        detail[pillar_name] = {
            "metrics": pillar_detail,
            "pillar_grade": row.get(f"{pillar_name}_grade", "N/A"),
            "pillar_score": row.get(f"{pillar_name}_score", 0),
        }
    return detail


def _format_value(raw_val, display_name: str) -> str:
    """Format a raw metric value for display."""
    if raw_val is None or (isinstance(raw_val, float) and np.isnan(raw_val)):
        return "N/A"
    try:
        raw_val = float(raw_val)
    except (ValueError, TypeError):
        return str(raw_val)
    if any(kw in display_name.lower() for kw in ["margin", "return", "growth", "upside", "surprise"]):
        if abs(raw_val) < 10:
            return f"{raw_val * 100:.1f}%"
        else:
            return f"{raw_val:.1f}%"
    elif any(kw in display_name.lower() for kw in ["p/e", "peg", "ev", "price"]):
        return f"{raw_val:.1f}x"
    elif display_name.startswith("#"):
        return f"{int(raw_val)}"
    elif "score" in display_name.lower():
        return f"{raw_val:.2f}"
    elif "month" in display_name.lower() or "sma" in display_name.lower():
        return f"{raw_val * 100:.1f}%"
    else:
        return f"{raw_val:.2f}"


# ── Grade Helpers ──────────────────────────────────────────────────

def _percentile_to_grade(pct: float) -> str:
    if pd.isna(pct):
        return "F"
    for grade, (low, high) in GRADE_PERCENTILE_MAP.items():
        if low <= pct < high:
            return grade
    if pct >= 100:
        return "A+"
    return "F"


def _score_to_grade(score: float) -> str:
    if pd.isna(score):
        return "F"
    best_grade = "F"
    best_diff = float("inf")
    for grade, num in GRADE_SCORES.items():
        diff = abs(score - num)
        if diff < best_diff:
            best_diff = diff
            best_grade = grade
    return best_grade


def get_top_stocks(
    scored_df: pd.DataFrame,
    n: int = 25,
    sector: str | None = None,
    rating_filter: str | None = None,
) -> pd.DataFrame:
    df = scored_df.copy()
    if sector and sector != "All":
        df = df[df["sector"] == sector]
    if rating_filter and rating_filter != "All":
        df = df[df["overall_rating"] == rating_filter]
    return df.head(n)
