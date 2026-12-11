"""Config loading and helpers shared by the backtest and the paper bot."""

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from .strategy import CASH

ROOT = Path(__file__).resolve().parents[2]
CASH_START_PRICE = 1000.0  # LIQUIDBEES trades near ₹1,000


def load_config(path=None) -> dict:
    with open(path or ROOT / "config.yaml") as f:
        return yaml.safe_load(f)


def kinds(cfg) -> dict:
    k = {t: v.get("kind", "equity") for t, v in cfg["universe"].items()}
    k[CASH] = "liquid"
    return k


def with_cash(prices: pd.DataFrame, annual_yield: float, base=None) -> pd.DataFrame:
    """Add a synthetic liquid-fund price, ₹1,000 on `base`, growing at annual_yield per calendar day."""
    base = pd.Timestamp(base) if base is not None else prices.index[0]
    days = (prices.index - base).days.to_numpy()
    out = prices.copy()
    out[CASH] = CASH_START_PRICE * np.power(1 + annual_yield, days / 365.0)
    return out


def month_end_signal_dates(index: pd.DatetimeIndex) -> list:
    """Last trading day of each month in the index (the signal is computed at that close)."""
    s = pd.Series(index, index=index)
    return list(s.groupby([index.year, index.month]).max())


def metrics(equity: pd.Series, rf=0.06) -> dict:
    equity = equity.dropna()
    rets = equity.pct_change().dropna()
    years = (equity.index[-1] - equity.index[0]).days / 365.25
    cagr = (equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1 if years > 0 else float("nan")
    vol = rets.std() * np.sqrt(252)
    dd = equity / equity.cummax() - 1
    sharpe = (rets.mean() * 252 - rf) / vol if vol > 0 else float("nan")
    return {
        "start": str(equity.index[0].date()), "end": str(equity.index[-1].date()),
        "start_value": float(equity.iloc[0]), "end_value": float(equity.iloc[-1]),
        "cagr": cagr, "volatility": vol, "max_drawdown": dd.min(), "sharpe": sharpe,
    }


def yearly_returns(equity: pd.Series) -> pd.Series:
    y = equity.groupby(equity.index.year).last()
    first = equity.iloc[0]
    prev = y.shift(1)
    prev.iloc[0] = first
    return y / prev - 1
