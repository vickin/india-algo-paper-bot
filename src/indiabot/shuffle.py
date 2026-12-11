"""Smarter allocation ("shuffling") ideas, tested the same way as research.py.

    PYTHONPATH=src python -m indiabot.shuffle

A short, fixed list of well-known ideas (not a grid, so there is less to overfit), each run from 2015 with
₹5,000 in whole units, Zerodha charges, slippage and estimated tax. Judged on 2021 to today after choosing
on 2015-2020, plus a walk-forward that re-chooses each January. Writes reports/shuffle.md.
"""

import copy
import json

import numpy as np
import pandas as pd

from .backtest import after_tax, buy_and_hold, run
from .common import ROOT, load_config
from .costs import DP_PER_SELL
from .research import SPLIT_YEAR, WALK_START, cagr, pct, period, sharpe, year_returns

N50, NN50, BANK, IT, US, GOLD = ("NIFTYBEES.NS", "JUNIORBEES.NS", "BANKBEES.NS", "ITBEES.NS",
                                 "MON100.NS", "GOLDBEES.NS")
CORE3 = [N50, NN50, GOLD]
LIQ5 = [N50, NN50, BANK, US, GOLD]

CANDIDATES = {
    # Fixed mixes: buy low, sell high by rebalancing back to target
    "Fixed 50/25/25 Nifty/Next 50/Gold, quarterly":
        ({"mode": "fixed", "weights": {N50: .5, NN50: .25, GOLD: .25}, "rebalance": "quarterly"}, CORE3),
    "Fixed 50/25/25, rebalance only when 10% off":
        ({"mode": "fixed", "weights": {N50: .5, NN50: .25, GOLD: .25}, "band": .10}, CORE3),
    "Fixed 40/20/20/20 + Nasdaq, 10% band":
        ({"mode": "fixed", "weights": {N50: .4, NN50: .2, US: .2, GOLD: .2}, "band": .10}, [N50, NN50, US, GOLD]),
    # Risk parity: more money in the calmer assets
    "Risk parity, core 3, quarterly":
        ({"mode": "inv_vol", "trend_sma_days": 0, "rebalance": "quarterly"}, CORE3),
    "Risk parity, 5 ETFs, quarterly":
        ({"mode": "inv_vol", "trend_sma_days": 0, "rebalance": "quarterly"}, LIQ5),
    "Risk parity, 5 ETFs, only those above 200-day avg":
        ({"mode": "inv_vol", "trend_sma_days": 200, "rebalance": "quarterly"}, LIQ5),
    # Volatility targeting: less Nifty when markets get rough
    "Nifty, volatility target 12%":
        ({"mode": "vol_target", "weights": {N50: 1}, "target_vol": .12, "band": .10}, [N50]),
    "Nifty, volatility target 15%":
        ({"mode": "vol_target", "weights": {N50: 1}, "target_vol": .15, "band": .10}, [N50]),
    # Dual momentum: best equity if it beats cash, else gold, else cash
    "Dual momentum: Nifty/Next 50/Nasdaq, else gold, monthly":
        ({"mode": "dual_momentum", "risky": [N50, NN50, US], "defensive": [GOLD]}, [N50, NN50, US, GOLD]),
    "Dual momentum, quarterly":
        ({"mode": "dual_momentum", "risky": [N50, NN50, US], "defensive": [GOLD], "rebalance": "quarterly"},
         [N50, NN50, US, GOLD]),
    # Momentum with smarter weights
    "Momentum top 2 of 5, risk-weighted, quarterly":
        ({"mode": "momentum", "top_n": 2, "weighting": "inv_vol", "rebalance": "quarterly", "trend_sma_days": 0},
         LIQ5),
    "Momentum top 2 of core 3, risk-weighted, quarterly":
        ({"mode": "momentum", "top_n": 2, "weighting": "inv_vol", "rebalance": "quarterly", "trend_sma_days": 0},
         CORE3),
    # Reference: last round's winner
    "Core 3, quarterly, top 1 (paper bot 2)":
        ({"mode": "momentum", "top_n": 1, "rebalance": "quarterly", "trend_sma_days": 0}, CORE3),
}


def make_cfg(base, strat, tickers):
    cfg = copy.deepcopy(base)
    cfg["universe"] = {t: base["universe"][t] for t in tickers}
    cfg["strategy"].update(strat)
    cfg["strategy"]["cash_yield"] = base["cash"]["annual_yield"]
    return cfg


def study(base, prices):
    cap = base["capital"]
    rows, curves = [], {}
    for label, (strat, tickers) in CANDIDATES.items():
        c = make_cfg(base, strat, tickers)
        eq, pf, _ = run(c, prices, cap)
        full_at = after_tax(c, prices, cap)
        ct = copy.deepcopy(c)
        ct["backtest"]["start"] = f"{SPLIT_YEAR}-01-01"
        test_at = after_tax(ct, prices, cap)
        tr, te = period(eq, 2015, SPLIT_YEAR - 1), period(eq, SPLIT_YEAR)
        curves[label] = eq
        rows.append({"idea": label, "train_sharpe": sharpe(tr), "train_cagr": cagr(tr), "test_cagr": cagr(te),
                     "test_after_tax": test_at["strategy_cagr"], "full_after_tax": full_at["strategy_cagr"],
                     "max_dd": float((eq / eq.cummax() - 1).min()), "test_max_dd": float((te / te.cummax() - 1).min()),
                     "trades": len(pf.trades), "costs": pf.costs_paid, "taxes": full_at["taxes_paid"]})
    t = pd.DataFrame(rows).sort_values("train_sharpe", ascending=False).reset_index(drop=True)

    bench = buy_and_hold(base, prices, cap).reindex(next(iter(curves.values())).index).ffill()
    bt = copy.deepcopy(base)
    bt["backtest"]["start"] = f"{SPLIT_YEAR}-01-01"
    b = {"train_sharpe": sharpe(period(bench, 2015, SPLIT_YEAR - 1)), "train_cagr": cagr(period(bench, 2015, SPLIT_YEAR - 1)),
         "test_cagr": cagr(period(bench, SPLIT_YEAR)), "test_after_tax": after_tax(bt, prices, cap)["benchmark_cagr"],
         "full_after_tax": after_tax(base, prices, cap)["benchmark_cagr"],
         "max_dd": float((bench / bench.cummax() - 1).min()),
         "test_max_dd": float((period(bench, SPLIT_YEAR) / period(bench, SPLIT_YEAR).cummax() - 1).min())}

    # Walk-forward over these ideas
    yr = pd.DataFrame({k: year_returns(v) for k, v in curves.items()})
    byr = year_returns(bench)
    switch = (2 * DP_PER_SELL) / cap + 4 * base["costs"]["slippage_pct"] / 100
    walk, prev = [], None
    for y in range(WALK_START, int(yr.index.max()) + 1):
        hist = {k: sharpe(period(v, 2015, y - 1)) for k, v in curves.items()}
        pick = max(hist, key=lambda k: -np.inf if np.isnan(hist[k]) else hist[k])
        r = float(yr.loc[y, pick]) - (switch if prev and pick != prev else 0.0)
        walk.append({"year": y, "picked": pick, "return": r, "nifty": float(byr.loc[y])})
        prev = pick
    w = pd.DataFrame(walk)
    return t, b, w


def write(base, prices):
    t, b, w = study(base, prices)
    best = t.iloc[0]
    beat_tax = t[t["test_after_tax"] > b["test_after_tax"]]
    beat_both = t[(t["test_after_tax"] > b["test_after_tax"]) & (t["train_cagr"] > b["train_cagr"])]
    wt, nt = float((1 + w["return"]).prod() - 1), float((1 + w["nifty"]).prod() - 1)
    yrs = f"{SPLIT_YEAR} to {prices.index[-1].year}"
    lines = [
        "# Smarter shuffling: out-of-sample tests",
        "",
        f"{len(t)} allocation ideas, ₹{base['capital']:,} in whole units, Zerodha charges, slippage and estimated "
        "capital gains tax. Ranked by Sharpe on 2015–2020 only; judged on " + yrs + ".",
        "",
        "| Idea | Sharpe 2015–20 | CAGR 2015–20 | CAGR " + yrs + " | After tax " + yrs + " | Worst fall " + yrs
        + " | Worst fall, all years | Trades | Charges + tax |",
        "|---|---|---|---|---|---|---|---|---|",
        *[f"| {r.idea} | {r.train_sharpe:.2f} | {pct(r.train_cagr)} | {pct(r.test_cagr)} | {pct(r.test_after_tax)} | "
          f"{pct(r.test_max_dd)} | {pct(r.max_dd)} | {r.trades} | ₹{r.costs + r.taxes:,.0f} |" for _, r in t.iterrows()],
        f"| **Nifty ETF hold** | {b['train_sharpe']:.2f} | {pct(b['train_cagr'])} | {pct(b['test_cagr'])} | "
        f"{pct(b['test_after_tax'])} | {pct(b['test_max_dd'])} | {pct(b['max_dd'])} | 1 | — |",
        "",
        f"Chosen on 2015–2020: **{best.idea}**, {pct(best.test_after_tax)} a year after tax in {yrs} "
        f"vs Nifty {pct(b['test_after_tax'])}.",
        "",
        f"{len(beat_tax)} of {len(t)} beat Nifty after tax in {yrs}; {len(beat_both)} also beat it in 2015–2020.",
        "",
        "## Walk-forward, re-choosing every January",
        "",
        "| Year | Idea chosen on earlier years | Return | Nifty ETF |",
        "|---|---|---|---|",
        *[f"| {r.year} | {r.picked} | {pct(r['return'])} | {pct(r.nifty)} |" for _, r in w.iterrows()],
        f"| **Total** | | **{pct(wt)}** | **{pct(nt)}** |",
        "",
        "Notes: India requires FIFO for shares held in demat, so choosing which lots to sell for tax is not possible. "
        "Pre-tax walk-forward returns. The ETF list was chosen with hindsight.",
    ]
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    (out / "shuffle.md").write_text("\n".join(lines) + "\n")
    (out / "shuffle_summary.json").write_text(json.dumps(
        {"ideas": t.to_dict(orient="records"), "benchmark": b, "walk_forward": w.to_dict(orient="records"),
         "walk_total": wt, "nifty_total": nt}, indent=1, default=float))
    return "\n".join(lines)


def main():
    from .data import load_prices
    base = load_config()
    prices = load_prices(list(base["universe"]), start="2013-06-01")
    print(write(base, prices))


if __name__ == "__main__":
    main()
