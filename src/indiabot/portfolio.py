"""A whole-unit portfolio that pays real Indian delivery charges. Shared by the backtest and the paper bot."""

import math
from dataclasses import dataclass, field

import pandas as pd

from .costs import order_charges
from .strategy import CASH


@dataclass
class Portfolio:
    cash: float
    units: dict = field(default_factory=dict)
    trades: list = field(default_factory=list)
    costs_paid: float = 0.0
    lots: dict = field(default_factory=dict)       # ticker -> [[date, qty, cost per unit incl. buy charges]]
    realized: list = field(default_factory=list)   # [{date, ticker, kind, gain, long_term}]
    taxes_paid: float = 0.0

    def value(self, prices: dict) -> float:
        return self.cash + sum(u * prices[t] for t, u in self.units.items() if u)

    def holdings(self) -> list:
        return [t for t, u in self.units.items() if u > 0]

    def _trade(self, date, ticker, side, qty, price, kind, slippage_pct):
        val = qty * price
        ch = order_charges(side, val, kind, slippage_pct)
        ds = str(date)[:10]
        if side == "buy":
            self.cash -= val + ch.total
            self.units[ticker] = self.units.get(ticker, 0) + qty
            self.lots.setdefault(ticker, []).append([ds, qty, (val + ch.total) / qty])
        else:
            self.cash += val - ch.total
            self.units[ticker] -= qty
            if self.units[ticker] == 0:
                del self.units[ticker]
            self._realize(ds, ticker, qty, (val - ch.total) / qty, kind)
        self.costs_paid += ch.total
        self.trades.append({
            "date": str(date)[:10], "ticker": ticker, "side": side, "qty": int(qty),
            "price": round(price, 4), "value": round(val, 2), "charges": round(ch.total, 2),
        })

    def _realize(self, ds, ticker, qty, proceeds_per_unit, kind):
        """Match a sale against the oldest lots first (FIFO) and record each gain."""
        lots = self.lots.get(ticker, [])
        left = qty
        while left > 0 and lots:
            lot_date, lot_qty, cost = lots[0]
            take = min(left, lot_qty)
            held = (pd.Timestamp(ds) - pd.Timestamp(lot_date)).days
            if ticker != CASH:
                self.realized.append({"date": ds, "ticker": ticker, "kind": kind,
                                      "gain": round(take * (proceeds_per_unit - cost), 2), "long_term": held > 365})
            left -= take
            if take == lot_qty:
                lots.pop(0)
            else:
                lots[0][1] = lot_qty - take

    def pay_tax(self, amount):
        self.cash -= amount
        self.taxes_paid += amount

    def rebalance(self, date, weights: dict, prices: dict, kinds: dict,
                  slippage_pct=0.10, min_change_pct=15.0):
        """Move toward target weights with whole units. Sells first, then buys from the cash freed.

        A holding that stays in the target is only resized when its value is off by more than
        min_change_pct of its target, so a ₹15 DP charge is not paid to trim one unit.
        """
        equity = self.value(prices)
        target_units = {}
        for t, w in weights.items():
            if w <= 0:
                continue
            target_units[t] = math.floor(w * equity / prices[t])

        # Sells
        for t in list(self.units):
            have = self.units[t]
            want = target_units.get(t, 0)
            if want >= have:
                continue
            if want > 0 and abs(have - want) * prices[t] < min_change_pct / 100 * want * prices[t]:
                target_units[t] = have
                continue
            self._trade(date, t, "sell", have - want, prices[t], kinds.get(t, "equity"), slippage_pct)

        # Buys, non-cash first so the liquid fund takes whatever is left
        order = sorted(target_units, key=lambda t: t == CASH)
        for t in order:
            have = self.units.get(t, 0)
            want = target_units[t]
            if want <= have:
                continue
            if have > 0 and (want - have) * prices[t] < min_change_pct / 100 * want * prices[t]:
                continue
            qty = want - have
            kind = kinds.get(t, "equity")
            while qty > 0:
                cost = qty * prices[t] + order_charges("buy", qty * prices[t], kind, slippage_pct).total
                if cost <= self.cash:
                    break
                qty -= 1
            if qty > 0:
                self._trade(date, t, "buy", qty, prices[t], kind, slippage_pct)

    def to_dict(self):
        return {"cash": self.cash, "units": self.units, "trades": self.trades, "costs_paid": self.costs_paid,
                "lots": self.lots, "realized": self.realized, "taxes_paid": self.taxes_paid}

    @classmethod
    def from_dict(cls, d):
        return cls(cash=d["cash"], units=d.get("units", {}), trades=d.get("trades", []),
                   costs_paid=d.get("costs_paid", 0.0), lots=d.get("lots", {}), realized=d.get("realized", []),
                   taxes_paid=d.get("taxes_paid", 0.0))
