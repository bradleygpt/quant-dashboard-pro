"""Fair value fixes: per-method premiums use the shared price; no $0 'Fairly Valued'."""
import pytest

from fairvalue import compute_fair_value
from tests.helpers import make_scored_df


def test_each_method_premium_is_measured_against_the_price_passed_in():
    df = make_scored_df()                       # cached price 100
    fv = compute_fair_value("TGT", df, current_price=105.0)
    assert "error" not in fv and fv["methods"]
    assert fv["current_price"] == 105.0
    for name, md in fv["methods"].items():
        expected = round((105.0 / md["fair_value"] - 1) * 100, 1)
        assert md["premium_discount_pct"] == pytest.approx(expected), name


def test_method_fair_values_do_not_move_with_the_display_price():
    # EPS/sales/book per share come from the cached price and the cached multiples,
    # which were measured together, so only the premiums change with current_price.
    df = make_scored_df()
    a = compute_fair_value("TGT", df)
    b = compute_fair_value("TGT", df, current_price=105.0)
    assert {k: v["fair_value"] for k, v in a["methods"].items()} == \
           {k: v["fair_value"] for k, v in b["methods"].items()}


def _all_methods_out_of_bounds_df():
    # Only the analyst method can run, and its target is 6x the price, outside the
    # 0.2x-3x sanity band, so no method survives into the composite.
    return make_scored_df({"trailingPE": None, "forwardPE": None, "earningsGrowth": None,
                           "revenueGrowth": None, "analyst_mean_target_upside": 5.0})


def test_no_surviving_method_is_an_error_not_a_zero_dollar_fairly_valued():
    fv = compute_fair_value("TGT", _all_methods_out_of_bounds_df())
    assert "error" in fv
    assert fv.get("verdict") != "Fairly Valued"
    assert not fv.get("composite_fair_value")


def test_buy_point_never_gets_a_zero_dollar_fair_value_component():
    from buy_point import compute_buy_point
    from tests.helpers import make_history
    bp = compute_buy_point("TGT", _all_methods_out_of_bounds_df(), fair_value=None,
                           price_history=make_history(last_close=100.0), current_price=100.0)
    assert "error" not in bp
    assert "Fair Value Discount" not in bp["components"]
    assert all(c["price"] > 0 for c in bp["components"].values())
