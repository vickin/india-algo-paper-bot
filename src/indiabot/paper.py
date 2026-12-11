"""Daily paper-trading bot with a virtual ledger. Places no real orders.

Run once each trading day after 4 PM IST:
    python -m indiabot.paper            # update ledger, mark to market
    python -m indiabot.paper --summary  # also write reports/weekly.md (and send to Telegram if configured)

It follows the backtest's rules exactly: the signal is taken at a month-end close and
filled at the next trading day's close, with the same charges and whole units.
"""

import argparse
import copy
import json
import os
import urllib.parse
import urllib.request

import pandas as pd

from .common import CASH_START_PRICE, ROOT, kinds, load_config, metrics
from .portfolio import Portfolio
from .strategy import CASH, Params, allocate, drift, scores

STATE = ROOT / "state" / "ledger.json"


def _cash_price(cfg, start_date, d):
    days = (pd.Timestamp(d) - pd.Timestamp(start_date)).days
    return CASH_START_PRICE * (1 + cfg["cash"]["annual_yield"]) ** (days / 365.0)


def load_state(cfg, today, path=None):
    path = path or STATE
    if path.exists():
        return json.loads(path.read_text())
    return {
        "started": str(today.date()),
        "capital": cfg["capital"],
        "portfolio": Portfolio(cash=cfg["capital"]).to_dict(),
        "pending": None,          # {"signal_date": ..., "weights": {...}}
        "last_signal": None,
        "equity": [],             # [{"date", "value", "benchmark"}]
        "benchmark_units": None,  # Nifty ETF units bought with the same capital on day one
    }


def step(cfg, prices: pd.DataFrame, state: dict) -> list:
    """Process every trading day in `prices` after the last one in the ledger. Returns notes."""
    notes = []
    p = Params.from_config(cfg["strategy"])
    k = kinds(cfg)
    slip = cfg["costs"]["slippage_pct"]
    pf = Portfolio.from_dict(state["portfolio"])
    done = {e["date"] for e in state["equity"]}
    bm = cfg["benchmark"]
    px = prices.ffill()
    univ = px[[t for t in cfg["universe"]]]   # only these can be picked

    for d in px.index:
        ds = str(d.date())
        if ds < state["started"] or ds in done:
            continue
        row = px.loc[d].to_dict()
        row[CASH] = _cash_price(cfg, state["started"], d)

        if state["benchmark_units"] is None:
            state["benchmark_units"] = int(state["capital"] // row[bm])
            state["benchmark_cash"] = state["capital"] - state["benchmark_units"] * row[bm]

        # First day: take the signal from the previous close and fill today.
        if not state["equity"] and state["pending"] is None and state["last_signal"] is None:
            prev = px.index[px.index < d]
            if len(prev):
                w = allocate(univ, prev[-1], p, [])
                state["pending"] = {"signal_date": str(prev[-1].date()), "weights": w}

        if state["pending"]:
            before = len(pf.trades)
            pf.rebalance(ds, state["pending"]["weights"], row, k, slip)
            for t in pf.trades[before:]:
                notes.append(f"{ds}: paper {t['side']} {t['qty']} x {t['ticker']} at ₹{t['price']:.2f} "
                             f"(charges ₹{t['charges']:.2f})")
            state["last_signal"] = state["pending"]["signal_date"]
            state["pending"] = None

        state["equity"].append({
            "date": ds, "value": round(pf.value(row), 2),
            "benchmark": round(state["benchmark_units"] * row[bm] + state["benchmark_cash"], 2),
        })

        # Month-end close: decide, fill on the next trading day.
        nxt = px.index[px.index > d]
        is_month_end = len(nxt) > 0 and nxt[0].month != d.month
        if not len(nxt):
            # Last row we have. If tomorrow (calendar) is a new month, the signal is due now;
            # the next run fills it at the next close.
            is_month_end = (d + pd.offsets.BDay(1)).month != d.month
        if p.rebalance == "quarterly" and d.month not in (3, 6, 9, 12):
            is_month_end = False
        if is_month_end and state["last_signal"] != ds:
            w = allocate(univ, d, p, pf.holdings())
            if p.band > 0 and drift(pf.units, pf.cash, row, w) <= p.band:
                state["last_signal"] = ds
                continue
            state["pending"] = {"signal_date": ds, "weights": w}
            notes.append(f"{ds}: month-end signal -> {', '.join(f'{t} {v:.0%}' for t, v in w.items())}")

    state["portfolio"] = pf.to_dict()
    return notes


def summary(cfg, prices, state) -> str:
    eq = pd.DataFrame(state["equity"])
    if eq.empty:
        return "No paper trading days yet."
    eq["date"] = pd.to_datetime(eq["date"])
    eq = eq.set_index("date")
    pf = Portfolio.from_dict(state["portfolio"])
    last = eq.iloc[-1]
    week = eq[eq.index > eq.index[-1] - pd.Timedelta(days=7)]
    wk_start = eq[eq.index <= week.index[0]].iloc[-2] if len(eq) > len(week) else eq.iloc[0]
    sc = scores(prices.ffill()[[t for t in cfg["universe"]]], prices.index[-1], Params.from_config(cfg["strategy"]))
    px = prices.ffill().iloc[-1]
    hold = [f"- {t}: {u} units, ₹{u * (px[t] if t in px else _cash_price(cfg, state['started'], prices.index[-1])):,.0f}"
            for t, u in pf.units.items()]
    m = metrics(eq["value"]) if len(eq) > 2 else None
    lines = [
        f"# Paper bot summary, week to {eq.index[-1].date()}",
        "",
        f"Value ₹{last['value']:,.0f} (started ₹{state['capital']:,.0f} on {state['started']}). "
        f"Nifty ETF hold: ₹{last['benchmark']:,.0f}.",
        f"This week: strategy {last['value'] / wk_start['value'] - 1:+.2%}, "
        f"Nifty hold {last['benchmark'] / wk_start['benchmark'] - 1:+.2%}.",
        f"Cash ₹{pf.cash:,.0f}. Charges paid so far ₹{pf.costs_paid:,.2f}.",
        "",
        "Holdings:",
        *(hold or ["- none"]),
        "",
        f"Pending order: {state['pending']['weights'] if state['pending'] else 'none'}",
        "",
        "Current ranking: " + ", ".join(
            f"{t} {r['score']:+.1%}{'' if r['eligible'] else ' (filtered)'}" for t, r in sc.head(5).iterrows()
            if pd.notna(r["score"])),
    ]
    if m and len(eq) > 60:
        lines.append(f"Max drawdown so far {m['max_drawdown']:.1%}.")
    return "\n".join(lines) + "\n"


def latest_snapshot(cfg, prices, state) -> dict:
    """Prices and ranking at the latest close, for the dashboard."""
    px = prices.ffill()
    d = px.index[-1]
    sc = scores(px[[t for t in cfg["universe"]]], d, Params.from_config(cfg["strategy"]))
    last = {t: float(v) for t, v in px.iloc[-1].items() if pd.notna(v)}
    last[CASH] = _cash_price(cfg, state["started"], d)
    return {
        "date": str(d.date()),
        "prices": last,
        "ranking": [{"ticker": t, "name": cfg["universe"].get(t, {}).get("name", t),
                     "score": None if pd.isna(r["score"]) else float(r["score"]),
                     "above_trend": bool(r["above_trend"]), "eligible": bool(r["eligible"])}
                    for t, r in sc.iterrows()],
    }


def drop_unfinished_day(prices: pd.DataFrame, now=None) -> pd.DataFrame:
    """Yahoo shows today's bar while the market is open. Ignore it until 3:45 PM IST."""
    now = now or pd.Timestamp.now(tz="Asia/Kolkata")
    if prices.index[-1].date() == now.date() and (now.hour, now.minute) < (15, 45):
        return prices.iloc[:-1]
    return prices


def send_telegram(text: str):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    data = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000]}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=20)
    return True


def bots(base) -> list:
    """(id, name, ledger path, config) for each paper bot in config.yaml."""
    out = []
    for b in base.get("paper_bots") or [{"id": "main", "name": "Paper bot", "ledger": "state/ledger.json"}]:
        cfg = copy.deepcopy(base)
        if b.get("universe"):
            cfg["universe"] = {t: base["universe"][t] for t in b["universe"]}
        cfg["strategy"].update(b.get("strategy") or {})
        out.append((b["id"], b["name"], ROOT / b["ledger"], cfg))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--cached", action="store_true")
    args = ap.parse_args()
    from .data import load_prices
    base = load_config()
    prices = load_prices(list(base["universe"]), start="2013-06-01", refresh=not args.cached)
    prices = drop_unfinished_day(prices)
    texts = []
    for bot_id, name, path, cfg in bots(base):
        state = load_state(cfg, prices.index[-1], path)
        state["name"] = name
        notes = step(cfg, prices, state)
        state["latest"] = latest_snapshot(cfg, prices, state)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(state, indent=1))
        for n in notes:
            print(f"[{name}] {n}")
        if notes:
            send_telegram(f"Paper bot: {name}\n" + "\n".join(notes))
        if args.summary:
            texts.append(f"## {name}\n\n" + summary(cfg, prices, state).split("\n", 2)[2])
    if args.summary and texts:
        text = f"# Paper bots, week to {prices.index[-1].date()}\n\n" + "\n".join(texts)
        (ROOT / "reports").mkdir(exist_ok=True)
        (ROOT / "reports" / "weekly.md").write_text(text)
        print(text)
        send_telegram(text)


if __name__ == "__main__":
    main()
