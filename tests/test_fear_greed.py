"""A missing S&P 500 series must not score as 'at the all-time high'."""
from sentiment import compute_fear_greed


def _sp(components):
    return next(c for c in components if c["name"] == "S&P 500 vs All-Time High")


def test_missing_sp500_is_neutral_and_marked_unavailable():
    fg = compute_fear_greed({}, {}, [], {})   # every fetch failed
    sp = _sp(fg["components"])
    assert sp["score"] == 50
    assert sp["value"] == "N/A"
    # All six inputs missing → every component neutral → neutral composite.
    assert fg["score"] == 50.0


def test_present_sp500_is_still_scored_from_its_distance():
    idx = [{"name": "S&P 500", "distance_from_ath_pct": -10.0}]
    sp = _sp(compute_fear_greed({}, {}, idx, {})["components"])
    assert sp["score"] == round(100 - 33.3, 1)
    assert sp["value"] == "-10.0%"
