"""P(beat) in mlpred.json comes only from the predictions CSV, with its as-of date (2026-12-18).

Until today the bake back-filled c78q_post from the newest c78q_target_*.csv - a top-8 book last
written 2026-08-28 - so the Prolepsis tab showed 7 stale Aug 28 values beside Nov 30 predictions
and dashes everywhere else, with no date. bake.py cannot be imported (it bakes at import), so the
logic lives in bake/mlpred_pbeat.py and is tested here, and its wiring is pinned by source.
"""
import os

import pandas as pd

from bake.mlpred_pbeat import apply_pbeat, pbeat_as_of

BAKE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bake", "bake.py")


def _rows():
    return [{"ticker": "AAA", "c78q_post": 0.71, "c78q_rank": 3},
            {"ticker": "BBB", "c78q_post": None, "c78q_rank": None}]


def test_the_as_of_comes_from_the_csv_column():
    df = pd.DataFrame({"ticker": ["AAA", "BBB"], "c78q_as_of": ["2026-11-30", "2026-11-30"]})
    assert pbeat_as_of(df) == "2026-11-30"


def test_a_csv_without_a_date_publishes_no_pbeat():
    df = pd.DataFrame({"ticker": ["AAA"], "c78q_posterior": [0.71]})
    assert pbeat_as_of(df) is None
    rows = _rows()
    assert apply_pbeat(rows, None) == 0
    assert all(r["c78q_post"] is None and r["c78q_rank"] is None for r in rows)


def test_dated_values_pass_and_a_row_without_one_stays_null():
    rows = _rows()
    assert apply_pbeat(rows, "2026-11-30") == 1
    assert rows[0]["c78q_post"] == 0.71 and rows[1]["c78q_post"] is None


def _src():
    with open(BAKE, encoding="utf-8") as f:
        return f.read()


def test_the_bake_no_longer_reads_the_top8_target_file_or_publishes_a_basket_flag():
    src = _src()
    assert 'glob(os.path.join(_tdir, "c78q_target_*.csv"))' not in src
    assert '"c78q_top8"' not in src
    assert '"c78q_as_of": _pb_asof' in src


def test_the_pbeat_import_cannot_be_swallowed_by_the_mlpred_try():
    src = _src()
    imp = src.index("from mlpred_pbeat import apply_pbeat, pbeat_as_of")
    assert imp < src.index("try:\n    import glob as _glob"), \
        "a missing mlpred_pbeat must crash the bake, not quietly skip mlpred.json"
