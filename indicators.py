"""Technical indicators — hand-rolled to avoid pandas-ta version issues.

Each function takes a price DataFrame (Open/High/Low/Close/Volume) and
returns either a Series or a DataFrame of computed values.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import (
    EMA_FAST, EMA_MID, SMA_MID, SMA_LONG,
    ATR_LEN, VOL_LOOKBACK, HIGH_LOOKBACK,
)


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def sma(series: pd.Series, length: int) -> pd.Series:
    return series.rolling(length).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["Close"].shift(1)
    tr = pd.concat(
        [
            (df["High"] - df["Low"]).abs(),
            (df["High"] - prev_close).abs(),
            (df["Low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr


def atr(df: pd.DataFrame, length: int = ATR_LEN) -> pd.Series:
    return true_range(df).rolling(length).mean()


def rolling_high(df: pd.DataFrame, length: int = HIGH_LOOKBACK) -> pd.Series:
    """Highest high over prior N days (excludes today to define resistance)."""
    return df["High"].shift(1).rolling(length).max()


def avg_volume(df: pd.DataFrame, length: int = VOL_LOOKBACK) -> pd.Series:
    return df["Volume"].rolling(length).mean()


def avg_dollar_volume(df: pd.DataFrame, length: int = VOL_LOOKBACK) -> pd.Series:
    return (df["Close"] * df["Volume"]).rolling(length).mean()


def relative_strength(stock_close: pd.Series, bench_close: pd.Series,
                      length: int = 20) -> pd.Series:
    """RS line = stock / benchmark, normalized.

    Positive slope over `length` days => outperforming the benchmark.
    Returns the pct change of the ratio over the window.
    """
    # align indices
    df = pd.concat(
        [stock_close.rename("s"), bench_close.rename("b")], axis=1
    ).dropna()
    ratio = df["s"] / df["b"]
    return ratio.pct_change(length)


def compute_all(df: pd.DataFrame, bench_close: pd.Series | None = None) -> pd.DataFrame:
    """Return a DataFrame of the latest indicator values joined to `df`."""
    out = df.copy()
    out["ema9"] = ema(df["Close"], EMA_FAST)
    out["ema20"] = ema(df["Close"], EMA_MID)
    out["sma50"] = sma(df["Close"], SMA_MID)
    out["sma200"] = sma(df["Close"], SMA_LONG)
    out["atr14"] = atr(df)
    out["high20"] = rolling_high(df)
    out["avg_vol20"] = avg_volume(df)
    out["avg_dv20"] = avg_dollar_volume(df)
    out["rvol"] = df["Volume"] / out["avg_vol20"]

    if bench_close is not None:
        rs = relative_strength(df["Close"], bench_close, length=20)
        out["rs20"] = rs.reindex(out.index)
    else:
        out["rs20"] = np.nan

    return out


def latest_row(df: pd.DataFrame) -> pd.Series:
    """Return last non-NaN row as a Series."""
    return df.iloc[-1]
