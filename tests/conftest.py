"""Shared pytest setup.

The tests run offline: yfinance and streamlit are replaced with small stand-ins
when they aren't installed, so `pytest tests/` needs only pandas, numpy and pytest.

The streamlit stand-in copies the two parts of st.cache_data's behavior that the
tests rely on (both documented by Streamlit):
  * parameters whose names start with "_" are NOT part of the cache key;
  * a call that raises is not cached.
"""
import functools
import os
import sys
import types
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _make_fake_cache_decorator():
    def cache_data(func=None, **_kwargs):
        def decorate(fn):
            import inspect
            store = {}
            sig = inspect.signature(fn)

            @functools.wraps(fn)
            def wrapper(*args, **kwargs):
                bound = sig.bind(*args, **kwargs)
                bound.apply_defaults()
                key = tuple((k, repr(v)) for k, v in bound.arguments.items()
                            if not k.startswith("_"))
                if key in store:
                    return store[key]
                result = fn(*args, **kwargs)   # an exception propagates, nothing stored
                store[key] = result
                return result

            wrapper.clear = store.clear
            return wrapper

        if func is not None and callable(func):
            return decorate(func)
        return decorate

    return cache_data


try:  # pragma: no cover - depends on the environment
    import streamlit  # noqa: F401
except ImportError:
    st = types.ModuleType("streamlit")
    st.cache_data = _make_fake_cache_decorator()
    st.cache_resource = _make_fake_cache_decorator()
    st.session_state = {}
    st.__getattr__ = lambda name: mock.MagicMock(name=f"st.{name}")
    sys.modules["streamlit"] = st

try:  # pragma: no cover - depends on the environment
    import yfinance  # noqa: F401
except ImportError:
    yf = types.ModuleType("yfinance")

    def _no_network(*_a, **_k):
        raise RuntimeError("yfinance is not available in the test environment; patch yf.Ticker")

    yf.Ticker = _no_network
    yf.download = _no_network
    sys.modules["yfinance"] = yf
