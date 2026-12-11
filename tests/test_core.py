import json

import numpy as np
import pandas as pd
import pytest

from indiabot import paper
from indiabot.backtest import buy_and_hold, run
from indiabot.costs import DP_PER_SELL, order_charges
from indiabot.portfolio import Portfolio
from indiabot.strategy import CASH, Params, target_weights


def synthetic(days=900, seed=1):
    idx = pd.bdate_range("2019-01-01", periods=days)
    rng = np.random.default_rng(seed)
    drift = {"UP.NS": 0.0008, "FLAT.NS": 0.0, "DOWN.NS": -0.0006, "GOLDBEES.NS": 0.0003}
    data = {t: 100 * np.exp(np.cumsum(mu + 0.01 * rng.standard_normal(days))) for t, mu in drift.items()}
    return pd.DataFrame(data, index=idx)


def cfg():
    return {
        "capital": 5000,
        "universe": {"UP.NS": {"kind": "equity"}, "FLAT.NS": {"kind": "equity"},
                     "DOWN.NS": {"kind": "equity"}, "GOLDBEES.NS": {"kind": "gold"}},
        "benchmark": "UP.NS",
        "strategy": {"lookbacks_days": [63, 126], "trend_sma_days": 200, "top_n": 2,
                     "hold_buffer": 1, "min_history_days": 200},
        "cash": {"annual_yield": 0.06},
        "costs": {"broker": "zerodha_delivery", "slippage_pct": 0.1},
        "backtest": {"start": "2020-01-01", "end": None},
    }


def test_sell_charges_include_dp_and_buy_has_stamp():
    s = order_charges("sell", 2500, "equity", 0)
    b = order_charges("buy", 2500, "equity", 0)
    assert s.dp == DP_PER_SELL and b.dp == 0
    assert b.stamp == pytest.approx(0.375)
    assert order_charges("sell", 2500, "gold", 0).stt == 0


def test_weights_sum_to_one_and_skip_downtrend():
    px = synthetic()
    w = target_weights(px, px.index[-1], Params(), [])
    assert sum(w.values()) == pytest.approx(1)
    assert "DOWN.NS" not in w


def test_all_downtrend_goes_to_cash():
    idx = pd.bdate_range("2019-01-01", periods=400)
    px = pd.DataFrame({"A.NS": np.linspace(200, 100, 400), "B.NS": np.linspace(300, 120, 400)}, index=idx)
    assert target_weights(px, idx[-1], Params(), []) == {CASH: 1.0}


def test_no_lookahead():
    px = synthetic()
    d = px.index[500]
    w1 = target_weights(px, d, Params(), [])
    mutated = px.copy()
    mutated.loc[mutated.index > d] *= 0.1
    assert target_weights(mutated, d, Params(), []) == w1


def test_portfolio_never_negative_cash_and_whole_units():
    px = synthetic()
    eq, pf, _ = run(cfg(), px, 5000)
    assert pf.cash >= -1e-6
    assert all(float(u).is_integer() for u in pf.units.values())
    assert eq.iloc[0] < 5000  # paid charges on the first buy
    assert len(pf.trades) > 0


def test_buy_and_hold_benchmark():
    bh = buy_and_hold(cfg(), synthetic(), 5000)
    assert bh.iloc[0] < 5000 and bh.iloc[0] > 4900


def test_paper_matches_backtest_trades(tmp_path, monkeypatch):
    """The paper bot, fed one day at a time, makes the same trades as the backtest."""
    c = cfg()
    px = synthetic()
    start = px.index[px.index >= "2020-01-01"][0]
    monkeypatch.setattr(paper, "STATE", tmp_path / "ledger.json")
    state = paper.load_state(c, start)
    for i in range(px.index.get_loc(start), len(px)):
        paper.step(c, px.iloc[: i + 1], state)
        state = json.loads(json.dumps(state))  # survives a save and reload
    _, pf, _ = run(c, px, 5000)
    bt = [(t["date"], t["ticker"], t["side"], t["qty"]) for t in pf.trades]
    pp = [(t["date"], t["ticker"], t["side"], t["qty"]) for t in state["portfolio"]["trades"]]
    assert pp == bt
    assert state["equity"][-1]["value"] == pytest.approx(pf.value({**px.iloc[-1].to_dict(),
        CASH: paper._cash_price(c, state["started"], px.index[-1])}), rel=1e-6)


def test_remove_spikes_keeps_real_moves():
    from indiabot.data import remove_spikes
    idx = pd.bdate_range("2020-01-01", periods=6)
    df = pd.DataFrame({"A": [100, 101, 11, 102, 103, 104], "B": [100, 100, 60, 61, 62, 63]}, index=idx, dtype=float)
    out = remove_spikes(df)
    assert out["A"].iloc[2] == 101          # bad print replaced by the previous close
    assert out["B"].iloc[2] == 60           # a real crash that does not reverse is kept


def test_remove_two_day_bad_print():
    from indiabot.data import remove_spikes
    idx = pd.bdate_range("2020-01-01", periods=6)
    df = pd.DataFrame({"A": [100, 101, 11, 12, 102, 103]}, index=idx, dtype=float)
    out = remove_spikes(df)
    assert list(out["A"]) == [100, 101, 101, 101, 102, 103]


def test_intraday_bar_ignored_before_close():
    idx = pd.bdate_range("2026-12-09", periods=3)
    px = pd.DataFrame({"A": [1.0, 2.0, 3.0]}, index=idx)
    noon = pd.Timestamp("2026-12-11 12:40", tz="Asia/Kolkata")
    evening = pd.Timestamp("2026-12-11 17:00", tz="Asia/Kolkata")
    assert len(paper.drop_unfinished_day(px, noon)) == 2
    assert len(paper.drop_unfinished_day(px, evening)) == 3


def test_dashboard_builds_without_ledger(tmp_path):
    from indiabot import dashboard
    out = dashboard.build(tmp_path)
    html = out.read_text()
    assert "/*__DATA__*/null" not in html and "const DATA = {" in html


def test_quarterly_trades_less_and_filter_off_runs():
    c = cfg()
    px = synthetic()
    _, monthly, _ = run(c, px, 5000)
    c["strategy"]["rebalance"] = "quarterly"
    c["strategy"]["trend_sma_days"] = 0
    _, quarterly, _ = run(c, px, 5000)
    assert len(quarterly.trades) < len(monthly.trades)
    assert {t["date"][5:7] for t in quarterly.trades[2:]} <= {"01", "04", "07", "10"}


def test_tax_rules():
    from indiabot.tax import tax_for, fy_of
    assert fy_of("2026-03-31") == 2025 and fy_of("2026-04-01") == 2026
    st = [{"date": "2026-05-01", "kind": "equity", "gain": 1000, "long_term": False}]
    lt = [{"date": "2026-05-01", "kind": "equity", "gain": 1000, "long_term": True}]
    gold = [{"date": "2026-05-01", "kind": "gold", "gain": 1000, "long_term": False}]
    assert tax_for(st) == pytest.approx(200)
    assert tax_for(lt) == 0          # under the ₹1.25 lakh exemption
    assert tax_for(gold, 0.30) == pytest.approx(300)


def test_fifo_gains_and_after_tax():
    from indiabot.backtest import after_tax
    c = cfg()
    px = synthetic()
    _, pf, _ = run(c, px, 5000)
    sells = sum(1 for t in pf.trades if t["side"] == "sell" and t["ticker"] != CASH)
    assert sells and len({(r["date"], r["ticker"]) for r in pf.realized}) == sells
    at = after_tax(c, px, 5000)
    assert at["strategy_value"] > 0 and at["benchmark_value"] > 0


def test_paper_matches_backtest_quarterly_subset(tmp_path, monkeypatch):
    c = cfg()
    c["universe"] = {"UP.NS": {"kind": "equity"}, "GOLDBEES.NS": {"kind": "gold"}, "FLAT.NS": {"kind": "equity"}}
    c["strategy"].update({"rebalance": "quarterly", "top_n": 1, "trend_sma_days": 0})
    px = synthetic()
    start = px.index[px.index >= "2020-01-01"][0]
    state = paper.load_state(c, start, tmp_path / "l.json")
    for i in range(px.index.get_loc(start), len(px)):
        paper.step(c, px.iloc[: i + 1], state)
    _, pf, _ = run(c, px, 5000)
    bt = [(t["date"], t["ticker"], t["side"], t["qty"]) for t in pf.trades]
    pp = [(t["date"], t["ticker"], t["side"], t["qty"]) for t in state["portfolio"]["trades"]]
    assert pp == bt and len(bt) > 2


def test_bots_from_config():
    from indiabot.common import load_config
    b = paper.bots(load_config())
    assert [x[0] for x in b][:2] == ["rotation8", "core3q"]
    assert list(b[1][3]["universe"]) == ["NIFTYBEES.NS", "JUNIORBEES.NS", "GOLDBEES.NS"]
    assert b[0][3]["strategy"].get("rebalance", "monthly") == "monthly"


@pytest.mark.parametrize("strat", [
    {"mode": "fixed", "weights": {"UP.NS": .5, "GOLDBEES.NS": .3}},
    {"mode": "inv_vol", "trend_sma_days": 0},
    {"mode": "vol_target", "weights": {"UP.NS": 1}, "target_vol": .08},
    {"mode": "dual_momentum", "risky": ["UP.NS", "FLAT.NS"], "defensive": ["GOLDBEES.NS"]},
    {"mode": "momentum", "top_n": 2, "weighting": "inv_vol"},
])
def test_allocate_modes_sum_to_one(strat):
    from indiabot.strategy import allocate
    px = synthetic()
    w = allocate(px, px.index[-1], Params.from_config(strat), [])
    assert sum(w.values()) == pytest.approx(1) and all(v >= 0 for v in w.values())


def test_band_cuts_trades():
    c = cfg()
    c["strategy"].update({"mode": "fixed", "weights": {"UP.NS": .5, "GOLDBEES.NS": .5}})
    _, no_band, _ = run(c, synthetic(), 5000)
    c["strategy"]["band"] = .10
    _, band, _ = run(c, synthetic(), 5000)
    assert len(band.trades) < len(no_band.trades)


def test_paper_matches_backtest_fixed_band(tmp_path):
    c = cfg()
    c["strategy"].update({"mode": "fixed", "weights": {"UP.NS": .5, "GOLDBEES.NS": .3, "FLAT.NS": .2}, "band": .1})
    px = synthetic()
    start = px.index[px.index >= "2020-01-01"][0]
    state = paper.load_state(c, start, tmp_path / "l.json")
    for i in range(px.index.get_loc(start), len(px)):
        paper.step(c, px.iloc[: i + 1], state)
    _, pf, _ = run(c, px, 5000)
    bt = [(t["date"], t["ticker"], t["side"], t["qty"]) for t in pf.trades]
    pp = [(t["date"], t["ticker"], t["side"], t["qty"]) for t in state["portfolio"]["trades"]]
    assert pp == bt
