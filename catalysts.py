"""Catalyst enrichment: news, earnings, sentiment, SEC filings.

All sources are free and legal for personal/educational use:
- Yahoo Finance (via yfinance): news headlines, earnings dates
- Finnhub (optional, free tier): news, earnings calendar
- StockTwits public API: message counts + bullish/bearish sentiment
- SEC EDGAR: recent 8-K filings (material events)

NO X/Twitter (paid API only, ToS restrictions).
NO TradingView (no public API, ToS forbids scraping).
"""
from __future__ import annotations

import os
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import requests
import yfinance as yf


# ---------- Yahoo Finance news & earnings (free, via yfinance) ----------

def yahoo_news(ticker: str, max_items: int = 3) -> list[dict]:
    """Recent news for a ticker. Returns [{title, publisher, url, published}]."""
    try:
        yt = yf.Ticker(ticker)
        items = yt.news or []
        out = []
        for it in items[:max_items]:
            # yfinance news dict shape shifted in v0.2.40+; handle both
            content = it.get("content", it)  # new-style wraps payload in 'content'
            title = content.get("title") or it.get("title", "")
            pub = content.get("provider", {}).get("displayName") or it.get("publisher", "")
            url = (
                content.get("canonicalUrl", {}).get("url")
                or it.get("link", "")
            )
            ts = content.get("pubDate") or it.get("providerPublishTime")
            if isinstance(ts, (int, float)):
                published = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
            elif isinstance(ts, str):
                published = ts[:10]
            else:
                published = ""
            out.append({
                "title": title, "publisher": pub, "url": url, "published": published
            })
        return out
    except Exception:
        return []


def yahoo_earnings_date(ticker: str) -> Optional[str]:
    """Next earnings date as YYYY-MM-DD, or None."""
    try:
        yt = yf.Ticker(ticker)
        cal = yt.calendar
        if cal is None:
            return None
        # .calendar returns either dict or DataFrame depending on version
        if isinstance(cal, dict):
            dates = cal.get("Earnings Date") or cal.get("earnings_date")
            if dates:
                d = dates[0] if isinstance(dates, list) else dates
                return d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10]
        else:
            # DataFrame fallback
            try:
                d = cal.loc["Earnings Date"][0]
                return d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10]
            except Exception:
                return None
        return None
    except Exception:
        return None


def days_until_earnings(ticker: str) -> Optional[int]:
    """Days from today to next earnings. None if unknown."""
    d_str = yahoo_earnings_date(ticker)
    if not d_str:
        return None
    try:
        d = datetime.strptime(d_str, "%Y-%m-%d").date()
        return (d - date.today()).days
    except Exception:
        return None


# ---------- StockTwits (free, public, no key required) ----------

STOCKTWITS_URL = "https://api.stocktwits.com/api/2/streams/symbol/{symbol}.json"


def stocktwits_sentiment(ticker: str) -> Optional[dict]:
    """Pull recent messages, compute bull/bear ratio.

    Returns {messages: int, bullish: int, bearish: int, bull_pct: float} or None.
    The StockTwits public endpoint returns the 30 most recent messages.
    """
    try:
        r = requests.get(
            STOCKTWITS_URL.format(symbol=ticker),
            timeout=5,
            headers={"User-Agent": "BreakoutScreener/1.0"},
        )
        if r.status_code != 200:
            return None
        data = r.json()
        msgs = data.get("messages", [])
        if not msgs:
            return None

        bull = bear = 0
        for m in msgs:
            ent = m.get("entities", {}) or {}
            sent = (ent.get("sentiment") or {}).get("basic")
            if sent == "Bullish":
                bull += 1
            elif sent == "Bearish":
                bear += 1

        total_tagged = bull + bear
        bull_pct = (bull / total_tagged * 100) if total_tagged else None

        return {
            "messages": len(msgs),
            "bullish": bull,
            "bearish": bear,
            "bull_pct": round(bull_pct, 1) if bull_pct is not None else None,
        }
    except Exception:
        return None


# ---------- Finnhub (optional, free tier, needs key) ----------

FINNHUB_BASE = "https://finnhub.io/api/v1"


def _finnhub_key() -> Optional[str]:
    return os.environ.get("FINNHUB_API_KEY")


def finnhub_earnings_calendar(ticker: str, lookahead_days: int = 14) -> Optional[dict]:
    """Upcoming earnings from Finnhub. None if no key or not found."""
    key = _finnhub_key()
    if not key:
        return None
    try:
        from_d = date.today()
        to_d = from_d + timedelta(days=lookahead_days)
        r = requests.get(
            f"{FINNHUB_BASE}/calendar/earnings",
            params={
                "from": from_d.isoformat(),
                "to": to_d.isoformat(),
                "symbol": ticker,
                "token": key,
            },
            timeout=5,
        )
        if r.status_code != 200:
            return None
        data = r.json().get("earningsCalendar", [])
        if not data:
            return None
        e = data[0]
        return {
            "date": e.get("date"),
            "hour": e.get("hour"),          # bmo/amc
            "eps_estimate": e.get("epsEstimate"),
            "revenue_estimate": e.get("revenueEstimate"),
        }
    except Exception:
        return None


def finnhub_news(ticker: str, days_back: int = 3) -> list[dict]:
    """Recent company news from Finnhub. [] if no key or error."""
    key = _finnhub_key()
    if not key:
        return []
    try:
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
        out = []
        for it in items[:5]:
            out.append({
                "title": it.get("headline", ""),
                "publisher": it.get("source", ""),
                "url": it.get("url", ""),
                "published": datetime.fromtimestamp(
                    it.get("datetime", 0), tz=timezone.utc
                ).strftime("%Y-%m-%d") if it.get("datetime") else "",
            })
        return out
    except Exception:
        return []


# ---------- SEC EDGAR (free, public, no key) ----------

SEC_TICKER_URL = "https://www.sec.gov/cgi-bin/browse-edgar"


def sec_recent_8k(ticker: str, lookback_days: int = 7) -> list[dict]:
    """Recent 8-K filings (material events). Free from SEC EDGAR.

    Returns [{form, filed, description, url}].
    SEC requires a User-Agent header with contact info.
    """
    try:
        r = requests.get(
            SEC_TICKER_URL,
            params={
                "action": "getcompany",
                "CIK": ticker,
                "type": "8-K",
                "dateb": "",
                "owner": "include",
                "count": "10",
                "output": "atom",
            },
            headers={
                "User-Agent": "BreakoutScreener research@example.com",
                "Accept": "application/atom+xml",
            },
            timeout=8,
        )
        if r.status_code != 200:
            return []

        # simple parse — look for <entry> blocks
        import re
        from email.utils import parsedate_to_datetime

        entries = re.findall(r"<entry>(.*?)</entry>", r.text, re.DOTALL)
        out = []
        cutoff = datetime.now(tz=timezone.utc) - timedelta(days=lookback_days)

        for e in entries[:10]:
            title = re.search(r"<title>(.*?)</title>", e, re.DOTALL)
            updated = re.search(r"<updated>(.*?)</updated>", e)
            link = re.search(r'<link[^>]*href="([^"]+)"', e)
            summary = re.search(r"<summary[^>]*>(.*?)</summary>", e, re.DOTALL)

            if not (title and updated):
                continue

            try:
                filed_dt = datetime.fromisoformat(updated.group(1).replace("Z", "+00:00"))
            except Exception:
                continue

            if filed_dt < cutoff:
                continue

            out.append({
                "form": "8-K",
                "filed": filed_dt.strftime("%Y-%m-%d"),
                "description": (title.group(1) or "").strip()[:200],
                "url": link.group(1) if link else "",
            })

        return out
    except Exception:
        return []


# ---------- Combined enrichment ----------

def enrich(ticker: str, use_finnhub: bool = True) -> dict:
    """Pull all free catalyst signals for one ticker.

    Returns a dict with keys: news, earnings_date, days_to_earnings,
    sentiment, sec_8k, finnhub_earnings (if key).
    """
    out: dict = {}

    # News: prefer Finnhub if available, else Yahoo
    if use_finnhub and _finnhub_key():
        news = finnhub_news(ticker)
        if not news:
            news = yahoo_news(ticker)
    else:
        news = yahoo_news(ticker)
    out["news"] = news

    # Earnings
    fh_earn = finnhub_earnings_calendar(ticker) if use_finnhub else None
    if fh_earn:
        out["earnings_date"] = fh_earn.get("date")
        out["earnings_hour"] = fh_earn.get("hour")
        out["finnhub_earnings"] = fh_earn
    else:
        out["earnings_date"] = yahoo_earnings_date(ticker)
        out["earnings_hour"] = None

    if out.get("earnings_date"):
        try:
            d = datetime.strptime(out["earnings_date"], "%Y-%m-%d").date()
            out["days_to_earnings"] = (d - date.today()).days
        except Exception:
            out["days_to_earnings"] = None
    else:
        out["days_to_earnings"] = None

    # Sentiment (StockTwits, free)
    time.sleep(0.05)  # be polite
    out["sentiment"] = stocktwits_sentiment(ticker)

    # SEC filings
    out["sec_8k"] = sec_recent_8k(ticker)

    return out


def earnings_risk_flag(days: Optional[int]) -> str:
    """Human-readable earnings risk badge.

    - None = unknown
    - <=5 days = HOT (avoid holding into print)
    - <=14 days = caution
    - else = clear
    """
    if days is None:
        return "unknown"
    if days < 0:
        return "past"
    if days <= 5:
        return "HOT"
    if days <= 14:
        return "caution"
    return "clear"
