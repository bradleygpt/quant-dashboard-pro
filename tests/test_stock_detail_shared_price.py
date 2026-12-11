"""Fix 1: the Stock Detail page fetches current_price once and passes it explicitly."""
import ast
import math
import os
from unittest import mock

import pytest

import buy_point
from buy_point import compute_buy_point
from fairvalue import compute_fair_value
from price_context import resolve_price_context
from tests.helpers import make_history, make_scored_df

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")


def test_history_is_fetched_once_and_current_price_is_its_last_close():
    calls = []

    def fetch(ticker, period):
        calls.append((ticker, period))
        return make_history(last_close=105.0)

    ctx = resolve_price_context("TGT", make_scored_df(), fetch_history=fetch)
    assert calls == [("TGT", "1y")]
    assert ctx["current_price"] == pytest.approx(105.0)
    assert ctx["source"] == "live"
    assert ctx["history"] is not None


def test_falls_back_to_cached_price_and_reports_the_failure():
    def fetch(ticker, period):
        raise ConnectionError("throttled")

    ctx = resolve_price_context("TGT", make_scored_df(), fetch_history=fetch)
    assert ctx["current_price"] == pytest.approx(100.0)
    assert ctx["source"] == "cached"
    assert ctx["history"] is None
    assert "throttled" in ctx["error"]


def test_nan_cached_price_is_not_passed_on_as_a_price():
    df = make_scored_df({"currentPrice": float("nan")})
    ctx = resolve_price_context("TGT", df, fetch_history=lambda t, p: None)
    assert ctx["current_price"] is None
    assert ctx["source"] is None


def test_fair_value_and_buy_point_show_the_same_price_from_one_download():
    df = make_scored_df()  # cached price 100
    fetches = []

    def fetch(ticker, period):
        fetches.append(ticker)
        return make_history(last_close=105.0)  # live price 105

    ctx = resolve_price_context("TGT", df, fetch_history=fetch)
    with mock.patch.object(buy_point.yf, "Ticker", side_effect=AssertionError("refetched")) as yt:
        fv = compute_fair_value("TGT", df, current_price=ctx["current_price"])
        bp = compute_buy_point("TGT", df, fair_value=fv["composite_fair_value"],
                               price_history=ctx["history"], current_price=ctx["current_price"])
    assert "error" not in fv and "error" not in bp
    assert fv["current_price"] == bp["current_price"] == pytest.approx(105.0)
    assert fetches == ["TGT"]
    yt.assert_not_called()


# ── app.py wiring: the Stock Detail tab must use the shared price everywhere ──

def _stock_detail_calls(func_name):
    """Calls to func_name inside the first `with tab_detail:` block of app.py."""
    tree = ast.parse(open(APP, encoding="utf-8").read())
    blocks = [n for n in tree.body if isinstance(n, ast.With)
              and any(isinstance(i.context_expr, ast.Name) and i.context_expr.id == "tab_detail"
                      for i in n.items)]
    assert blocks, "no `with tab_detail:` block found in app.py"
    calls = []
    for node in ast.walk(blocks[0]):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == func_name:
            calls.append(node)
    return calls


def _kw(call):
    return {k.arg for k in call.keywords}


def test_every_fair_value_call_on_stock_detail_gets_the_shared_price():
    calls = _stock_detail_calls("compute_fair_value")
    assert calls, "expected compute_fair_value calls on Stock Detail"
    for c in calls:
        assert "current_price" in _kw(c), f"compute_fair_value at line {c.lineno} has no current_price"


def test_buy_point_on_stock_detail_gets_the_shared_price_and_history():
    calls = _stock_detail_calls("compute_buy_point")
    assert calls, "expected a compute_buy_point call on Stock Detail"
    for c in calls:
        assert {"current_price", "price_history"} <= _kw(c), (
            f"compute_buy_point at line {c.lineno} must get current_price and price_history")


def test_stock_detail_resolves_the_price_exactly_once():
    assert len(_stock_detail_calls("resolve_price_context")) == 1
    src = open(APP, encoding="utf-8").read()
    assert 'history(period="5d")' not in src.split("with tab_detail:")[1].split("with tab_doppel:")[0]
