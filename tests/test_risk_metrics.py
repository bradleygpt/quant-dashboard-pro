"""Beta/alpha must pair stock and benchmark returns by date, not by position."""
import numpy as np
import pandas as pd
import pytest

from risk_metrics import compute_beta_vs_benchmark, compute_full_metrics


def _series():
    idx = pd.bdate_range("2025-01-01", periods=300, tz="America/New_York")
    rng = np.random.default_rng(1)
    spy = pd.Series(rng.normal(0, 0.01, len(idx)), index=idx)
    stock = 2.0 * spy
    stock = stock.drop(idx[150])          # one missing day (halt / data gap)
    return stock, spy


def test_beta_aligns_on_dates():
    stock, spy = _series()
    assert compute_beta_vs_benchmark(stock, spy) == pytest.approx(2.0, abs=1e-6)


def test_full_metrics_beta_aligns_on_dates():
    stock, spy = _series()
    m = compute_full_metrics(stock, spy)
    assert m["beta"] == pytest.approx(2.0, abs=1e-6)


def test_plain_arrays_still_work():
    rng = np.random.default_rng(2)
    b = rng.normal(0, 0.01, 200)
    assert compute_beta_vs_benchmark(1.5 * b, b) == pytest.approx(1.5)
