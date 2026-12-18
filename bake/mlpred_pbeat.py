"""P(beat) in mlpred.json (2026-12-18, Bradley: keep P(beat) as a research column, current on
both dashboards).

P(beat) is the c78q classifier's probability that a stock's next 21 trading days' return lands
in the top 22% of the eligible universe. predict writes it into the predictions CSV
(c78q_posterior, c78q_rank) together with the date of those values (c78q_as_of) - normally the
month-end the predictions are for; when the nightly's P(beat) step failed, the last good date.

The bake used to back-fill c78q_post from the newest c78q_target_*.csv, a top-8 "what you'd buy"
file last written 2026-08-28, which put 8 stale Aug 28 values beside Nov 30 predictions and
blanks everywhere else, with no date on the page. Now the values come only from the CSV, the
payload carries their one as-of date, and values without a date are not published.
"""
from __future__ import annotations


def pbeat_as_of(df) -> str | None:
    """The as-of date of the P(beat) values in a predictions frame (None when undated)."""
    if "c78q_as_of" not in df.columns:
        return None
    vals = sorted({str(v) for v in df["c78q_as_of"].dropna() if str(v).strip()})
    return vals[-1] if vals else None


def apply_pbeat(rows: list, as_of: str | None) -> int:
    """Blank every row's P(beat) when the values carry no date; return how many rows have one.
    A row without a value keeps null (the dashboards show a dash), never an older value."""
    if as_of is None:
        for r in rows:
            r["c78q_post"] = None
            r["c78q_rank"] = None
    return sum(1 for r in rows if r.get("c78q_post") is not None)
