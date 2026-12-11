"""Backtest the rotation against buying and holding the benchmark ETF.

    python -m indiabot.backtest            # downloads prices, writes reports/backtest.md
    python -m indiabot.backtest --cached   # reuse data/cache/prices.csv
"""

import argparse
import copy
import json
import math

import pandas as pd

from .common import ROOT, kinds, load_config, metrics, month_end_signal_dates, with_cash, yearly_returns
from .costs import order_charges
from .portfolio import Portfolio
from .tax import fy_of, tax_for
from .strategy import Params, allocate, drift, scores


def run(cfg: dict, prices: pd.DataFrame, capital: float):
    """Returns (equity series, portfolio, list of rebalance records).

    Only the tickers in cfg["universe"] are traded."""
    prices = prices[[t for t in cfg["universe"]]]
    p = Params.from_config(cfg["strategy"])
    slip = cfg["costs"]["slippage_pct"]
    k = kinds(cfg)
    start = pd.Timestamp(cfg["backtest"]["start"])
    first = prices.index[prices.index >= start][0]
    px = with_cash(prices, cfg["cash"]["annual_yield"], base=first).ffill()

    end = pd.Timestamp(cfg["backtest"]["end"]) if cfg["backtest"].get("end") else px.index[-1]
    days = px.loc[start:end].index
    signals = set(month_end_signal_dates(px.index))
    if p.rebalance == "quarterly":
        signals = {d for d in signals if d.month in (3, 6, 9, 12)}

    pf = Portfolio(cash=capital)
    equity, log = {}, []
    pending = None  # weights decided at a close, filled at the next close
    # Start invested: take the signal from the close before the first day.
    prior = px.index[px.index < days[0]]
    if len(prior):
        pending = allocate(px.drop(columns=["CASH"]), prior[-1], p, [])

    tax_cfg = cfg.get("tax") or {}
    taxed = bool(tax_cfg.get("enabled"))
    slab = tax_cfg.get("slab_rate", 0.30)
    fy_now = fy_of(days[0])

    for d in days:
        row = px.loc[d].to_dict()
        if taxed and fy_of(d) != fy_now:
            # New financial year: pay last year's tax out of cash (selling units isn't modelled).
            pf.pay_tax(tax_for([r for r in pf.realized if fy_of(r["date"]) == fy_now], slab))
            fy_now = fy_of(d)
        if pending is not None:
            pf.rebalance(d, pending, row, k, slip)
            log.append({"date": str(d.date()), "weights": pending,
                        "holdings": dict(pf.units), "value": round(pf.value(row), 2)})
            pending = None
        equity[d] = pf.value(row)
        if d in signals and d != days[-1]:
            w = allocate(px.drop(columns=["CASH"]), d, p, pf.holdings())
            if p.band <= 0 or drift(pf.units, pf.cash, row, w) > p.band:
                pending = w
    return pd.Series(equity), pf, log


def after_tax_exit(cfg, pf: Portfolio, prices: pd.DataFrame) -> float:
    """Value if everything were sold at the last close, after charges and this year's unpaid tax."""
    k = kinds(cfg)
    slip = cfg["costs"]["slippage_pct"]
    slab = (cfg.get("tax") or {}).get("slab_rate", 0.30)
    px = with_cash(prices, cfg["cash"]["annual_yield"],
                   base=prices.index[prices.index >= pd.Timestamp(cfg["backtest"]["start"])][0]).ffill()
    d = px.index[-1]
    row = px.loc[d].to_dict()
    sim = Portfolio.from_dict(copy.deepcopy(pf.to_dict()))
    for t, u in list(sim.units.items()):
        sim._trade(d, t, "sell", u, row[t], k.get(t, "equity"), slip)
    fy = fy_of(d)
    return sim.cash - tax_for([r for r in sim.realized if fy_of(r["date"]) == fy], slab)


def buy_and_hold_after_tax(cfg, prices: pd.DataFrame, capital: float) -> float:
    """The benchmark sold at the last close: sell charges, then capital gains tax."""
    t = cfg["benchmark"]
    slip = cfg["costs"]["slippage_pct"]
    s = prices[t].ffill().loc[pd.Timestamp(cfg["backtest"]["start"]):]
    p0, p1 = s.iloc[0], s.iloc[-1]
    qty = math.floor(capital / p0)
    while qty > 0 and qty * p0 + order_charges("buy", qty * p0, "equity", slip).total > capital:
        qty -= 1
    spent = qty * p0 + order_charges("buy", qty * p0, "equity", slip).total
    proceeds = qty * p1 - order_charges("sell", qty * p1, "equity", slip).total
    long_term = (s.index[-1] - s.index[0]).days > 365
    tax = tax_for([{"date": str(s.index[-1].date()), "kind": "equity", "gain": proceeds - spent,
                    "long_term": long_term}], (cfg.get("tax") or {}).get("slab_rate", 0.30))
    return proceeds - tax + (capital - spent)


def after_tax(cfg, prices, capital) -> dict:
    """Run with yearly tax payments, then sell everything at the end; same for the benchmark."""
    ct = copy.deepcopy(cfg)
    ct.setdefault("tax", {})["enabled"] = True
    eq, pf, _ = run(ct, prices, capital)
    exit_value = after_tax_exit(ct, pf, prices[list(ct["universe"])])
    bench_value = buy_and_hold_after_tax(ct, prices, capital)
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    return {"taxes_paid": pf.taxes_paid, "strategy_value": exit_value, "benchmark_value": bench_value,
            "strategy_cagr": (exit_value / capital) ** (1 / yrs) - 1,
            "benchmark_cagr": (bench_value / capital) ** (1 / yrs) - 1,
            "slab_rate": ct["tax"].get("slab_rate", 0.30)}


def buy_and_hold(cfg, prices: pd.DataFrame, capital: float) -> pd.Series:
    t = cfg["benchmark"]
    kind = kinds(cfg)[t]
    start = pd.Timestamp(cfg["backtest"]["start"])
    s = prices[t].ffill().loc[start:]
    price0 = s.iloc[0]
    qty = math.floor(capital / price0)
    while qty > 0 and qty * price0 + order_charges("buy", qty * price0, kind, cfg["costs"]["slippage_pct"]).total > capital:
        qty -= 1
    spent = qty * price0 + order_charges("buy", qty * price0, kind, cfg["costs"]["slippage_pct"]).total
    return qty * s + (capital - spent)


def _pct(x):
    return f"{x * 100:.1f}%"


def report(cfg, prices) -> str:
    cap = cfg["capital"]
    eq, pf, log = run(cfg, prices, cap)
    bh = buy_and_hold(cfg, prices, cap).reindex(eq.index).ffill()
    m, mb = metrics(eq), metrics(bh)
    at = after_tax(cfg, prices, cap)

    # Same strategy at larger sizes, to show how much the fixed DP charge costs at ₹5,000.
    scale = []
    for c in [cap, 25_000, 100_000, 500_000]:
        e, pfc, _ = run(cfg, prices, c)
        mm = metrics(e)
        scale.append((c, mm["cagr"], pfc.costs_paid, len(pfc.trades)))

    yr = pd.DataFrame({"Strategy": yearly_returns(eq), "Nifty ETF hold": yearly_returns(bh)})

    sc = scores(prices, prices.index[-1], Params.from_config(cfg["strategy"]))

    lines = [
        "# Backtest: NSE ETF momentum rotation",
        "",
        f"{m['start']} to {m['end']}, starting with ₹{cap:,.0f}. Whole units, Zerodha delivery charges "
        f"(DP ₹15.34 per sell, stamp, exchange, STT where it applies) and {cfg['costs']['slippage_pct']}% "
        "assumed slippage per side. Signal at each month-end close, filled at the next close.",
        "",
        "| | Strategy | Nifty ETF buy and hold |",
        "|---|---|---|",
        f"| End value | ₹{m['end_value']:,.0f} | ₹{mb['end_value']:,.0f} |",
        f"| CAGR | {_pct(m['cagr'])} | {_pct(mb['cagr'])} |",
        f"| Max drawdown | {_pct(m['max_drawdown'])} | {_pct(mb['max_drawdown'])} |",
        f"| Volatility | {_pct(m['volatility'])} | {_pct(mb['volatility'])} |",
        f"| Sharpe (rf 6%) | {m['sharpe']:.2f} | {mb['sharpe']:.2f} |",
        f"| Trades | {len(pf.trades)} | 1 |",
        f"| Costs paid | ₹{pf.costs_paid:,.0f} | — |",
        f"| Tax paid along the way (est.) | ₹{at['taxes_paid']:,.0f} | ₹0 |",
        f"| Value after selling everything and paying tax | ₹{at['strategy_value']:,.0f} | ₹{at['benchmark_value']:,.0f} |",
        f"| CAGR after tax | {_pct(at['strategy_cagr'])} | {_pct(at['benchmark_cagr'])} |",
        "",
        f"Tax estimate: today's rules for every year, slab rate {at['slab_rate']:.0%} for short-term gold and "
        "international ETF gains, tax paid from cash each April. Cess, surcharge and other income ignored.",
        "",
        "## Calendar-year returns",
        "",
        "| Year | Strategy | Nifty ETF hold |",
        "|---|---|---|",
        *[f"| {y} | {_pct(r['Strategy'])} | {_pct(r['Nifty ETF hold'])} |" for y, r in yr.iterrows()],
        "",
        "## Cost drag by account size",
        "",
        "| Starting capital | CAGR | Costs paid | Trades |",
        "|---|---|---|---|",
        *[f"| ₹{c:,.0f} | {_pct(g)} | ₹{cost:,.0f} | {n} |" for c, g, cost, n in scale],
        "",
        "## Signal as of the latest close",
        "",
        "| ETF | Score | Above 200-day avg | Eligible |",
        "|---|---|---|---|",
        *[f"| {t} | {_pct(r['score']) if pd.notna(r['score']) else 'n/a'} | {'yes' if r['above_trend'] else 'no'} | "
          f"{'yes' if r['eligible'] else 'no'} |" for t, r in sc.iterrows()],
        "",
        "## Caveats",
        "",
        "- Past results do not predict future ones. The universe was chosen in 2026, with hindsight.",
        "- Yahoo adjusted prices; some ETFs listed after 2015 join once they have 200 days of history.",
        "- Idle money is modelled as a liquid ETF earning 6% a year.",
        "- Taxes (STCG/LTCG) are not included.",
    ]

    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    pd.DataFrame({"strategy": eq, "nifty_hold": bh}).to_csv(out / "backtest_equity.csv")
    pd.DataFrame(pf.trades).to_csv(out / "backtest_trades.csv", index=False)
    (out / "backtest_rebalances.json").write_text(json.dumps(log, indent=1, default=str))
    summary = {
        "capital": cap, "strategy": m, "benchmark": mb, "trades": len(pf.trades), "costs_paid": pf.costs_paid,
        "yearly": [{"year": int(y), "strategy": r["Strategy"], "benchmark": r["Nifty ETF hold"]} for y, r in yr.iterrows()],
        "scale": [{"capital": c, "cagr": g, "costs": cost, "trades": n} for c, g, cost, n in scale],
        "signal": [{"ticker": t, "score": None if pd.isna(r["score"]) else r["score"],
                    "above_trend": bool(r["above_trend"]), "eligible": bool(r["eligible"])} for t, r in sc.iterrows()],
        "signal_date": str(prices.index[-1].date()),
        "after_tax": at,
    }
    (out / "backtest_summary.json").write_text(json.dumps(summary, indent=1, default=float))
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(9, 4.5))
        ax.plot(eq.index, eq.values, label="Momentum rotation", color="#1f6feb")
        ax.plot(bh.index, bh.values, label="Nifty ETF buy and hold", color="#8b949e")
        ax.set_ylabel("Portfolio value (₹)")
        ax.set_title(f"₹{cap:,.0f} start, after costs")
        ax.legend(frameon=False)
        ax.grid(alpha=0.25)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        fig.tight_layout()
        fig.savefig(out / "backtest_equity.png", dpi=130)
        lines.insert(4, "![equity](backtest_equity.png)\n")
    except Exception as e:  # charts are optional
        print("chart skipped:", e)
    text = "\n".join(lines) + "\n"
    (out / "backtest.md").write_text(text)
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cached", action="store_true", help="use data/cache/prices.csv")
    args = ap.parse_args()
    from .data import load_prices
    cfg = load_config()
    tickers = list(cfg["universe"])
    prices = load_prices(tickers, start="2013-06-01", refresh=not args.cached)
    print(report(cfg, prices))


if __name__ == "__main__":
    main()
