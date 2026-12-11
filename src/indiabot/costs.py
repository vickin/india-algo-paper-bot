"""Transaction costs for delivery trades in NSE ETFs at a discount broker (Zerodha rates, Dec 2026).

Sources: https://zerodha.com/charges and
https://support.zerodha.com/category/account-opening/charges-at-zerodha/articles/stt-etfs
"""

from dataclasses import dataclass

BROKERAGE_DELIVERY = 0.0          # Rs 0 for equity delivery
EXCHANGE_TXN = 0.0000307          # NSE 0.00307%
SEBI_FEE = 10 / 1e7               # Rs 10 per crore
STAMP_BUY = 0.00015               # 0.015% on buy
GST = 0.18                        # on brokerage + exchange + SEBI
DP_PER_SELL = 15.34               # per scrip per sell day, incl. GST

# STT on ETFs is charged only on sell for delivery: 0.001% for equity ETFs,
# nil for gold, liquid, gilt and international ETFs.
STT_SELL = {"equity": 0.00001, "gold": 0.0, "intl": 0.0, "liquid": 0.0}


@dataclass
class Charges:
    stt: float = 0.0
    exchange: float = 0.0
    sebi: float = 0.0
    stamp: float = 0.0
    gst: float = 0.0
    dp: float = 0.0
    slippage: float = 0.0

    @property
    def total(self) -> float:
        return self.stt + self.exchange + self.sebi + self.stamp + self.gst + self.dp + self.slippage


def order_charges(side: str, value: float, kind: str = "equity", slippage_pct: float = 0.10) -> Charges:
    """Charges for one delivery order of `value` rupees. side is 'buy' or 'sell'."""
    if value <= 0:
        return Charges()
    if side not in ("buy", "sell"):
        raise ValueError(side)
    c = Charges()
    c.exchange = value * EXCHANGE_TXN
    c.sebi = value * SEBI_FEE
    c.gst = GST * (BROKERAGE_DELIVERY * value + c.exchange + c.sebi)
    c.slippage = value * slippage_pct / 100
    if side == "buy":
        c.stamp = value * STAMP_BUY
    else:
        c.stt = value * STT_SELL.get(kind, 0.001)
        c.dp = DP_PER_SELL
    return c
