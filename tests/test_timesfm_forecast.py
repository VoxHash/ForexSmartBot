"""TimesFM forecast strategy: decile band to signal, and optional live model run."""

from __future__ import annotations

import numpy as np
import pytest

from forexsmartbot.strategies.timesfm_forecast import (
    TIMESFM_AVAILABLE,
    TimesFMForecastStrategy,
    forecast_signal,
)


def test_long_when_lower_band_clears_last_close():
    deciles = np.linspace(1.1020, 1.1100, 9)
    assert forecast_signal(1.1000, deciles, band=0.3, threshold=0.001) == 1


def test_short_when_upper_band_below_last_close():
    deciles = np.linspace(1.0900, 1.0980, 9)
    assert forecast_signal(1.1000, deciles, band=0.3, threshold=0.001) == -1


def test_flat_when_band_straddles_last_close():
    deciles = np.linspace(1.0950, 1.1050, 9)
    assert forecast_signal(1.1000, deciles) == 0


def test_rejects_bad_inputs():
    assert forecast_signal(0.0, np.linspace(1, 2, 9)) == 0
    assert forecast_signal(1.0, [1.0, 1.1]) == 0


@pytest.mark.skipif(not TIMESFM_AVAILABLE, reason='needs pip install "forexsmartbot[forecast]"')
def test_live_forecast_on_eurusd():
    yf = pytest.importorskip("yfinance")
    df = yf.download("EURUSD=X", period="2y", interval="1d", progress=False, auto_adjust=False)
    if df.empty:
        pytest.skip("no market data")
    df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
    strategy = TimesFMForecastStrategy(device="cpu")
    deciles = strategy.forecast(df["Close"].to_numpy(dtype=float)[-512:])
    assert deciles.shape == (12, 9)
    assert strategy.signal(strategy.indicators(df)) in (-1, 0, 1)
