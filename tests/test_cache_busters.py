"""Cache-buster arguments must be part of st.cache_data's key.

Streamlit does not hash parameters whose names start with an underscore, so a
`_mtime` argument never invalidated anything: a new fundamentals_cache.json
pushed by CI kept being ignored until the TTL (12-24h) ran out.
"""
import ast
import json
import os

import data_fetcher

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _write_cache(path, prefix, mtime):
    with open(path, "w") as f:
        json.dump({f"{prefix}{i:03d}": {"marketCap": 1} for i in range(101)}, f)
    os.utime(path, (mtime, mtime))


def test_universe_refreshes_when_the_cache_file_changes(tmp_path, monkeypatch):
    path = tmp_path / "fundamentals_cache.json"
    monkeypatch.setattr(data_fetcher, "BUNDLED_CACHE_FILE", str(path))
    data_fetcher._get_broad_universe_cached.clear()

    _write_cache(path, "OLD", 1_700_000_000)
    assert data_fetcher.get_broad_universe()[0] == "OLD000"

    _write_cache(path, "NEW", 1_700_000_500)   # CI pushed a new file
    assert data_fetcher.get_broad_universe()[0] == "NEW000"


def test_single_ticker_lookup_refreshes_when_the_cache_file_changes(tmp_path, monkeypatch):
    path = tmp_path / "fundamentals_cache.json"
    monkeypatch.setattr(data_fetcher, "BUNDLED_CACHE_FILE", str(path))
    data_fetcher._fetch_single_ticker_cached.clear()

    _write_cache(path, "T", 1_700_000_000)
    assert data_fetcher.fetch_single_ticker("T000") == {"marketCap": 1}

    with open(path, "w") as f:
        json.dump({f"T{i:03d}": {"marketCap": 2} for i in range(101)}, f)
    os.utime(path, (1_700_000_500, 1_700_000_500))
    assert data_fetcher.fetch_single_ticker("T000") == {"marketCap": 2}


def _cached_functions(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for d in node.decorator_list:
                target = d.func if isinstance(d, ast.Call) else d
                if isinstance(target, ast.Attribute) and target.attr == "cache_data":
                    yield node


def test_no_cached_function_takes_an_underscore_cache_buster():
    for fname in ("app.py", "data_fetcher.py"):
        for fn in _cached_functions(os.path.join(ROOT, fname)):
            for a in fn.args.args:
                assert not (a.arg.startswith("_") and "mtime" in a.arg), (
                    f"{fname}:{fn.lineno} {fn.name}({a.arg}) is ignored by st.cache_data")
