"""TimesFM 3.0 zero-shot forecast strategy.

Uses Google Research's TimesFM time-series foundation model
(https://github.com/google-research/timesfm, Apache-2.0) as an external
dependency: ``pip install "forexsmartbot[forecast]"``. Weights are fetched from
Hugging Face (``google/timesfm-3.0-pytorch``) on first use.
"""

import importlib.util
from typing import Any, Dict, Optional, Sequence

import numpy as np
import pandas as pd

from ..core.interfaces import IStrategy

TIMESFM_AVAILABLE = importlib.util.find_spec("timesfm3") is not None

# TimesFM 3.0 returns nine deciles: 0.1, 0.2, ..., 0.9.
DECILES = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)


def forecast_signal(last_close: float, deciles: Sequence[float],
                    band: float = 0.3, threshold: float = 0.001) -> int:
    """Turn the deciles forecast for the horizon's last step into a signal.

    Long only when the ``band`` quantile clears the last close by ``threshold``;
    short only when the ``1 - band`` quantile sits below it by ``threshold``.
    """
    if last_close <= 0 or len(deciles) != len(DECILES):
        return 0
    low = float(np.interp(band, DECILES, deciles))
    high = float(np.interp(1.0 - band, DECILES, deciles))
    if low > last_close * (1 + threshold):
        return 1
    if high < last_close * (1 - threshold):
        return -1
    return 0


class TimesFMForecastStrategy(IStrategy):
    """Trades when TimesFM's quantile band agrees on direction over the horizon."""

    def __init__(self, context_length: int = 512, horizon: int = 12,
                 band: float = 0.3, threshold: float = 0.001,
                 checkpoint: str = "google/timesfm-3.0-pytorch",
                 device: Optional[str] = None, atr_period: int = 14):
        if not TIMESFM_AVAILABLE:
            raise ImportError('TimesFM is required. Install with: pip install "forexsmartbot[forecast]"')
        self._context_length = context_length
        self._horizon = horizon
        self._band = band
        self._threshold = threshold
        self._checkpoint = checkpoint
        self._device = device
        self._atr_period = atr_period
        self._name = "TimesFM Forecast"
        self._forecaster = None
        self._cache_key = None
        self._cache_signal = 0

    @property
    def name(self) -> str:
        return self._name

    @property
    def params(self) -> Dict[str, Any]:
        return {
            'context_length': self._context_length,
            'horizon': self._horizon,
            'band': self._band,
            'threshold': self._threshold,
            'checkpoint': self._checkpoint,
            'atr_period': self._atr_period,
        }

    def set_params(self, **kwargs) -> None:
        if 'context_length' in kwargs:
            self._context_length = int(kwargs['context_length'])
        if 'horizon' in kwargs:
            self._horizon = int(kwargs['horizon'])
        if 'band' in kwargs:
            self._band = float(kwargs['band'])
        if 'threshold' in kwargs:
            self._threshold = float(kwargs['threshold'])
        if 'checkpoint' in kwargs and kwargs['checkpoint'] != self._checkpoint:
            self._checkpoint = kwargs['checkpoint']
            self._forecaster = None
        if 'atr_period' in kwargs:
            self._atr_period = int(kwargs['atr_period'])
        self._cache_key = None

    def _get_forecaster(self):
        if self._forecaster is None:
            from timesfm3 import TimesFM3Forecaster
            self._forecaster = TimesFM3Forecaster.from_pretrained(self._checkpoint, device=self._device)
        return self._forecaster

    def forecast(self, closes: np.ndarray) -> np.ndarray:
        """Deciles for each step of the horizon, shape ``(horizon, 9)``."""
        out = self._get_forecaster().predict(
            closes.astype(np.float32), horizon=self._horizon, return_quantiles=True
        )
        return np.asarray(out.quantiles)

    def indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        high_low = out['High'] - out['Low']
        high_close = (out['High'] - out['Close'].shift()).abs()
        low_close = (out['Low'] - out['Close'].shift()).abs()
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        out['ATR'] = tr.rolling(self._atr_period).mean()
        return out

    def signal(self, df: pd.DataFrame) -> int:
        closes = df['Close'].dropna().to_numpy(dtype=float)[-self._context_length:]
        if len(closes) < 64:
            return 0
        key = (df.index[-1], len(df), float(closes[-1]))
        if key == self._cache_key:
            return self._cache_signal
        deciles = self.forecast(closes)[-1]
        self._cache_signal = forecast_signal(float(closes[-1]), deciles, self._band, self._threshold)
        self._cache_key = key
        return self._cache_signal

    def volatility(self, df: pd.DataFrame) -> Optional[float]:
        if 'ATR' not in df or len(df) == 0:
            return None
        atr = float(df['ATR'].iloc[-1])
        price = float(df['Close'].iloc[-1])
        if pd.isna(atr) or pd.isna(price) or price == 0:
            return None
        return atr / price

    def stop_loss(self, df: pd.DataFrame, entry_price: float, side: int) -> Optional[float]:
        if 'ATR' not in df or len(df) == 0:
            return None
        atr = float(df['ATR'].iloc[-1])
        if pd.isna(atr) or atr == 0:
            return None
        return entry_price - 2 * atr if side > 0 else entry_price + 2 * atr

    def take_profit(self, df: pd.DataFrame, entry_price: float, side: int) -> Optional[float]:
        if 'ATR' not in df or len(df) == 0:
            return None
        atr = float(df['ATR'].iloc[-1])
        if pd.isna(atr) or atr == 0:
            return None
        return entry_price + 4 * atr if side > 0 else entry_price - 4 * atr
