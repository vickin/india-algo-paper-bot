"""Monthly momentum rotation with a trend filter.

On each rebalance date, using closes up to and including that date:
  score  = mean of total returns over the lookback windows (e.g. 3 and 6 months)
  eligible if: enough history, price above its N-day average, score > 0
Hold the top_n eligible ETFs, equal weight. A current holding is kept while it stays
eligible and ranks within top_n + hold_buffer, which avoids paying to swap near-ties.
Weight not filled goes to cash (a liquid fund in practice).
"""

from dataclasses import dataclass, field

import pandas as pd

CASH = "CASH"


@dataclass
class Params:
    lookbacks_days: list = field(default_factory=lambda: [63, 126])
    trend_sma_days: int = 200
    top_n: int = 2
    hold_buffer: int = 1
    min_history_days: int = 200
    rebalance: str = "monthly"   # or "quarterly" (Mar, Jun, Sep, Dec month-ends)

    @classmethod
    def from_config(cls, cfg: dict) -> "Params":
        return cls(**cfg)


def scores(prices: pd.DataFrame, asof, p: Params) -> pd.DataFrame:
    """Per-ticker score, trend and eligibility as of `asof` (no data after it is used)."""
    hist = prices.loc[:asof]
    rows = []
    for t in hist.columns:
        s = hist[t].dropna()
        need = max(max(p.lookbacks_days), p.trend_sma_days, p.min_history_days) + 1
        if len(s) < need:
            rows.append({"ticker": t, "score": float("nan"), "above_trend": False, "eligible": False})
            continue
        last = s.iloc[-1]
        rets = [last / s.iloc[-1 - lb] - 1 for lb in p.lookbacks_days]
        score = sum(rets) / len(rets)
        if p.trend_sma_days > 0:
            above = bool(last > s.iloc[-p.trend_sma_days:].mean())
        else:  # trend filter off
            above = True
        rows.append({"ticker": t, "score": score, "above_trend": above, "eligible": above and score > 0})
    df = pd.DataFrame(rows).set_index("ticker")
    df["rank"] = df["score"].where(df["eligible"]).rank(ascending=False, method="first")
    return df.sort_values("score", ascending=False)


def target_weights(prices: pd.DataFrame, asof, p: Params, current: list | None = None) -> dict:
    """Target weights summing to 1, including CASH for any unfilled slot."""
    sc = scores(prices, asof, p)
    elig = sc[sc["eligible"]]
    keep = [t for t in (current or []) if t in elig.index and elig.loc[t, "rank"] <= p.top_n + p.hold_buffer]
    picks = list(keep)
    for t in elig.index:  # already sorted by score
        if len(picks) >= p.top_n:
            break
        if t not in picks:
            picks.append(t)
    picks = picks[: p.top_n]
    w = {t: 1 / p.top_n for t in picks}
    if len(picks) < p.top_n:
        w[CASH] = (p.top_n - len(picks)) / p.top_n
    return w
