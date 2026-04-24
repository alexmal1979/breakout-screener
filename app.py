"""Breakout Screener — Streamlit web app with catalyst enrichment.

Run locally:
    streamlit run app.py
"""
from __future__ import annotations

import io
import os
from datetime import datetime

import pandas as pd
import streamlit as st

from config import DEFAULT_UNIVERSE, RS_BENCHMARK
from data import fetch_daily_bars
from indicators import compute_all, latest_row
from scoring import score_row, passes_liquidity_gate
from trade_plan import build_long_plan
from catalysts import enrich, earnings_risk_flag


# ---------- Page setup ----------

st.set_page_config(
    page_title="Breakout Screener",
    page_icon="📈",
    layout="wide",
)

st.title("📈 Breakout Screener")
st.caption(
    "Scan liquid US stocks for breakout setups with catalyst awareness. "
    "**Educational only — not financial advice.**"
)


# ---------- Sidebar ----------

with st.sidebar:
    st.header("Settings")

    account = st.number_input(
        "Account size ($)",
        min_value=1_000,
        max_value=10_000_000,
        value=25_000,
        step=1_000,
        help="Used to calculate position size at 1% risk per trade.",
    )

    min_score = st.slider(
        "Minimum score",
        min_value=0,
        max_value=100,
        value=50,
        step=5,
        help="Only show setups scoring above this threshold.",
    )

    universe_choice = st.radio(
        "Universe",
        options=["Default (~70 liquid names)", "Custom list"],
        index=0,
    )

    if universe_choice == "Custom list":
        custom_tickers = st.text_area(
            "Enter tickers (space or comma separated)",
            value="NVDA AMD META NFLX COIN HOOD SMCI PLTR",
        )
        tickers = [
            t.strip().upper()
            for t in custom_tickers.replace(",", " ").split()
            if t.strip()
        ]
    else:
        tickers = DEFAULT_UNIVERSE

    st.caption(f"Scanning {len(tickers)} tickers")

    enable_catalysts = st.checkbox(
        "Enrich with catalysts (slower)",
        value=True,
        help="Fetches news, earnings dates, social sentiment, and SEC filings for top results.",
    )

    catalyst_depth = st.slider(
        "How many top names to enrich",
        min_value=3,
        max_value=20,
        value=10,
        disabled=not enable_catalysts,
    )

    run_button = st.button("🔍 Run Scan", type="primary", use_container_width=True)

    st.divider()
    st.caption(
        "**Risk rules:** 1% risk per trade · hard stop before entry · "
        "min 1.5:1 R:R · avoid names with earnings ≤ 5 days."
    )

    st.caption(
        "**Data sources:** Yahoo Finance (EOD prices, news), "
        "StockTwits (sentiment), SEC EDGAR (filings), "
        "Finnhub (optional, if key set)."
    )


# ---------- Caching ----------

@st.cache_data(ttl=3600, show_spinner=False)
def cached_fetch(tickers_tuple):
    return fetch_daily_bars(list(tickers_tuple), period="1y")


@st.cache_data(ttl=900, show_spinner=False)  # 15 min cache for catalysts
def cached_enrich(ticker, use_finnhub):
    return enrich(ticker, use_finnhub=use_finnhub)


# ---------- Scan ----------

def run_scan(tickers, account, min_score):
    fetch_list = list(set(tickers + [RS_BENCHMARK]))
    bars = cached_fetch(tuple(sorted(fetch_list)))
    bench_close = bars[RS_BENCHMARK]["Close"] if RS_BENCHMARK in bars else None

    rows = []
    for ticker in tickers:
        if ticker not in bars:
            continue
        ind = compute_all(bars[ticker], bench_close=bench_close)
        row = latest_row(ind)
        if not passes_liquidity_gate(row):
            continue

        score = score_row(row)
        plan = build_long_plan(row, account_size=account)

        rec = {
            "ticker": ticker,
            "verdict": score["verdict"],
            "score": score["score"],
            "close": round(row["Close"], 2),
            "20d_high": round(row["high20"], 2) if pd.notna(row.get("high20")) else None,
            "rvol": round(row["rvol"], 2) if pd.notna(row.get("rvol")) else None,
            "rs_%": round(row["rs20"] * 100, 2) if pd.notna(row.get("rs20")) else None,
            "atr_%": round(row["atr14"] / row["Close"] * 100, 2) if pd.notna(row.get("atr14")) else None,
            "confirmed": score["confirmed_breakout"],
            "extended": score["extended"],
        }

        if plan:
            rec.update({
                "entry": plan["entry"],
                "stop": plan["stop"],
                "target1": plan["target1"],
                "target2": plan["target2"],
                "shares": plan["shares"],
                "$risk": plan["dollar_risk"],
                "rr_t1": plan["rr_target1"],
            })
        else:
            rec.update({k: None for k in
                ["entry", "stop", "target1", "target2", "shares", "$risk", "rr_t1"]})

        rows.append(rec)

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows).sort_values("score", ascending=False).reset_index(drop=True)
    return df[df["score"] >= min_score].reset_index(drop=True)


def enrich_top(df, depth):
    """Call catalyst APIs for the top `depth` names."""
    use_fh = bool(os.environ.get("FINNHUB_API_KEY"))
    enriched = {}
    progress = st.progress(0.0, text="Fetching catalysts...")
    top = df.head(depth)
    for i, t in enumerate(top["ticker"].tolist()):
        try:
            enriched[t] = cached_enrich(t, use_fh)
        except Exception:
            enriched[t] = {}
        progress.progress((i + 1) / len(top), text=f"Fetched {t} ({i+1}/{len(top)})")
    progress.empty()
    return enriched


# ---------- Render ----------

if run_button:
    with st.spinner(f"Fetching price data for {len(tickers)} tickers..."):
        try:
            df = run_scan(tickers, account, min_score)
        except Exception as e:
            st.error(f"Scan failed: {e}")
            st.stop()

    if df.empty:
        st.warning("No setups passed the filters. Try lowering minimum score or adjusting universe.")
    else:
        enriched = {}
        if enable_catalysts:
            enriched = enrich_top(df, catalyst_depth)

            df["earnings"] = df["ticker"].map(
                lambda t: enriched.get(t, {}).get("earnings_date") or "—"
            )
            df["earn_risk"] = df["ticker"].map(
                lambda t: earnings_risk_flag(
                    enriched.get(t, {}).get("days_to_earnings")
                )
            )
            df["bull_%"] = df["ticker"].map(
                lambda t: (enriched.get(t, {}).get("sentiment") or {}).get("bull_pct") or "—"
            )
            df["8-K(7d)"] = df["ticker"].map(
                lambda t: len(enriched.get(t, {}).get("sec_8k", []))
            )

        # Summary tiles
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Candidates", len(df))
        c2.metric("TRADE-tier", int((df["verdict"] == "TRADE").sum()))
        c3.metric("Confirmed breakouts", int(df["confirmed"].sum()))
        c4.metric("Risk per trade", f"${account * 0.01:,.0f}")

        if enable_catalysts:
            hot = int((df["earn_risk"] == "HOT").sum()) if "earn_risk" in df.columns else 0
            if hot:
                st.warning(f"⚠️ {hot} ticker(s) report earnings within 5 days — avoid holding into print.")

        st.divider()

        def color_verdict(val):
            return {
                "TRADE": "background-color: #1a4d2e; color: white",
                "WATCH": "background-color: #7a5901; color: white",
            }.get(val, "background-color: #4a1a1a; color: white")

        def color_earn(val):
            return {
                "HOT": "background-color: #8b0000; color: white",
                "caution": "background-color: #7a5901; color: white",
                "clear": "background-color: #1a4d2e; color: white",
            }.get(val, "")

        style = df.style.map(color_verdict, subset=["verdict"])
        if "earn_risk" in df.columns:
            style = style.map(color_earn, subset=["earn_risk"])

        st.subheader(f"Results — {len(df)} candidates")
        st.dataframe(style, use_container_width=True, height=520)

        buf = io.StringIO()
        df.to_csv(buf, index=False)
        st.download_button(
            "⬇️ Download CSV",
            data=buf.getvalue(),
            file_name=f"watchlist_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            mime="text/csv",
        )

        st.divider()
        st.subheader("Top 3 trade ideas")

        top3 = df[df["entry"].notna()].head(3)
        if top3.empty:
            st.info("No ideas with a valid trade plan in the current results.")
        else:
            for _, r in top3.iterrows():
                earn_badge = ""
                if enable_catalysts and r.get("earn_risk") == "HOT":
                    earn_badge = " 🚨 EARNINGS ≤5d"
                elif enable_catalysts and r.get("earn_risk") == "caution":
                    earn_badge = " ⚠️ earnings ≤14d"

                with st.expander(
                    f"**{r['ticker']}** — score {r['score']} — {r['verdict']}{earn_badge}",
                    expanded=True,
                ):
                    cols = st.columns(4)
                    cols[0].metric("Entry", f"${r['entry']}")
                    cols[1].metric("Stop", f"${r['stop']}")
                    cols[2].metric("Target 1", f"${r['target1']}", f"{r['rr_t1']}R")
                    cols[3].metric("Shares", int(r["shares"]))

                    cols = st.columns(4)
                    cols[0].metric("Close", f"${r['close']}")
                    cols[1].metric("20d high", f"${r['20d_high']}")
                    cols[2].metric("RVol", f"{r['rvol']}x")
                    cols[3].metric("$ risk", f"${r['$risk']}")

                    if r["confirmed"]:
                        st.success("✅ Confirmed breakout (above 20d high + rvol ≥ 1.5)")
                    if r["extended"]:
                        st.warning("⚠️ Extended (>2 ATR above 20 EMA — chase risk)")

                    if enable_catalysts:
                        info = enriched.get(r["ticker"], {})

                        cat_cols = st.columns(3)
                        with cat_cols[0]:
                            st.markdown("**📅 Earnings**")
                            if info.get("earnings_date"):
                                hour = info.get("earnings_hour") or ""
                                st.write(f"{info['earnings_date']} {hour}")
                                days = info.get("days_to_earnings")
                                if days is not None:
                                    st.caption(f"{days} days away")
                            else:
                                st.write("—")

                        with cat_cols[1]:
                            st.markdown("**💬 Sentiment (StockTwits)**")
                            sent = info.get("sentiment") or {}
                            if sent.get("bull_pct") is not None:
                                st.write(f"{sent['bull_pct']}% bullish")
                                st.caption(
                                    f"{sent['bullish']}🐂 / {sent['bearish']}🐻 "
                                    f"of {sent['messages']} msgs"
                                )
                            else:
                                st.write("—")

                        with cat_cols[2]:
                            st.markdown("**📄 SEC 8-K (7d)**")
                            filings = info.get("sec_8k") or []
                            if filings:
                                st.write(f"{len(filings)} filing(s)")
                                for f in filings[:2]:
                                    st.caption(f"{f['filed']}: {f['description'][:80]}")
                            else:
                                st.write("None")

                        news = info.get("news") or []
                        if news:
                            st.markdown("**📰 Recent news**")
                            for n in news[:3]:
                                if n.get("url"):
                                    st.markdown(
                                        f"- [{n['title']}]({n['url']}) "
                                        f"*{n.get('publisher','')} · {n.get('published','')}*"
                                    )
                                else:
                                    st.write(f"- {n['title']}")

else:
    st.info("👈 Set your preferences in the sidebar and click **Run Scan**.")

    with st.expander("What this tool does"):
        st.markdown("""
This tool scans liquid US stocks daily and ranks them on technical breakout quality.
For top-scoring names it pulls **catalyst context** from free public sources:

- **Earnings dates** — flags anything reporting within 5 days (avoid holding into print)
- **News headlines** — recent items from Yahoo Finance (or Finnhub if configured)
- **Social sentiment** — bullish vs bearish message ratio from StockTwits
- **SEC 8-K filings** — material event filings in the last 7 days (catalyst flag)

**What is NOT included (and why):**
- **X (Twitter)** — X's API has no free tier as of Feb 2026; reads cost money per call
- **TradingView** — no public API for redistribution; scraping violates their ToS
- **Intraday VWAP / premarket data** — requires a paid real-time feed

All data is used for personal/educational research.
        """)

    with st.expander("⚠️ Disclaimer"):
        st.markdown("""
**This tool is for educational purposes only.** Not financial advice.
Past performance does not predict future results. All trades carry risk of loss.
Always do your own research and consult a licensed financial adviser.
        """)
