"""Trade plan builder.

Given the latest indicator row, produce:
- entry zone (long breakout)
- hard stop (below breakout / VWAP proxy / recent swing)
- target 1 (1.5R or measured move)
- target 2 (2R or prior high + ATR)
- shares sized at 1% risk
"""
from __future__ import annotations

import math
from typing import Optional

import pandas as pd

from config import RISK_PCT, MIN_RR, PREFERRED_RR


def _round_practical(x: float) -> float:
    if x >= 100:
        return round(x, 2)
    return round(x, 2)


def build_long_plan(row: pd.Series, account_size: float,
                    risk_pct: float = RISK_PCT) -> Optional[dict]:
    """Build a long breakout plan from the latest daily row.

    Returns None if no valid stop can be placed or R:R is insufficient.
    """
    close = row["Close"]
    high20 = row.get("high20")
    ema20 = row.get("ema20")
    sma50 = row.get("sma50")
    atr14 = row.get("atr14")

    if any(pd.isna(x) for x in [close, high20, ema20, atr14]) or atr14 <= 0:
        return None

    # --- Entry: breakout over prior 20-day high (or current close if already above) ---
    if close >= high20:
        entry = _round_practical(close)           # already broken out
        breakout_ref = high20
    else:
        entry = _round_practical(high20 * 1.002)  # trigger just above resistance
        breakout_ref = high20

    # --- Stop: max of (breakout_ref - 0.5*ATR, ema20 - 0.25*ATR) ---
    stop_candidates = [
        breakout_ref - 0.5 * atr14,
        ema20 - 0.25 * atr14,
    ]
    # take the HIGHER of the two (tighter = less risk), but ensure below entry
    stop = max(stop_candidates)
    stop = min(stop, entry - 0.1 * atr14)  # must be meaningfully below entry
    stop = _round_practical(stop)

    if stop >= entry:
        return None  # no valid stop

    risk_per_share = entry - stop
    if risk_per_share <= 0:
        return None

    # --- Targets ---
    target1 = _round_practical(entry + MIN_RR * risk_per_share)      # 1.5R
    target2 = _round_practical(entry + PREFERRED_RR * risk_per_share) # 2.0R

    # --- Position sizing ---
    dollar_risk = account_size * risk_pct
    shares = math.floor(dollar_risk / risk_per_share)
    if shares < 1:
        return None

    dollar_exposure = shares * entry
    # Concentration cap: don't let any single trade exceed 50% of account
    max_exposure = account_size * 0.5
    if dollar_exposure > max_exposure:
        shares = math.floor(max_exposure / entry)
        if shares < 1:
            return None
        dollar_exposure = shares * entry

    actual_risk = shares * risk_per_share
    rr1 = (target1 - entry) / risk_per_share
    rr2 = (target2 - entry) / risk_per_share

    # Use a small epsilon to avoid float precision false-negatives
    if rr1 < MIN_RR - 0.01:
        return None

    return {
        "entry": entry,
        "stop": stop,
        "target1": target1,
        "target2": target2,
        "risk_per_share": round(risk_per_share, 2),
        "shares": shares,
        "dollar_exposure": round(dollar_exposure, 2),
        "dollar_risk": round(actual_risk, 2),
        "rr_target1": round(rr1, 2),
        "rr_target2": round(rr2, 2),
        "atr14": round(atr14, 2),
        "ema20": round(ema20, 2),
        "sma50": round(sma50, 2) if pd.notna(sma50) else None,
        "prior_20d_high": round(high20, 2),
    }
