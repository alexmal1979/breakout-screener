"""Config: universe, risk params, indicator windows."""

# --- Risk params (user-configurable at CLI) ---
DEFAULT_ACCOUNT_SIZE = 25_000
RISK_PCT = 0.01              # 1% of equity per trade
MIN_RR = 1.5                 # minimum reward:risk
PREFERRED_RR = 2.0

# --- Indicator windows ---
EMA_FAST = 9
EMA_MID = 20
SMA_MID = 50
SMA_LONG = 200
ATR_LEN = 14
VOL_LOOKBACK = 20            # for avg volume / relative volume
HIGH_LOOKBACK = 20           # for breakout resistance (prior 20-day high)
RS_BENCHMARK = "SPY"

# --- Liquidity filters ---
MIN_PRICE = 5.0              # no penny stuff
MIN_AVG_DOLLAR_VOL = 20_000_000  # $20M/day median — tightens to liquid names
MIN_AVG_SHARE_VOL = 500_000

# --- Scoring thresholds ---
STRONG_RVOL = 1.5            # relative volume threshold for "confirming"
EXTENDED_ATR_MULT = 2.0      # >2 ATRs above 20-EMA = extended

# --- Default universe: liquid US names across sectors ---
# Keep this curated & reasonably small; yfinance batches fine up to ~100.
DEFAULT_UNIVERSE = [
    # Mega-cap tech
    "AAPL", "MSFT", "GOOGL", "AMZN", "META", "NVDA", "TSLA", "AVGO",
    # Semis
    "AMD", "MU", "QCOM", "ARM", "ASML", "LRCX", "AMAT", "TSM", "SMCI", "MRVL",
    # Software / AI
    "PLTR", "CRM", "NOW", "SNOW", "DDOG", "NET", "CRWD", "ZS", "PANW",
    # Internet / consumer
    "NFLX", "UBER", "ABNB", "SHOP", "SPOT", "DASH",
    # Fintech / brokers
    "COIN", "HOOD", "SOFI", "PYPL", "V", "MA",
    # Industrials / transports
    "CAT", "DE", "GE", "UBER", "LMT", "BA",
    # Energy
    "XOM", "CVX", "OXY", "SLB", "EOG",
    # Healthcare
    "LLY", "NVO", "UNH", "JNJ", "PFE", "MRK",
    # Consumer
    "COST", "WMT", "NKE", "SBUX", "MCD", "HD",
    # Financials
    "JPM", "GS", "MS", "BAC", "WFC",
    # Key ETFs (regime / sectors)
    "SPY", "QQQ", "IWM", "DIA", "XLK", "XLF", "XLE", "XLV", "XLI",
    "XLY", "XLP", "XLU", "SMH", "XBI", "GDX", "ITB",
]

# Dedupe just in case
DEFAULT_UNIVERSE = sorted(set(DEFAULT_UNIVERSE))
