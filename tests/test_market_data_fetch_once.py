"""Home, Market Regime and Sentiment each called the uncached sentiment fetchers.

st.tabs runs every tab body on every rerun, so each interaction downloaded the 10
index histories (period="max"), VIX and the Wilshire 5000 three times, and the three
Fear & Greed gauges could disagree. app.py must call them only through st.cache_data
wrappers.
"""
import ast
import os

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")
FETCHERS = {"fetch_index_data", "fetch_vix_data", "fetch_buffett_indicator"}


def _is_cached(fn):
    for d in fn.decorator_list:
        t = d.func if isinstance(d, ast.Call) else d
        if isinstance(t, ast.Attribute) and t.attr == "cache_data":
            return True
    return False


def test_sentiment_fetchers_are_only_called_inside_cached_wrappers():
    tree = ast.parse(open(APP, encoding="utf-8").read())
    allowed = set()
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef) and _is_cached(fn):
            allowed |= {id(n) for n in ast.walk(fn)}
    offenders = [(n.lineno, n.func.id) for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and getattr(n.func, "id", None) in FETCHERS
                 and id(n) not in allowed]
    assert not offenders, f"uncached sentiment fetches in app.py: {offenders}"


def test_each_fetcher_has_exactly_one_cached_wrapper():
    tree = ast.parse(open(APP, encoding="utf-8").read())
    seen = []
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef) and _is_cached(fn):
            seen += [n.func.id for n in ast.walk(fn)
                     if isinstance(n, ast.Call) and getattr(n.func, "id", None) in FETCHERS]
    assert sorted(seen) == sorted(FETCHERS)
