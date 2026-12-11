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


def remove_spikes(close: pd.DataFrame, threshold=0.25, max_days=3) -> pd.DataFrame:
    """Blank out short runs of bad prints: a jump of more than `threshold` after which the price
    returns to within threshold/5 of the last good close within `max_days` days.

    Yahoo has these around splits (NIFTYBEES in Dec 2019, for example). Real moves don't snap
    back to the old price within a few days, so they are kept.
    """
    out = close.copy()
    for t in out.columns:
        s = out[t].dropna()
        v = s.to_numpy(dtype=float, copy=True)
        bad = []
        i = 1
        while i < len(v):
            prev = v[i - 1]
            if abs(v[i] / prev - 1) > threshold:
                for k in range(1, max_days + 1):
                    j = i + k
                    if j < len(v) and abs(v[j] / prev - 1) < threshold / 5:
                        bad.extend(range(i, j))
                        v[i:j] = prev
                        i = j
                        break
            i += 1
        if bad:
            out.loc[s.index[bad], t] = float("nan")
    return out.ffill(limit=max_days)
