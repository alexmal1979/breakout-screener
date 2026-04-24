# Breakout Screener

Pre-open breakout screener for liquid US equities. Uses yfinance as the
primary free data source, with an optional Finnhub fallback for live
quotes / news if you set `FINNHUB_API_KEY` as an env var.

## What it does

1. Pulls daily bars for a universe of tickers (default: a curated liquid list).
2. Computes indicators: 9 EMA, 20 EMA, 50 SMA, 200 SMA, ATR(14), 20-day high,
   average volume, relative volume, relative strength vs SPY.
3. Scores each name on breakout quality (resistance proximity, volume,
   relative strength, ATR expansion, trend alignment).
4. Outputs a ranked table (CSV + console) with entry / stop / target
   suggestions and your position size at 1% risk.

## Install

```bash
pip install -r requirements.txt
```

## Run

```bash
# basic scan, uses the default universe
python screener.py

# custom universe
python screener.py --tickers NVDA AMD META NFLX COIN HOOD

# custom account size (defaults to 25000)
python screener.py --account 35000

# output CSV
python screener.py --out watchlist.csv
```

## Environment variables

```bash
export FINNHUB_API_KEY=your_key_here   # optional, never printed
```

## Files

- `config.py` — universe, risk params, indicator settings
- `data.py` — data fetch (yfinance + optional Finnhub)
- `indicators.py` — TA calculations
- `scoring.py` — breakout score
- `screener.py` — main entrypoint
- `trade_plan.py` — entry/stop/target/shares builder

## Disclaimer

Educational only. Does not guarantee profits. Always confirm setups
with live premarket data and your own judgment.
