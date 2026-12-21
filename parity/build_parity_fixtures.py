"""Reference outputs for the V2 site's parity checks, pinned to the inputs they came from.

The V2 site ports three Python features to TypeScript: portfolio analytics (portfolio.py +
quant_portfolio.py), Doppelganger (doppelganger.py + doppelganger_returns.py) and risk metrics
(risk_metrics.py). Its scripts/validate-{portfolio,doppelganger,risk}.ts diff the ports against
reference outputs computed by the Python code. Until 2026-12-21 the references were computed in
June while the checks read whatever data the latest bake left in public/data, so they failed with
or without any change and meant nothing.

This script computes all three references from one bake and writes, next to them, the exact
inputs it used (scripts/parity_inputs.json: the floor-0 and floor-10 universe rows, the
Doppelganger database and the risk close series). The checks read those inputs, so they compare
the two implementations on identical data however old the references are.

Run from a repository root whose fundamentals_cache.json and price cache produced the bake:
    python parity/build_parity_fixtures.py --data <bake public/data> --out <quant-dashboard-pro-v2/scripts>
It reads the bake's universe_floor0/10.json and prices/*.json and writes four JSON files to --out.
Nothing else is written.
"""
import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

import price_cache  # noqa: E402
from config import WEIGHT_PRESETS  # noqa: E402
from data_fetcher import fetch_universe_data, get_broad_universe  # noqa: E402
from portfolio import analyze_portfolio  # noqa: E402
from quant_portfolio import build_optimal_portfolio  # noqa: E402
from scoring import score_universe  # noqa: E402

RISK_TICKERS = ["NVDA", "MU", "AAPL", "MSFT", "JPM", "XOM", "KMT", "MSTR", "TQQQ", "SOXL"]
CONTEXTS = [("equal", 0), ("m_heavy", 0), ("equal", 10)]
QUANT_CFGS = [(100000, "Balanced"), (25000, "Conservative"), (50000, "Aggressive"), (250000, "Balanced")]
DOPPEL_OPTS = [
    {"sector_filter": "same", "dedupe_eras": True, "tag_filter": None},
    {"sector_filter": "any", "dedupe_eras": True, "tag_filter": None},
    {"sector_filter": "any", "dedupe_eras": False, "tag_filter": None},
    {"sector_filter": "any", "dedupe_eras": True, "tag_filter": "bubble-era"},
]


def log(*a):
    print(*a, file=sys.stderr)


def clean(v):
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def deep(o):
    if isinstance(o, dict):
        return {k: deep(x) for k, x in o.items()}
    if isinstance(o, (list, tuple)):
        return [deep(x) for x in o]
    return clean(o)


def price_histories(scored_preview):
    end = datetime.now().date()
    start = end - timedelta(days=400)
    out = {}
    for t in scored_preview[scored_preview["sector"] != "ETF"].index.tolist():
        try:
            pr = price_cache.get_prices(t, start, end)
            if pr is not None and len(pr) >= 50:
                out[t] = pr
        except Exception:  # noqa: BLE001
            pass
    return out


# ── portfolio analytics (from the June bake/portfolio_oracle.py) ──────────

def make_portfolios(scored):
    stocks = scored[(scored["sector"] != "ETF") & scored["composite_score"].notna()]
    stocks = stocks.sort_values("composite_score", ascending=False)
    st = stocks.index.tolist()
    etfs = scored[scored["sector"] == "ETF"].index.tolist()
    top_sector = stocks["sector"].value_counts().index[0]
    unrated = scored[(scored["sector"] != "ETF") & scored["composite_score"].isna()].index.tolist()
    portfolios = [
        ("top5_equal", [{"ticker": st[i], "shares": 10} for i in range(5)]),
        ("varied_sizes", [{"ticker": st[i], "shares": s, "cost_basis": c}
                          for i, s, c in zip([0, 3, 8, 20, 50], [100, 5, 33, 12, 7], [None, 50.0, 1000.0, 25.0, 80.0])]),
        ("single_sector", [{"ticker": t, "shares": 20}
                           for t in stocks[stocks["sector"] == top_sector].index.tolist()[:5]]),
        ("etf_and_unmatched", [{"ticker": t, "shares": 15} for t in etfs[:2]]
         + [{"ticker": st[2], "shares": 40}, {"ticker": "ZZZZ_NOPE", "shares": 3}]),
        ("many", [{"ticker": st[i], "shares": (i % 7) + 1} for i in range(0, 30, 2)]),
    ]
    if unrated:  # a not-rated stock (no composite) beside rated ones
        portfolios.append(("with_not_rated", [{"ticker": unrated[0], "shares": 10},
                                              {"ticker": st[1], "shares": 10}]))
    return portfolios


def serialize_analysis(a):
    if not a or "error" in a:
        return {"error": a.get("error") if a else "empty"}
    positions = []
    pdf = a.get("holdings_df")
    if pdf is not None:
        for _, r in pdf.iterrows():
            positions.append({"ticker": r["ticker"], "type": r["type"], "market_value": clean(r["market_value"]),
                              "weight": clean(r["weight"]), "composite": clean(r.get("composite_score")),
                              "rating": r.get("overall_rating"), "sector": r.get("sector"),
                              "gain_pct": clean(r.get("gain_pct"))})
    return {
        "total_value": clean(a["total_value"]), "num_holdings": a["num_holdings"], "num_stocks": a["num_stocks"],
        "num_etfs": a["num_etfs"], "num_unmatched": a["num_unmatched"], "unmatched_tickers": a["unmatched_tickers"],
        "stock_weight": clean(a["stock_weight"]), "etf_weight": clean(a["etf_weight"]),
        "weighted_composite": clean(a["weighted_composite"]), "weighted_rating": a["weighted_rating"],
        "pillar_scores": {k: clean(v) for k, v in a["pillar_scores"].items()},
        "rating_distribution": {k: clean(v) for k, v in a["rating_distribution"].items()},
        "hhi": clean(a["hhi"]), "concentration_level": a["concentration_level"],
        "sector_weights": {k: {kk: clean(vv) for kk, vv in v.items()} for k, v in a["sector_weights"].items()},
        "factor_tilts": deep(a["factor_tilts"]), "positions": positions,
    }


def serialize_quant(df):
    if df is None or df.empty:
        return []
    return [{k: clean(r.get(k)) for k in ["ticker", "sector", "rating", "composite_score", "price",
                                          "weight_pct", "dollars", "shares", "market_cap_b"]}
            for _, r in df.iterrows()]


def portfolio_reference(ph):
    result = {"generated_at": datetime.now().isoformat(timespec="seconds"), "contexts": {}}
    for scheme, floor in CONTEXTS:
        raw = fetch_universe_data(get_broad_universe(floor), floor, lambda p, m: None)
        scored = score_universe(raw, WEIGHT_PRESETS[scheme]["weights"], sector_relative=True,
                                preset_name=scheme, price_histories={t: ph[t] for t in ph if t in raw})
        analyze_out = []
        for pid, holdings in make_portfolios(scored):
            analyze_out.append({"id": pid, "holdings": holdings,
                                "result": serialize_analysis(analyze_portfolio(holdings, scored))})
        quant_out = [{"id": f"{level}_{capital}", "capital": capital, "aggressiveness": level, "weight_scheme": scheme,
                      "positions": serialize_quant(build_optimal_portfolio(scored, capital, preset=level,
                                                                           weight_scheme=scheme))}
                     for capital, level in QUANT_CFGS]
        result["contexts"][f"{scheme}_{floor}"] = {"analyze": analyze_out, "quant": quant_out}
        log(f"  portfolio {scheme}_{floor}: {len(analyze_out)} portfolios, {len(quant_out)} quant configs")
    return result


# ── Doppelganger (from the June bake/doppelganger_oracle.py) ──────────────

def doppelganger_reference(scored):
    from doppelganger import find_doppelgangers
    from doppelganger_returns import aggregate_forward_returns
    stocks = scored[(scored["sector"] != "ETF") & scored["composite_score"].notna()]
    stocks = stocks.sort_values("composite_score", ascending=False)
    tickers = list(dict.fromkeys(stocks.index.tolist()[:12]
                                 + [stocks[stocks["sector"] == s].index[0] for s in stocks["sector"].dropna().unique()]))[:25]
    out = {"tickers": tickers, "cases": []}
    for tk in tickers:
        for opts in DOPPEL_OPTS:
            matches = find_doppelgangers(tk, scored, top_n=5, **opts)
            agg = aggregate_forward_returns(matches)
            out["cases"].append({
                "ticker": tk, "opts": opts,
                "matches": [{"match_key": m["match_key"], "similarity": m["similarity"], "era_bucket": m["era_bucket"],
                             "same_sector": m["same_sector"]} for m in matches],
                "agg": None if agg is None else {k: agg[k] for k in ["weighted_1yr_pct", "weighted_3yr_pct",
                                                                     "weighted_5yr_pct", "median_1yr_pct", "best_1yr",
                                                                     "worst_1yr", "contributing_count", "missing_count"]},
            })
    log(f"  doppelganger: {len(tickers)} tickers x {len(DOPPEL_OPTS)} options")
    return out


def doppelganger_db():
    import doppelganger as dg
    import doppelganger_returns as dgr
    return {"fingerprint_dimensions": dg.FINGERPRINT_DIMENSIONS, "historical_analogs": dg.HISTORICAL_ANALOGS,
            "forward_returns": dgr.FORWARD_RETURNS, "stats": dg.get_database_stats(), "tags": dg.get_tags_list()}


# ── risk metrics ──────────────────────────────────────────────────────────

def risk_reference(closes_by_ticker):
    import risk_metrics as rm
    out = {}
    for t, closes in closes_by_ticker.items():
        c = np.asarray(closes, dtype=float)
        rets = rm.daily_returns_from_prices(c)
        m = rm.compute_full_metrics(rets)
        cur_dd = abs((c[-1] - c.max()) / c.max()) * 100
        out[t] = {"cagr_pct": clean(m.get("cagr_pct")), "sharpe": clean(m.get("sharpe")),
                  "sortino": clean(m.get("sortino")), "calmar": clean(m.get("calmar")),
                  "max_drawdown_pct": clean(m.get("max_drawdown_pct")),
                  "volatility_pct": clean(m.get("volatility_annualized_pct")),
                  "current_drawdown_pct": clean(cur_dd), "n": int(len(c))}
    log(f"  risk: {len(out)} tickers")
    return out


def register_ml_forecasts(qh_dir):
    """The bake blends the ML 12-month forecasts into fair value (bake.py _load_pred12 +
    set_ml_forecasts, 2026-10-20); the references must too, or every top-25 tier that rests
    on fair value differs. Reads the newest universe_predictions CSV; registers nothing if none."""
    import glob
    import statistics
    import pandas as pd
    from fairvalue import set_ml_forecasts
    for d in (os.path.join(qh_dir, "mlpred_v7_data", "reports", "predictions"), os.path.join(qh_dir, "reports", "predictions")):
        files = sorted(glob.glob(os.path.join(d, "universe_predictions_*.csv")))
        if not files:
            continue
        df = pd.read_csv(files[-1])
        col = "pred_12m_level" if "pred_12m_level" in df.columns else "pred_12m"
        preds = {}
        for _, r in df.iterrows():
            try:
                f = float(r.get(col))
            except (TypeError, ValueError):
                continue
            if not (math.isnan(f) or math.isinf(f)):
                preds[str(r.get("ticker", ""))] = f
        if preds:
            set_ml_forecasts(preds, statistics.median(preds.values()))
            log(f"  ML forecasts: {len(preds)} from {os.path.basename(files[-1])}")
            return os.path.basename(files[-1])
    log("  ML forecasts: none found; fair value without the ML method")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="the bake's public/data directory")
    ap.add_argument("--out", required=True, help="quant-dashboard-pro-v2/scripts")
    ap.add_argument("--quant-historical", default=os.path.join(os.path.dirname(ROOT), "quant-historical"),
                    help="checkout holding the predictions CSV the bake used (read only)")
    a = ap.parse_args()
    predictions = register_ml_forecasts(a.quant_historical)
    uni = {f: json.load(open(os.path.join(a.data, f"universe_floor{f}.json"))) for f in ("0", "10")}
    closes = {}
    for t in RISK_TICKERS:
        p = os.path.join(a.data, "prices", f"{t}.json")
        if os.path.exists(p):
            closes[t] = json.load(open(p))["close"]
    base = fetch_universe_data(get_broad_universe(0), 0, lambda p, m: None)
    preview = score_universe(base, WEIGHT_PRESETS["equal"]["weights"], sector_relative=True, preset_name="equal")
    ph = price_histories(preview)
    scored_eq = score_universe(base, WEIGHT_PRESETS["equal"]["weights"], sector_relative=True,
                               preset_name="equal", price_histories=ph)
    refs = {"portfolio_oracle.json": portfolio_reference(ph),
            "doppelganger_oracle.json": doppelganger_reference(scored_eq),
            "risk_oracle.json": risk_reference(closes)}
    inputs = {"generated_at": datetime.now().isoformat(timespec="seconds"),
              "note": "inputs the parity references were computed from; scripts/validate-*.ts read these",
              "ml_forecasts": predictions,
              "universe": uni, "doppelganger_db": doppelganger_db(), "prices": closes}
    for name, obj in {**refs, "parity_inputs.json": inputs}.items():
        with open(os.path.join(a.out, name), "w") as f:
            json.dump(deep(obj), f, indent=None if name == "parity_inputs.json" else 2, allow_nan=False)
        log(f"wrote {name}")


if __name__ == "__main__":
    main()
