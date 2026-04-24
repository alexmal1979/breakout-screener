"""Breakout screener — main entrypoint.

Usage:
    python screener.py                          # default universe, $25k account
    python screener.py --account 35000
    python screener.py --tickers NVDA AMD META
    python screener.py --out watchlist.csv
    python screener.py --min-score 60
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime

import pandas as pd

from config import DEFAULT_UNIVERSE, DEFAULT_ACCOUNT_SIZE, RS_BENCHMARK
from data import fetch_daily_bars, enrich_with_finnhub
from indicators import compute_all, latest_row
from scoring import score_row, passes_liquidity_gate
from trade_plan import build_long_plan


def parse_args():
    p = argparse.ArgumentParser(description="Breakout screener")
    p.add_argument("--tickers", nargs="+", default=None,
                   help="Override universe. Space-separated list of symbols.")
    p.add_argument("--account", type=float, default=DEFAULT_ACCOUNT_SIZE,
                   help=f"Account size for sizing (default: {DEFAULT_ACCOUNT_SIZE})")
    p.add_argument("--min-score", type=float, default=50.0,
                   help="Minimum total score to include in output (default: 50)")
    p.add_argument("--out", type=str, default=None,
                   help="Write full results to CSV at this path")
    p.add_argument("--top", type=int, default=20,
                   help="Print top N rows to console (default: 20)")
    p.add_argument("--no-finnhub", action="store_true",
                   help="Skip Finnhub enrichment even if key set")
    return p.parse_args()


def run(universe: list[str], account: float, min_score: float,
        use_finnhub: bool = True) -> pd.DataFrame:

    print(f"[{datetime.now().strftime('%H:%M:%S')}] "
          f"Fetching daily bars for {len(universe)} tickers...")

    # Make sure benchmark is included for RS calc
    fetch_list = list(set(universe + [RS_BENCHMARK]))
    bars = fetch_daily_bars(fetch_list, period="1y")

    if RS_BENCHMARK not in bars:
        print(f"WARNING: benchmark {RS_BENCHMARK} not available — RS will be NaN")
        bench_close = None
    else:
        bench_close = bars[RS_BENCHMARK]["Close"]

    rows = []
    skipped_liquidity = 0
    skipped_nodata = 0

    for ticker in universe:
        if ticker not in bars:
            skipped_nodata += 1
            continue

        df = bars[ticker]
        ind = compute_all(df, bench_close=bench_close)
        row = latest_row(ind)

        if not passes_liquidity_gate(row):
            skipped_liquidity += 1
            continue

        score = score_row(row)
        plan = build_long_plan(row, account_size=account)

        result = {
            "ticker": ticker,
            "date": row.name.strftime("%Y-%m-%d") if hasattr(row.name, "strftime") else str(row.name),
            "close": round(row["Close"], 2),
            "high20": round(row["high20"], 2) if pd.notna(row.get("high20")) else None,
            "rvol": round(row["rvol"], 2) if pd.notna(row.get("rvol")) else None,
            "rs20_pct": round(row["rs20"] * 100, 2) if pd.notna(row.get("rs20")) else None,
            "atr14": round(row["atr14"], 2) if pd.notna(row.get("atr14")) else None,
            "atr_pct": round(row["atr14"] / row["Close"] * 100, 2) if pd.notna(row.get("atr14")) else None,
            "above_sma50": bool(row["Close"] >= row.get("sma50", 0)) if pd.notna(row.get("sma50")) else None,
            "above_sma200": bool(row["Close"] >= row.get("sma200", 0)) if pd.notna(row.get("sma200")) else None,
            "avg_dollar_vol_M": round(row["avg_dv20"] / 1_000_000, 1) if pd.notna(row.get("avg_dv20")) else None,
            "score": score["score"],
            "verdict": score["verdict"],
            "confirmed_breakout": score["confirmed_breakout"],
            "extended": score["extended"],
        }

        if plan:
            result.update({
                "entry": plan["entry"],
                "stop": plan["stop"],
                "target1": plan["target1"],
                "target2": plan["target2"],
                "shares": plan["shares"],
                "dollar_risk": plan["dollar_risk"],
                "dollar_exposure": plan["dollar_exposure"],
                "rr_t1": plan["rr_target1"],
                "rr_t2": plan["rr_target2"],
            })
        else:
            result.update({
                "entry": None, "stop": None, "target1": None, "target2": None,
                "shares": None, "dollar_risk": None, "dollar_exposure": None,
                "rr_t1": None, "rr_t2": None,
            })

        rows.append(result)

    print(f"  scored: {len(rows)}  |  skipped (no data): {skipped_nodata}  "
          f"|  skipped (illiquid): {skipped_liquidity}")

    if not rows:
        return pd.DataFrame()

    df_out = pd.DataFrame(rows)
    df_out = df_out.sort_values("score", ascending=False).reset_index(drop=True)
    df_out = df_out[df_out["score"] >= min_score].reset_index(drop=True)

    # Optional: enrich top ideas with Finnhub news if key present
    if use_finnhub:
        top_names = df_out.head(10)["ticker"].tolist()
        news_map = {}
        for t in top_names:
            enr = enrich_with_finnhub(t)
            if enr and enr.get("news"):
                headlines = [n["headline"] for n in enr["news"][:2]]
                news_map[t] = " | ".join(headlines)
        if news_map:
            df_out["news"] = df_out["ticker"].map(news_map).fillna("")

    return df_out


def print_table(df: pd.DataFrame, top: int):
    if df.empty:
        print("\nNo candidates passed filters.")
        return

    display_cols = [
        "ticker", "verdict", "score", "close", "high20",
        "rvol", "rs20_pct", "atr_pct",
        "entry", "stop", "target1", "target2",
        "shares", "dollar_risk", "rr_t1",
        "confirmed_breakout", "extended",
    ]
    display_cols = [c for c in display_cols if c in df.columns]

    head = df.head(top)[display_cols]

    try:
        from tabulate import tabulate
        print("\n" + tabulate(head, headers="keys", tablefmt="github", showindex=False))
    except ImportError:
        print("\n" + head.to_string(index=False))

    if "news" in df.columns:
        print("\n--- Recent news (top 10) ---")
        for _, r in df.head(10).iterrows():
            if r.get("news"):
                print(f"  {r['ticker']}: {r['news'][:180]}")


def main():
    args = parse_args()
    universe = args.tickers if args.tickers else DEFAULT_UNIVERSE

    print(f"Breakout Screener  |  account: ${args.account:,.0f}  "
          f"|  risk/trade: 1% = ${args.account * 0.01:,.0f}")
    print(f"Universe: {len(universe)} tickers  |  benchmark: {RS_BENCHMARK}")

    import os
    if os.environ.get("FINNHUB_API_KEY") and not args.no_finnhub:
        print("Finnhub: key detected, news enrichment enabled")
    else:
        print("Finnhub: not configured (yfinance only)")

    df = run(
        universe=universe,
        account=args.account,
        min_score=args.min_score,
        use_finnhub=not args.no_finnhub,
    )

    print_table(df, top=args.top)

    if args.out:
        df.to_csv(args.out, index=False)
        print(f"\nWrote {len(df)} rows to {args.out}")

    # Summary notes
    if not df.empty:
        confirmed = df[df["confirmed_breakout"] == True]
        trade_candidates = df[df["verdict"] == "TRADE"]
        print(f"\nSummary: {len(df)} scored >= min | "
              f"{len(trade_candidates)} TRADE-tier | "
              f"{len(confirmed)} confirmed breakouts (rvol>=1.5 + above 20d high)")

    print("\n--- Reminders ---")
    print("  - This is EOD daily data. Confirm live premarket volume and catalyst Monday.")
    print("  - Breakout = price clears resistance AND volume confirms. Until rvol expands, it's a WATCH.")
    print("  - Check earnings calendar before entering any name — avoid holding into print.")
    print("  - No trade fires without a hard stop placed before entry.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(1)
