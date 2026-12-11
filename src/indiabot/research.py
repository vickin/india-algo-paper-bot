"""Test sturdier versions of the rotation, judged only on years they were not chosen on.

    PYTHONPATH=src python -m indiabot.research            # downloads prices
    PYTHONPATH=src python -m indiabot.research --cached

Two out-of-sample checks, both with the same whole units and Indian charges as the backtest:

1. Split: pick the best variant on 2015-2020 (by Sharpe), then look at 2021 to today only.
2. Walk-forward: at the start of each year from 2019, pick the variant with the best Sharpe
   on all earlier years, hold it for that year, and chain the years together. A switch of
   variant is charged one extra round trip (2 DP charges plus slippage).

The live paper bot's settings in config.yaml are not changed by this.
"""

import argparse
import copy
import itertools
import json

import numpy as np
import pandas as pd

from .backtest import after_tax, buy_and_hold, run
from .common import ROOT, load_config, metrics
from .costs import DP_PER_SELL

UNIVERSES = {
    "all 8 ETFs": ["NIFTYBEES.NS", "JUNIORBEES.NS", "BANKBEES.NS", "PSUBNKBEES.NS", "CPSEETF.NS",
                   "ITBEES.NS", "MON100.NS", "GOLDBEES.NS"],
    "liquid 5": ["NIFTYBEES.NS", "JUNIORBEES.NS", "BANKBEES.NS", "MON100.NS", "GOLDBEES.NS"],
    "core 3": ["NIFTYBEES.NS", "JUNIORBEES.NS", "GOLDBEES.NS"],
    "Nifty + gold": ["NIFTYBEES.NS", "GOLDBEES.NS"],
    "Nifty only": ["NIFTYBEES.NS"],
}

SPLIT_YEAR = 2021        # train on years before, test on this year and after
WALK_START = 2019        # first walk-forward year (needs a few years of history to choose on)


def variants():
    for (uname, tickers), reb, top, trend in itertools.product(
            UNIVERSES.items(), ["monthly", "quarterly"], [1, 2], [200, 0]):
        if top > len(tickers) or (len(tickers) == 1 and trend == 0):
            continue  # Nifty only with no trend filter is just buy and hold
        label = f"{uname}, {reb}, top {top}, {'200-day filter' if trend else 'no filter'}"
        yield label, {"universe": tickers, "rebalance": reb, "top_n": top, "trend_sma_days": trend}


def make_cfg(base, v):
    cfg = copy.deepcopy(base)
    cfg["universe"] = {t: base["universe"][t] for t in v["universe"]}
    cfg["strategy"].update({k: v[k] for k in ("rebalance", "top_n", "trend_sma_days")})
    cfg["strategy"]["min_history_days"] = max(200, cfg["strategy"]["min_history_days"])
    return cfg


def sharpe(eq: pd.Series, rf=0.06) -> float:
    r = eq.pct_change().dropna()
    return float((r.mean() * 252 - rf) / (r.std() * np.sqrt(252))) if len(r) > 20 and r.std() > 0 else float("nan")


def period(eq, start, end=None):
    s = eq.loc[str(start):str(end) if end else None]
    return s


def cagr(eq):
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    return float((eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1) if yrs > 0 else float("nan")


def year_returns(eq):
    y = eq.groupby(eq.index.year).last()
    prev = y.shift(1)
    prev.iloc[0] = eq.iloc[0]
    return y / prev - 1


def study(base, prices):
    cap = base["capital"]
    curves = {}
    for label, v in variants():
        eq, pf, _ = run(make_cfg(base, v), prices, cap)
        curves[label] = (eq, len(pf.trades), pf.costs_paid)
    bench = buy_and_hold(base, prices, cap).reindex(next(iter(curves.values()))[0].index).ffill()

    def test_after_tax(c):
        c = copy.deepcopy(c)
        c["backtest"]["start"] = f"{SPLIT_YEAR}-01-01"
        return after_tax(c, prices, cap)

    vmap = dict(variants())
    rows = []
    for label, (eq, n, cost) in curves.items():
        tr, te = period(eq, 2015, SPLIT_YEAR - 1), period(eq, SPLIT_YEAR)
        at = test_after_tax(make_cfg(base, vmap[label]))
        rows.append({"variant": label, "train_sharpe": sharpe(tr), "train_cagr": cagr(tr),
                     "test_sharpe": sharpe(te), "test_cagr": cagr(te), "test_cagr_after_tax": at["strategy_cagr"],
                     "full_cagr": cagr(eq), "max_dd": float((eq / eq.cummax() - 1).min()),
                     "trades": n, "costs": cost})
    table = pd.DataFrame(rows).sort_values("train_sharpe", ascending=False).reset_index(drop=True)
    btr, bte = period(bench, 2015, SPLIT_YEAR - 1), period(bench, SPLIT_YEAR)
    bench_row = {"train_sharpe": sharpe(btr), "train_cagr": cagr(btr), "test_sharpe": sharpe(bte),
                 "test_cagr": cagr(bte), "test_cagr_after_tax": test_after_tax(base)["benchmark_cagr"], "full_cagr": cagr(bench), "max_dd": float((bench / bench.cummax() - 1).min())}

    # Walk-forward
    yr = pd.DataFrame({k: year_returns(v[0]) for k, v in curves.items()})
    byr = year_returns(bench)
    walk, prev = [], None
    switch_cost = (2 * DP_PER_SELL) / cap + 2 * 2 * base["costs"]["slippage_pct"] / 100
    for y in range(WALK_START, int(yr.index.max()) + 1):
        hist = {k: sharpe(period(v[0], 2015, y - 1)) for k, v in curves.items()}
        pick = max(hist, key=lambda k: -np.inf if np.isnan(hist[k]) else hist[k])
        r = float(yr.loc[y, pick]) - (switch_cost if prev is not None and pick != prev else 0.0)
        walk.append({"year": y, "picked": pick, "return": r, "nifty": float(byr.loc[y])})
        prev = pick
    w = pd.DataFrame(walk)
    walk_total = float((1 + w["return"]).prod() - 1)
    nifty_total = float((1 + w["nifty"]).prod() - 1)
    beat_test = int((table["test_cagr"] > bench_row["test_cagr"]).sum())
    return table, bench_row, w, walk_total, nifty_total, beat_test


def pct(x):
    return "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x * 100:+.1f}%"


def write(base, prices):
    table, b, w, wt, nt, beat = study(base, prices)
    best = table.iloc[0]
    n = len(table)
    yrs = f"{SPLIT_YEAR} to {prices.index[-1].year}"
    lines = [
        "# Strategy research: out-of-sample tests",
        "",
        f"{n} variants of the rotation, each run from 2015 with ₹{base['capital']:,} in whole units and the same "
        "Zerodha charges and slippage as the main backtest. Compared with buying the Nifty ETF once and holding it.",
        "",
        "## 1. Choose on 2015–2020, test on " + yrs,
        "",
        f"Best variant on 2015–2020 by Sharpe: **{best['variant']}**.",
        "",
        f"| | Train CAGR | Train Sharpe | Test CAGR ({yrs}) | Test CAGR after tax | Test Sharpe |",
        "|---|---|---|---|---|---|",
        f"| Chosen variant | {pct(best['train_cagr'])} | {best['train_sharpe']:.2f} | {pct(best['test_cagr'])} | "
        f"{pct(best['test_cagr_after_tax'])} | {best['test_sharpe']:.2f} |",
        f"| Nifty ETF hold | {pct(b['train_cagr'])} | {b['train_sharpe']:.2f} | {pct(b['test_cagr'])} | "
        f"{pct(b['test_cagr_after_tax'])} | {b['test_sharpe']:.2f} |",
        "",
        f"After tax: ₹{base['capital']:,} invested on 1 Jan {SPLIT_YEAR}, tax paid each April, everything sold at the "
        f"end and taxed. Slab rate {base.get('tax', {}).get('slab_rate', 0.30):.0%} for short-term gold and international gains.",
        "",
        f"{beat} of {n} variants beat holding Nifty in the test years. With this many variants, a few would beat it "
        "by luck alone, so the chosen variant's result is the honest one.",
        "",
        "## 2. Walk-forward, choosing again every January",
        "",
        "| Year | Variant chosen on earlier years | Return | Nifty ETF |",
        "|---|---|---|---|",
        *[f"| {r.year} | {r.picked} | {pct(r['return'])} | {pct(r.nifty)} |" for _, r in w.iterrows()],
        f"| **Total {int(w.year.min())}–{int(w.year.max())}** | | **{pct(wt)}** | **{pct(nt)}** |",
        "",
        "## All variants",
        "",
        "Sorted by Sharpe on 2015–2020 (the only thing used to choose).",
        "",
        "| Variant | Train Sharpe | Train CAGR | Test CAGR | Test after tax | Full CAGR | Worst fall | Trades | Charges |",
        "|---|---|---|---|---|---|---|---|---|",
        *[f"| {r.variant} | {r.train_sharpe:.2f} | {pct(r.train_cagr)} | {pct(r.test_cagr)} | "
          f"{pct(r.test_cagr_after_tax)} | {pct(r.full_cagr)} | "
          f"{pct(r.max_dd)} | {r.trades} | ₹{r.costs:,.0f} |" for _, r in table.iterrows()],
        f"| **Nifty ETF hold** | {b['train_sharpe']:.2f} | {pct(b['train_cagr'])} | {pct(b['test_cagr'])} | "
        f"{pct(b['test_cagr_after_tax'])} | "
        f"{pct(b['full_cagr'])} | {pct(b['max_dd'])} | 1 | — |",
        "",
        "Caveats: the ETF list itself was chosen in 2026, which flatters every variant a little. Taxes are not included.",
    ]
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    (out / "research.md").write_text("\n".join(lines) + "\n")
    (out / "research_summary.json").write_text(json.dumps({
        "variants": table.to_dict(orient="records"), "benchmark": b, "walk_forward": w.to_dict(orient="records"),
        "walk_total": wt, "nifty_total": nt, "beat_in_test": beat, "split_year": SPLIT_YEAR}, indent=1, default=float))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cached", action="store_true")
    args = ap.parse_args()
    from .data import load_prices
    base = load_config()
    prices = load_prices(list(base["universe"]), start="2013-06-01", refresh=not args.cached)
    print(write(base, prices))


if __name__ == "__main__":
    main()
