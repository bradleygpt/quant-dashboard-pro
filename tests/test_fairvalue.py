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
