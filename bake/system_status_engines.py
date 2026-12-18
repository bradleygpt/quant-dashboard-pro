"""system_status.json's engines.return and watchdog blocks, decided here so they can be tested.

bake.py cannot be imported (it bakes at import), so these decisions live in this module and
bake.py calls them; tests/test_system_status_engines.py covers both.

WHAT "current" MEANS (2026-12-18). engines.return.asOf is the effective date of the
predictions the site serves: the month-end in universe_predictions_<date>.csv. The model is
monthly. predict serves the last COMPLETE calendar month (quant-historical
mlpred_v7/scripts/predict_returns.py serving_month_ends), so a healthy chain serves the
previous month-end all month. The old rule ("dated within 10 days of this bake") was a daily
rule applied to a monthly product. It read stale from the 11th of every month, including on
2026-12-18 after the first PASS since 2026-11-03, while the chain served exactly the month-end
it should (2026-11-30).

The rule now: the predictions are current when they are for the latest calendar month that
ended at least GRACE_DAYS before the bake. The grace covers the time between a month's last
session and the nightly that first serves it. That nightly is the same night when the month
ends on a weekday, and up to 4 days later when it ends on a weekend before a Monday holiday.
Comparing calendar months rather than dates also covers a month whose last session falls
before its last calendar day.

THE CLOUD BAKE (2026-12-18). The cloud rebake (quant-dashboard-pro-v2
.github/workflows/refresh.yml) runs bake.py without quant-historical, so it has no
predictions CSV and no watchdog_status.json. It wrote asOf null and watchdog null over the
nightly's values twice a day. It also never changes what the site serves for either. The
bulk data, mlpred.json included, stays at the pointer the nightly published, and only the
nightly pushes watchdog_status.json. So a bake without them reads both from the published
data directory it is given (BAKE_PUBLISHED_DATA) and recomputes `current` for its own time.
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta

GRACE_DAYS = 5


def _as_date(value) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)[:10]).date()
    except ValueError:
        return None


def expected_month(now: datetime | date, grace_days: int = GRACE_DAYS) -> tuple[int, int]:
    """(year, month) of the latest calendar month that ended at least grace_days before now."""
    today = now.date() if isinstance(now, datetime) else now
    # the last calendar day of the previous month, then step back a month while it is
    # inside the grace window
    month_end = today.replace(day=1) - timedelta(days=1)
    if (today - month_end).days < grace_days:
        month_end = month_end.replace(day=1) - timedelta(days=1)
    return month_end.year, month_end.month


def predictions_current(as_of, now: datetime | date,
                        grace_days: int = GRACE_DAYS) -> tuple[bool, str | None]:
    """(current, asOf as YYYY-MM-DD). An absent or unreadable as-of is never current."""
    d = _as_date(as_of)
    if d is None:
        return False, None
    return (d.year, d.month) >= expected_month(now, grace_days), d.isoformat()


def _read_json(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError):
        return None


def published_return_as_of(published_dir: str | None) -> str | None:
    """engines.return.asOf of the system_status.json already published in published_dir."""
    if not published_dir:
        return None
    doc = _read_json(os.path.join(published_dir, "system_status.json")) or {}
    ret = (doc.get("engines") or {}).get("return") or {}
    d = _as_date(ret.get("asOf"))
    return d.isoformat() if d else None


def return_as_of(local_effective_date: str | None,
                 published_dir: str | None) -> tuple[str | None, str]:
    """The served predictions' effective date, and where it came from.

    The bake's own predictions CSV wins. A bake without one serves the predictions the
    last local bake published, so it carries that as-of forward from the published data."""
    if _as_date(local_effective_date):
        return local_effective_date, "predictions CSV"
    carried = published_return_as_of(published_dir)
    if carried:
        return carried, "published system_status.json (this bake has no predictions CSV)"
    return None, "unavailable"


def watchdog_block(out_dir: str, published_dir: str | None) -> tuple[dict | None, str]:
    """system_status.watchdog from watchdog_status.json, and which copy it came from.

    The bake's output directory wins: the watchdog writes there locally. A bake without
    one (the cloud rebake) reads the copy already published. Neither copy is null."""
    for label, d in (("output", out_dir), ("published", published_dir)):
        if not d:
            continue
        wd = _read_json(os.path.join(d, "watchdog_status.json"))
        if wd is not None:
            return ({"ok": bool(wd.get("ok")), "alerts": wd.get("alerts") or [],
                     "checked_at": wd.get("checked_at")}, label)
    return None, "unavailable"
