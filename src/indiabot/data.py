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

    import time

    import yfinance as yf

    def fetch(ts):
        raw = yf.download(list(ts), start=start, end=end, auto_adjust=True, progress=False, threads=False)
        if raw is None or raw.empty:
            return pd.DataFrame()
        if isinstance(raw.columns, pd.MultiIndex):
            return raw["Close"]
        return raw[["Close"]].rename(columns={"Close": ts[0]})

    close = fetch(tickers)
    # Yahoo sometimes drops a ticker from a batch (rate limits); retry those one at a time.
    for attempt in range(4):
        missing = [t for t in tickers if t not in close.columns or close[t].dropna().empty]
        if not missing:
            break
        time.sleep(5 * (attempt + 1))
        for t in missing:
            one = fetch([t])
            if not one.empty and t in one.columns:
                close = close.drop(columns=[t], errors="ignore").join(one[[t]], how="outer")
    close = close.dropna(how="all").sort_index()
    close.index = pd.to_datetime(close.index).tz_localize(None).normalize()
    # Yahoo occasionally reports a zero or a one-day spike; drop both.
    close = close.where(close > 0)
    close = remove_spikes(close)
    missing = [t for t in tickers if t not in close.columns or close[t].dropna().empty]
    if missing:
        raise RuntimeError(f"No data from Yahoo for: {', '.join(missing)}")
    close.to_csv(path)
    return close[list(tickers)]


def remove_spikes(close: pd.DataFrame, threshold=0.25) -> pd.DataFrame:
    """Blank out one-day bad prints: a move of more than `threshold` that fully reverses the next day.

    Yahoo has these around splits (NIFTYBEES on 2019-12-19, for example). Real moves don't reverse
    by the same amount the next day, so they are kept.
    """
    out = close.copy()
    for t in out.columns:
        s = out[t].dropna()
        r = s.pct_change()
        back = s.shift(-1) / s.shift(1) - 1   # tomorrow vs yesterday
        bad = (r.abs() > threshold) & (back.abs() < threshold / 5)
        out.loc[bad[bad].index, t] = float("nan")
    return out.ffill(limit=3)
