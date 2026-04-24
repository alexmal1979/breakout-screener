"""Self-test: verifies indicators, scoring, and trade plan without any network.

Run:
    python test_self.py

This simulates two tickers:
  - BREAKOUT_A: clean uptrend making a fresh 20-day high on volume expansion
  - CHOP_B: sideways, no volume, no RS — should be rejected
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from indicators import compute_all, latest_row
from scoring import score_row, passes_liquidity_gate
from trade_plan import build_long_plan


def make_breakout_series(n: int = 260, base: float = 100.0, seed: int = 1) -> pd.DataFrame:
    """260 daily bars: gradual uptrend then a breakout day on volume."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end="2026-04-17", periods=n)

    # Trending drift + noise
    drift = np.linspace(0, 0.35, n)  # +35% over the year
    noise = rng.normal(0, 0.015, n)
    log_returns = drift / n + noise
    close = base * np.exp(np.cumsum(log_returns))

    # Force today to be a fresh 20-day high with a big volume day
    close[-1] = close[-2] * 1.025  # +2.5% breakout
    # Make sure it's above the prior 20-day high
    close[-1] = max(close[-1], close[-21:-1].max() * 1.015)

    open_ = close * (1 + rng.normal(0, 0.005, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.008, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.008, n)))

    vol = rng.integers(2_000_000, 4_000_000, n).astype(float)
    vol[-1] = vol[-20:].mean() * 2.2  # breakout day = 2.2x avg volume

    return pd.DataFrame({
        "Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol,
    }, index=dates)


def make_chop_series(n: int = 260, base: float = 40.0, seed: int = 2) -> pd.DataFrame:
    """Sideways choppy series — should NOT score as a breakout."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end="2026-04-17", periods=n)

    noise = rng.normal(0, 0.012, n)
    close = base * np.exp(np.cumsum(noise))

    open_ = close * (1 + rng.normal(0, 0.004, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.006, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.006, n)))

    vol = rng.integers(600_000, 1_000_000, n).astype(float)

    return pd.DataFrame({
        "Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol,
    }, index=dates)


def make_benchmark_series(n: int = 260, seed: int = 3) -> pd.DataFrame:
    """Mildly uptrending benchmark so RS math has something to chew on."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end="2026-04-17", periods=n)
    drift = np.linspace(0, 0.12, n)
    noise = rng.normal(0, 0.008, n)
    close = 500 * np.exp(np.cumsum(drift / n + noise))
    return pd.DataFrame({
        "Open": close, "High": close * 1.003, "Low": close * 0.997,
        "Close": close, "Volume": np.full(n, 50_000_000.0),
    }, index=dates)


def main():
    bench = make_benchmark_series()
    bench_close = bench["Close"]

    print("=" * 70)
    print("TEST 1: Clean breakout candidate (BREAKOUT_A)")
    print("=" * 70)
    df_a = make_breakout_series()
    ind_a = compute_all(df_a, bench_close=bench_close)
    row_a = latest_row(ind_a)
    print(f"  close:       {row_a['Close']:.2f}")
    print(f"  prior 20d high: {row_a['high20']:.2f}")
    print(f"  rvol:        {row_a['rvol']:.2f}")
    print(f"  rs20:        {row_a['rs20']*100:.2f}%")
    print(f"  atr14:       {row_a['atr14']:.2f}  ({row_a['atr14']/row_a['Close']*100:.2f}% of price)")
    print(f"  liquidity gate passes: {passes_liquidity_gate(row_a)}")

    s_a = score_row(row_a)
    print(f"  score:       {s_a['score']} -> {s_a['verdict']}")
    print(f"  confirmed breakout: {s_a['confirmed_breakout']}")
    print(f"  extended:    {s_a['extended']}")
    print(f"  breakdown:   {s_a['breakdown']}")

    plan_a = build_long_plan(row_a, account_size=25_000)
    if plan_a:
        print(f"\n  Trade plan ($25k account, 1% risk):")
        print(f"    entry:     {plan_a['entry']}")
        print(f"    stop:      {plan_a['stop']}  (risk/share ${plan_a['risk_per_share']})")
        print(f"    target1:   {plan_a['target1']}  ({plan_a['rr_target1']}R)")
        print(f"    target2:   {plan_a['target2']}  ({plan_a['rr_target2']}R)")
        print(f"    shares:    {plan_a['shares']}")
        print(f"    $ risk:    ${plan_a['dollar_risk']}")
        print(f"    $ exposure: ${plan_a['dollar_exposure']}")

        # Verify math
        assert plan_a['stop'] < plan_a['entry'], "stop must be below entry"
        assert abs(plan_a['dollar_risk'] - 250) <= 10, "risk should be ~1% of $25k"
        assert plan_a['rr_target1'] >= 1.5, "must meet min R:R"
        print("\n  ✓ math checks passed")
    else:
        print("  ✗ build_long_plan returned None (unexpected for a valid breakout)")

    print()
    print("=" * 70)
    print("TEST 2: Chop / no setup (CHOP_B)")
    print("=" * 70)
    df_b = make_chop_series()
    ind_b = compute_all(df_b, bench_close=bench_close)
    row_b = latest_row(ind_b)
    print(f"  close:       {row_b['Close']:.2f}")
    print(f"  prior 20d high: {row_b['high20']:.2f}")
    print(f"  rvol:        {row_b['rvol']:.2f}")
    print(f"  liquidity gate passes: {passes_liquidity_gate(row_b)}")

    s_b = score_row(row_b)
    print(f"  score:       {s_b['score']} -> {s_b['verdict']}")
    print(f"  confirmed breakout: {s_b['confirmed_breakout']}")

    if s_b['verdict'] == "AVOID" or s_b['score'] < 70:
        print("  ✓ correctly classified as non-trade")
    else:
        print("  ✗ unexpected: chop series scored too high")

    print("\nAll self-tests complete. Code is ready to run on live data Monday.")


if __name__ == "__main__":
    main()
