"""system_status.json tells the truth after either kind of bake (2026-12-18).

Two defects, both seen on 2026-12-18:
  * The nightly bake after the first PASS since 2026-11-03 wrote engines.return
    {current: false, asOf: 2026-11-30}. The chain served exactly the month-end it should, but
    the old rule wanted a date within 10 days of the bake, which a monthly product misses
    from the 11th of every month.
  * The 10:51 UTC cloud rebake wrote {asOf: null} and watchdog null over the nightly's
    values, as every cloud bake has, because it runs without quant-historical.

bake.py cannot be imported (it bakes at import), so the decisions live in
bake/system_status_engines.py and are tested here. The wiring in bake.py is pinned by
reading its source.
"""
import json
import os
import re
from datetime import date, datetime

from bake.system_status_engines import (GRACE_DAYS, expected_month, predictions_current,
                                        published_return_as_of, return_as_of, watchdog_block)

BAKE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bake", "bake.py")


# ── what "current" means ──────────────────────────────────────────────────────

def test_the_month_end_served_all_month_is_current():
    """2026-12-18: the PASS served 2026-11-30, the month-end predict serves until December
    completes. The old 10-day rule called this stale."""
    assert predictions_current("2026-11-30", datetime(2026, 12, 18, 0, 43)) == (True, "2026-11-30")
    assert predictions_current("2026-11-30", date(2026, 12, 31))[0] is True


def test_a_missed_month_end_is_stale_once_the_grace_passes():
    assert predictions_current("2026-11-30", date(2027, 1, 5))[0] is False
    assert predictions_current("2026-10-30", date(2026, 12, 18)) == (False, "2026-10-30")


def test_the_grace_covers_the_nights_before_the_new_month_end_is_served():
    """The night a month ends, and up to four days after a weekend month-end before a
    Monday holiday, the previous month-end is still what a healthy chain serves."""
    for d in range(1, GRACE_DAYS):
        assert predictions_current("2026-11-30", date(2027, 1, d))[0] is True, d
    assert predictions_current("2026-12-31", date(2027, 1, 1))[0] is True


def test_a_month_whose_last_session_precedes_its_last_day_counts_as_that_month():
    """January 2027 ends on a Sunday, so its served month-end is Friday the 29th."""
    assert predictions_current("2027-01-29", date(2027, 2, 18))[0] is True


def test_absent_or_unreadable_as_of_is_never_current():
    assert predictions_current(None, date(2026, 12, 18)) == (False, None)
    assert predictions_current("not-a-date", date(2026, 12, 18)) == (False, None)


def test_expected_month():
    assert expected_month(date(2026, 12, 18)) == (2026, 11)
    assert expected_month(date(2027, 1, 4)) == (2026, 11)
    assert expected_month(date(2027, 1, 5)) == (2026, 12)


# ── the cloud bake carries the published values forward ───────────────────────

def _published(tmp_path, status=None, watchdog=None):
    d = tmp_path / "published"
    d.mkdir()
    if status is not None:
        (d / "system_status.json").write_text(json.dumps(status))
    if watchdog is not None:
        (d / "watchdog_status.json").write_text(json.dumps(watchdog))
    return str(d)


def test_the_local_predictions_csv_wins(tmp_path):
    pub = _published(tmp_path, {"engines": {"return": {"current": True, "asOf": "2026-10-30"}}})
    assert return_as_of("2026-11-30", pub) == ("2026-11-30", "predictions CSV")


def test_a_bake_without_predictions_carries_the_published_as_of(tmp_path):
    """The cloud rebake never changes the served predictions (the bulk pointer is carried
    verbatim), so the true as-of is the one the nightly published."""
    pub = _published(tmp_path, {"engines": {"return": {"current": False, "asOf": "2026-11-30"}}})
    asof, src = return_as_of(None, pub)
    assert asof == "2026-11-30" and "published" in src
    # and `current` is recomputed for the cloud bake's own time, not copied
    assert predictions_current(asof, datetime(2026, 12, 18, 10, 51)) == (True, "2026-11-30")


def test_nothing_published_and_no_csv_is_unavailable_not_invented(tmp_path):
    assert return_as_of(None, None) == (None, "unavailable")
    assert return_as_of(None, _published(tmp_path)) == (None, "unavailable")
    assert published_return_as_of(str(tmp_path / "missing")) is None


def test_watchdog_prefers_the_output_dir_then_the_published_copy(tmp_path):
    flag_out = {"ok": True, "alerts": [], "checked_at": "2026-12-18T18:00:00"}
    flag_pub = {"ok": False, "alerts": [{"kind": "lapsed_pin"}], "checked_at": "2026-12-18T00:30:00",
                "suppressed": [{"kind": "x"}]}
    out = tmp_path / "out"
    out.mkdir()
    pub = _published(tmp_path, watchdog=flag_pub)

    block, src = watchdog_block(str(out), pub)        # cloud bake: no local copy
    assert src == "published"
    assert block == {"ok": False, "alerts": [{"kind": "lapsed_pin"}],
                     "checked_at": "2026-12-18T00:30:00"}

    (out / "watchdog_status.json").write_text(json.dumps(flag_out))
    assert watchdog_block(str(out), pub) == (
        {"ok": True, "alerts": [], "checked_at": "2026-12-18T18:00:00"}, "output")


def test_watchdog_is_null_only_when_no_copy_exists(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    assert watchdog_block(str(out), None) == (None, "unavailable")


# ── the wiring in bake.py ─────────────────────────────────────────────────────

def _src():
    with open(BAKE, encoding="utf-8") as f:
        return f.read()


def test_bake_uses_the_module_and_the_old_ten_day_rule_is_gone():
    src = _src()
    assert "def _is_current" not in src
    assert re.search(r"return_as_of\(_mlpred_eff, _published\)", src)
    assert re.search(r"predictions_current\(_ret_asof, _bake_now\)", src)
    assert re.search(r"watchdog_block\(OUT, _published\)", src)
    assert re.search(r"os\.environ\.get\(\"BAKE_PUBLISHED_DATA\"\)", src)


def test_bake_writes_the_computed_values_into_system_status():
    src = _src()
    assert re.search(r'"return": \{"current": _ret_cur, "asOf": _ret_d\}', src)
    assert re.search(r'"watchdog": _watchdog,', src)
