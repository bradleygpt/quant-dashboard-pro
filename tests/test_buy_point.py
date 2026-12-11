"""Buy point fixes."""
import pytest

import fairvalue
from buy_point import compute_buy_point
from fairvalue import compute_fair_value
from tests.helpers import make_history, make_scored_df


@pytest.fixture
def ml_forecast():
    # Register an ML forecast so the composite fair value depends on the price used.
    fairvalue.set_ml_forecasts({"TGT": 0.30}, 0.10)
    yield
    fairvalue.set_ml_forecasts({}, None)


def test_internal_fair_value_uses_the_explicit_current_price(ml_forecast):
    df = make_scored_df()                               # cached price 100
    hist = make_history(last_close=105.0)
    expected_fv = compute_fair_value("TGT", df, current_price=105.0)["composite_fair_value"]
    stale_fv = compute_fair_value("TGT", df)["composite_fair_value"]
    assert expected_fv != stale_fv                      # the test can tell them apart

    bp = compute_buy_point("TGT", df, fair_value=None, price_history=hist, current_price=105.0)
    comp = bp["components"]["Fair Value Discount"]
    assert comp["price"] == pytest.approx(round(expected_fv * 0.90, 2))


def test_bollinger_position_is_measured_at_the_explicit_current_price():
    hist = make_history(last_close=105.0)
    bp = compute_buy_point("TGT", None, fair_value=100.0, price_history=hist, current_price=60.0)
    # 60 is far below the 20-day lower band of a series trading near 105.
    assert bp["technicals"]["BB Position"] == "0/100"
    assert "Current BB position: 0/100" in bp["components"]["Bollinger Lower Band"]["description"]
