"""Sharpe and Sortino conventions for RiskAnalytics and PerformanceTracker."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from forexsmartbot.analytics.risk_analytics import RiskAnalytics
from forexsmartbot.core.interfaces import Trade
from forexsmartbot.monitoring.performance_tracker import PerformanceTracker

# Per-trade returns in percent: entry 100, quantity 1, pnl equal to the return.
RETURNS_PCT = [1.0, -2.0, 3.0, -1.0, 2.0, 0.5]


def _analytics(returns_pct):
    ra = RiskAnalytics()
    start = datetime(2026, 1, 5)
    for i, r in enumerate(returns_pct):
        ra.add_trade(
            Trade(
                symbol="EURUSD",
                side=1,
                quantity=1.0,
                entry_price=100.0,
                exit_price=100.0 + r,
                pnl=r,
                strategy="test",
                entry_time=start + timedelta(days=i),
                exit_time=start + timedelta(days=i, hours=1),
            )
        )
    return ra


def test_sharpe_uses_percent_risk_free_rate_and_sample_deviation():
    r = np.array(RETURNS_PCT)
    rf = 2.0 / 252
    expected = (r.mean() - rf) / r.std(ddof=1) * np.sqrt(252)
    got = _analytics(RETURNS_PCT).calculate_risk_adjusted_returns()["sharpe_ratio"]
    assert got == pytest.approx(expected)


def test_sortino_uses_downside_deviation_over_every_return():
    r = np.array(RETURNS_PCT)
    rf = 2.0 / 252
    downside = np.sqrt(np.mean(np.minimum(0.0, r - rf) ** 2))
    expected = (r.mean() - rf) / downside * np.sqrt(252)
    got = _analytics(RETURNS_PCT).calculate_risk_adjusted_returns()["sortino_ratio"]
    assert got == pytest.approx(expected)


def test_sortino_with_a_single_losing_trade_is_not_zero():
    got = _analytics([1.0, 2.0, -1.0, 1.5]).calculate_risk_adjusted_returns()["sortino_ratio"]
    assert got > 0


def test_performance_tracker_sortino_single_loss():
    tracker = PerformanceTracker()
    for profit in (1.0, 2.0, -1.0, 1.5):
        tracker.record_trade("s", {"profit": profit, "entry_price": 100.0})
    metrics = tracker.calculate_metrics("s", risk_free_rate=0.0)
    r = np.array([0.01, 0.02, -0.01, 0.015])
    expected = np.sqrt(252) * r.mean() / np.sqrt(np.mean(np.minimum(0.0, r) ** 2))
    assert metrics.sortino_ratio == pytest.approx(expected)
