"""Daily prices from Yahoo Finance, cached as CSV."""

from pathlib import Path

import pandas as pd

CACHE = Path(__file__).resolve().parents[2] / "data" / "cache"


def load_prices(tickers, start="2014-01-01", end=None, refresh=True) -> pd.DataFrame:
    """Adjusted daily closes, one column per ticker, indexed by date (IST trading days)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / "prices.csv"
    if path.exists() and not refresh:
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        if set(tickers) <= set(df.columns):
            return df[list(tickers)]

    import yfinance as yf

    raw = yf.download(list(tickers), start=start, end=end, auto_adjust=True, progress=False, threads=True)
    close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]].rename(columns={"Close": tickers[0]})
    close = close.dropna(how="all").sort_index()
    close.index = pd.to_datetime(close.index).tz_localize(None).normalize()
    # Yahoo occasionally reports a zero or a one-day spike; drop zeros, keep the rest.
    close = close.where(close > 0)
    missing = [t for t in tickers if t not in close.columns or close[t].dropna().empty]
    if missing:
        raise RuntimeError(f"No data from Yahoo for: {', '.join(missing)}")
    close.to_csv(path)
    return close[list(tickers)]
