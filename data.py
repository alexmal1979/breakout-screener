"""Data fetch layer.

Primary: yfinance (free, no key required).
Optional: Finnhub (set FINNHUB_API_KEY env var) for live quotes / news.
"""
from __future__ import annotations

import os
import time
from typing import Optional

import pandas as pd
import requests
import yfinance as yf


# ---------- yfinance ----------

def fetch_daily_bars(tickers: list[str], period: str = "1y") -> dict[str, pd.DataFrame]:
    """Batch-download daily OHLCV for a list of tickers.

    Returns dict of ticker -> DataFrame with columns:
    Open, High, Low, Close, Volume (index = Date).
    Missing/failed tickers are skipped.
    """
    if not tickers:
        return {}

    # yfinance batch download is faster than per-ticker
    raw = yf.download(
        tickers=" ".join(tickers),
        period=period,
        interval="1d",
        group_by="ticker",
        auto_adjust=True,
        threads=True,
        progress=False,
    )

    out: dict[str, pd.DataFrame] = {}

    if len(tickers) == 1:
        # yfinance returns a flat DF for a single ticker
        df = raw.dropna().copy()
        if not df.empty:
            out[tickers[0]] = df
        return out

    for t in tickers:
        try:
            df = raw[t].dropna().copy()
            if not df.empty and len(df) >= 50:  # need enough history
                out[t] = df
        except Exception:
            # ticker missing from batch result
            continue

    return out


# ---------- Finnhub (optional) ----------

FINNHUB_BASE = "https://finnhub.io/api/v1"


def _finnhub_key() -> Optional[str]:
    """Read key from env. Never print or return it from anywhere user-facing."""
    return os.environ.get("FINNHUB_API_KEY")


def finnhub_quote(ticker: str) -> Optional[dict]:
    """Get a near-real-time quote. Returns None if no key or on failure."""
    key = _finnhub_key()
    if not key:
        return None
    try:
        r = requests.get(
            f"{FINNHUB_BASE}/quote",
            params={"symbol": ticker, "token": key},
            timeout=5,
        )
        if r.status_code != 200:
            return None
        data = r.json()
        # Finnhub returns: c=current, h=high, l=low, o=open, pc=prev close, t=ts
        return {
            "price": data.get("c"),
            "day_high": data.get("h"),
            "day_low": data.get("l"),
            "open": data.get("o"),
            "prev_close": data.get("pc"),
        }
    except Exception:
        return None


def finnhub_news(ticker: str, days_back: int = 2) -> list[dict]:
    """Company-specific news. Returns [] if no key or on failure."""
    key = _finnhub_key()
    if not key:
        return []
    try:
        from datetime import date, timedelta
        to_d = date.today()
        from_d = to_d - timedelta(days=days_back)
        r = requests.get(
            f"{FINNHUB_BASE}/company-news",
            params={
                "symbol": ticker,
                "from": from_d.isoformat(),
                "to": to_d.isoformat(),
                "token": key,
            },
            timeout=5,
        )
        if r.status_code != 200:
            return []
        items = r.json() or []
        # keep headline + url only; strip to a few items
        return [
            {"headline": it.get("headline", ""), "url": it.get("url", "")}
            for it in items[:5]
        ]
    except Exception:
        return []


def enrich_with_finnhub(ticker: str) -> dict:
    """Return {quote, news} enrichment. Empty dict if key missing."""
    if not _finnhub_key():
        return {}
    # be polite to the free tier: 60 req/min
    time.sleep(0.05)
    return {
        "quote": finnhub_quote(ticker),
        "news": finnhub_news(ticker),
    }
