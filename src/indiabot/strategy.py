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
    # How the target is built:
    #   momentum      top_n by score, equal weight (or inverse-volatility with weighting: inv_vol)
    #   fixed         fixed weights from `weights`
    #   inv_vol       every eligible asset, weighted by 1 / volatility (risk parity, ignoring correlation)
    #   vol_target    one asset (`weights` key), exposure = target_vol / its volatility, capped at 1
    #   dual_momentum best of `risky` by 12-month return if it beats cash, else `defensive` if that does, else cash
    mode: str = "momentum"
    weighting: str = "equal"
    weights: dict = field(default_factory=dict)
    vol_days: int = 63
    target_vol: float = 0.12
    risky: list = field(default_factory=list)
    defensive: list = field(default_factory=list)
    cash_yield: float = 0.06
    band: float = 0.0            # skip a rebalance unless some weight is off target by more than this

    @classmethod
    def from_config(cls, cfg: dict) -> "Params":
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in cfg.items() if k in known})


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


def _vol(s: pd.Series, days: int) -> float:
    r = s.pct_change().dropna().iloc[-days:]
    return float(r.std() * (252 ** 0.5)) if len(r) > 5 else float("nan")


def _inv_vol(hist: pd.DataFrame, tickers, days) -> dict:
    inv = {t: 1 / v for t in tickers if (v := _vol(hist[t].dropna(), days)) and v == v and v > 0}
    tot = sum(inv.values())
    return {t: x / tot for t, x in inv.items()} if tot else {}


def allocate(prices: pd.DataFrame, asof, p: Params, current: list | None = None) -> dict:
    """Target weights (summing to 1, CASH for the rest) for any mode. Uses only data up to `asof`."""
    hist = prices.loc[:asof]
    if p.mode == "momentum":
        w = target_weights(prices, asof, p, current)
        if p.weighting == "inv_vol":
            picks = [t for t in w if t != CASH]
            if picks:
                iv = _inv_vol(hist, picks, p.vol_days)
                share = 1 - w.get(CASH, 0)
                w = {t: share * x for t, x in iv.items()}
                if share < 1:
                    w[CASH] = 1 - share
        return w
    if p.mode == "fixed":
        avail = {t: x for t, x in p.weights.items() if t in hist and hist[t].dropna().shape[0] > 0}
        w = dict(avail)
        rest = 1 - sum(w.values())
        if rest > 1e-9:
            w[CASH] = rest
        return w
    if p.mode == "inv_vol":
        sc = scores(prices, asof, p)
        elig = list(sc.index[sc["eligible"]]) if p.trend_sma_days > 0 else \
            [t for t in hist.columns if hist[t].dropna().shape[0] > p.min_history_days]
        w = _inv_vol(hist, elig, p.vol_days)
        return w or {CASH: 1.0}
    if p.mode == "vol_target":
        t = next(iter(p.weights))
        v = _vol(hist[t].dropna(), p.vol_days)
        x = 1.0 if not v or v != v else min(1.0, p.target_vol / v)
        x = round(x * 10) / 10            # steps of 10% so small vol changes don't trade
        return {t: x, CASH: 1 - x} if x < 1 else {t: 1.0}
    if p.mode == "dual_momentum":
        def ret12(t):
            s = hist[t].dropna()
            return s.iloc[-1] / s.iloc[-253] - 1 if len(s) > 253 else float("nan")
        hurdle = p.cash_yield
        risky = {t: ret12(t) for t in p.risky if t in hist}
        risky = {t: r for t, r in risky.items() if r == r}
        if risky:
            best = max(risky, key=risky.get)
            if risky[best] > hurdle:
                return {best: 1.0}
        defe = {t: ret12(t) for t in p.defensive if t in hist}
        defe = {t: r for t, r in defe.items() if r == r and r > hurdle}
        if defe:
            return {max(defe, key=defe.get): 1.0}
        return {CASH: 1.0}
    raise ValueError(f"unknown mode {p.mode}")


def drift(units: dict, cash: float, prices: dict, target: dict) -> float:
    """Largest gap between current and target weight, for rebalancing bands."""
    vals = {t: u * prices[t] for t, u in units.items()}
    total = sum(vals.values()) + cash
    if total <= 0:
        return 1.0
    keys = set(vals) | set(target)
    return max(abs(vals.get(t, 0) / total - target.get(t, 0)) for t in keys)
