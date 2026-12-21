"""Index weights for the leveraged index funds the dashboards grade by their underlying index.

A 3x fund has no stock pillars of its own; the dashboards show the grade of the index it tracks,
weighted by index weight. The weights come from each fund's own daily holdings file, which is
free: the fund holds the index's stocks directly (plus swaps and futures for the leverage), so the
stock lines in proportion to their market value are the index weights. Swaps, futures, cash and
money-market lines are left out. A file that lists stocks without market values falls back to
equal weight; a fund whose file cannot be read keeps its previous entry, with its own as-of date.

Writes index_weights.json (read by bake/bake.py). Free sources only. Run: python build_index_weights.py
"""
import csv
import io
import json
import os
import re
import sys
import time
from datetime import datetime

import requests

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index_weights.json")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124 Safari/537.36"}

FUNDS = {
    "TQQQ": {"index": "Nasdaq-100", "leverage": 3, "issuer": "ProShares",
             "source": "https://accounts.profunds.com/etfdata/ByFund/TQQQ-psdlyhld.csv"},
    "SPXL": {"index": "S&P 500", "leverage": 3, "issuer": "Direxion",
             "source": "https://www.direxion.com/holdings/SPXL.csv"},
    "SOXL": {"index": "ICE Semiconductor Index", "leverage": 3, "issuer": "Direxion",
             "source": "https://www.direxion.com/holdings/SOXL.csv"},
}

NOT_A_STOCK = re.compile(r"SWAP|FUTURE|E-MINI|CASH|TREAS|MNY MKT|MONEY MARKET|REPURCHASE|GOVT|T-BILL",
                         re.IGNORECASE)


def norm_ticker(t: str) -> str:
    return t.strip().upper().replace("/", "-").replace(".", "-").replace(" ", "-")


def _num(x):
    try:
        return float(str(x).replace(",", "").replace("$", "").strip())
    except ValueError:
        return None


def parse_direxion(text: str):
    lines = text.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith('"TradeDate"'))
    rows = list(csv.DictReader(io.StringIO("\n".join(lines[start:]))))
    as_of = None
    out = []
    for r in rows:
        t, desc = (r.get("StockTicker") or "").strip(), r.get("SecurityDescription") or ""
        as_of = as_of or (r.get("TradeDate") or "").split(" ")[0]
        if t and not NOT_A_STOCK.search(desc):
            out.append((norm_ticker(t), _num(r.get("MarketValue"))))
    return out, as_of


def parse_proshares(text: str):
    lines = text.splitlines()
    m = next((re.search(r"AS OF (\d{1,2}/\d{1,2}/\d{4})", l) for l in lines[:5] if "AS OF" in l), None)
    start = next(i for i, l in enumerate(lines) if l.startswith("Fund Ticker"))
    rows = list(csv.reader(io.StringIO("\n".join(lines[start:]))))
    head = [h.strip() for h in rows[0]]
    it, idesc, imv = head.index("Security Ticker"), head.index("Security Description"), head.index("Market Value")
    out = []
    for r in rows[1:]:
        if len(r) <= imv:
            continue
        t, desc = r[it].strip(), r[idesc]
        if t and not NOT_A_STOCK.search(desc):
            out.append((norm_ticker(t), _num(r[imv])))
    return out, (m.group(1) if m else None)


def to_iso(us_date):
    try:
        return datetime.strptime(us_date, "%m/%d/%Y").strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def weights_from(lines):
    """[(ticker, market value or None)] -> ({ticker: weight}, weighting)."""
    agg = {}
    for t, mv in lines:
        agg[t] = agg.get(t, 0.0) + (mv or 0.0)
    if agg and all(v > 0 for v in agg.values()):
        total = sum(agg.values())
        return {t: round(v / total, 6) for t, v in sorted(agg.items())}, "index"
    n = len(agg)
    return ({t: round(1 / n, 6) for t in sorted(agg)} if n else {}), "equal"


def build(fetch=None, prev=None):
    fetch = fetch or (lambda url: requests.get(url, headers=UA, timeout=60).text)
    prev = prev or {}
    out = {"generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "funds": {}}
    for fund, cfg in FUNDS.items():
        entry = {**cfg}
        try:
            text = fetch(cfg["source"])
            lines, as_of = (parse_proshares if cfg["issuer"] == "ProShares" else parse_direxion)(text)
            weights, weighting = weights_from(lines)
            if len(weights) < 20:
                raise ValueError(f"only {len(weights)} stock lines")
            entry.update(asOf=to_iso(as_of), weighting=weighting, n=len(weights), weights=weights, stale=False)
        except Exception as e:  # noqa: BLE001 - keep the previous entry, never a blank one
            old = (prev.get("funds") or {}).get(fund)
            if not old:
                print(f"  {fund}: FAILED ({e}) and no previous entry", file=sys.stderr)
                continue
            entry = {**old, "stale": True}
            print(f"  {fund}: kept the {old.get('asOf')} entry ({e})", file=sys.stderr)
        out["funds"][fund] = entry
        print(f"  {fund}: {entry.get('n')} stocks, {entry.get('weighting')} weight, as of {entry.get('asOf')}")
        time.sleep(0.5)
    return out


if __name__ == "__main__":
    prev = json.load(open(OUT)) if os.path.exists(OUT) else {}
    data = build(prev=prev)
    if not data["funds"]:
        sys.exit("no fund weights built; index_weights.json left as it was")
    json.dump(data, open(OUT, "w"), indent=1, sort_keys=False)
    print(f"wrote {OUT}")
