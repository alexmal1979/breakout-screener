"""Breakout scoring.

Produces a 0-100 score and a classification: trade / watch / avoid.

Signals weighted:
- Trend alignment  (price above 20/50/200 MAs)        20 pts
- Proximity to 20d high (resistance)                  20 pts
- Volume expansion (rvol)                             20 pts
- Relative strength vs SPY                            15 pts
- ATR expansion / room to move                        10 pts
- Not extended (within 2 ATR of 20-EMA)               10 pts
- Liquidity (avg dollar vol)                           5 pts
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import (
    MIN_AVG_DOLLAR_VOL, MIN_AVG_SHARE_VOL, MIN_PRICE,
    STRONG_RVOL, EXTENDED_ATR_MULT,
)


def _score_trend(row: pd.Series) -> float:
    """Price above 9/20/50/200 = progressively bullish. Max 20 pts."""
    close = row["Close"]
    pts = 0.0
    for level, weight in [("ema9", 4), ("ema20", 5), ("sma50", 5), ("sma200", 6)]:
        v = row.get(level)
        if pd.notna(v) and close >= v:
            pts += weight
    return pts


def _score_resistance(row: pd.Series) -> float:
    """Closer to / above 20-day high = higher score. Max 20 pts."""
    close = row["Close"]
    high20 = row.get("high20")
    if pd.isna(high20) or high20 <= 0:
        return 0.0
    dist_pct = (close - high20) / high20  # positive = above, negative = below
    if dist_pct >= 0:
        # already broken out; don't reward extension beyond 3%
        return 20.0 if dist_pct <= 0.03 else 15.0
    # below high: reward proximity (within 2% = 15, within 5% = 8)
    dist_pct = abs(dist_pct)
    if dist_pct <= 0.01:
        return 18.0
    if dist_pct <= 0.02:
        return 15.0
    if dist_pct <= 0.05:
        return 8.0
    return 0.0


def _score_volume(row: pd.Series) -> float:
    """rvol 1.5x+ confirms; 2x+ excellent. Max 20 pts."""
    rvol = row.get("rvol")
    if pd.isna(rvol):
        return 0.0
    if rvol >= 2.5:
        return 20.0
    if rvol >= STRONG_RVOL:
        return 15.0
    if rvol >= 1.2:
        return 8.0
    if rvol >= 1.0:
        return 4.0
    return 0.0


def _score_rs(row: pd.Series) -> float:
    """20-day outperformance vs SPY. Max 15 pts."""
    rs = row.get("rs20")
    if pd.isna(rs):
        return 0.0
    # rs is pct change of ratio; >0 means beating SPY
    if rs >= 0.05:
        return 15.0
    if rs >= 0.02:
        return 10.0
    if rs > 0:
        return 5.0
    return 0.0


def _score_atr(row: pd.Series) -> float:
    """Healthy ATR as % of price = room to move. Max 10 pts."""
    atr14 = row.get("atr14")
    close = row["Close"]
    if pd.isna(atr14) or close <= 0:
        return 0.0
    atr_pct = atr14 / close
    # sweet spot 1.5%–4%. Too low = no move, too high = chop.
    if 0.015 <= atr_pct <= 0.04:
        return 10.0
    if 0.01 <= atr_pct <= 0.06:
        return 6.0
    return 2.0


def _score_not_extended(row: pd.Series) -> float:
    """Price within 2 ATR of 20-EMA = not extended. Max 10 pts."""
    close = row["Close"]
    ema20 = row.get("ema20")
    atr14 = row.get("atr14")
    if pd.isna(ema20) or pd.isna(atr14) or atr14 == 0:
        return 0.0
    atrs_above = (close - ema20) / atr14
    if atrs_above <= 1.0:
        return 10.0
    if atrs_above <= EXTENDED_ATR_MULT:
        return 6.0
    if atrs_above <= 3.0:
        return 2.0
    return 0.0  # parabolic / chase territory


def _score_liquidity(row: pd.Series) -> float:
    """Avg $ volume above threshold. Max 5 pts."""
    dv = row.get("avg_dv20")
    if pd.isna(dv):
        return 0.0
    if dv >= 200_000_000:
        return 5.0
    if dv >= 50_000_000:
        return 3.0
    if dv >= MIN_AVG_DOLLAR_VOL:
        return 1.0
    return 0.0


def passes_liquidity_gate(row: pd.Series) -> bool:
    close = row.get("Close", 0)
    dv = row.get("avg_dv20", 0)
    vol = row.get("avg_vol20", 0)
    if pd.isna(close) or close < MIN_PRICE:
        return False
    if pd.isna(dv) or dv < MIN_AVG_DOLLAR_VOL:
        return False
    if pd.isna(vol) or vol < MIN_AVG_SHARE_VOL:
        return False
    return True


def score_row(row: pd.Series) -> dict:
    """Return score breakdown + total + classification."""
    trend = _score_trend(row)
    resistance = _score_resistance(row)
    volume = _score_volume(row)
    rs = _score_rs(row)
    atr_s = _score_atr(row)
    extension = _score_not_extended(row)
    liq = _score_liquidity(row)

    total = trend + resistance + volume + rs + atr_s + extension + liq

    # Classification
    if total >= 70:
        verdict = "TRADE"
    elif total >= 50:
        verdict = "WATCH"
    else:
        verdict = "AVOID"

    # Tag: breakout confirmed requires BOTH price above 20d high AND rvol>=1.5
    confirmed = (
        row["Close"] >= row.get("high20", np.inf)
        and row.get("rvol", 0) >= STRONG_RVOL
    )

    # Tag: extended / chase warning
    ema20 = row.get("ema20", row["Close"])
    atr14 = row.get("atr14", 1)
    atrs_above_ema = (row["Close"] - ema20) / atr14 if atr14 else 0
    extended = atrs_above_ema > EXTENDED_ATR_MULT

    return {
        "score": round(total, 1),
        "verdict": verdict,
        "confirmed_breakout": bool(confirmed),
        "extended": bool(extended),
        "breakdown": {
            "trend": trend,
            "resistance": resistance,
            "volume": volume,
            "rs": rs,
            "atr": atr_s,
            "extension": extension,
            "liquidity": liq,
        },
    }
